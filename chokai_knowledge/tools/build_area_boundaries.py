"""計画エリア 8 区分の境界ポリゴン（data/area_boundaries.geojson）を生成する。

何を作るか
    site_geo.json の `areas`（8 区分）ごとに 1 つのポリゴン（EPSG:4326, FeatureCollection）。
    行政界（e-Stat 国勢調査 小地域境界）と、鳥海山の標高（国土地理院 標高タイル）から組み立てる。

作り方（要点。詳細は data/README_area_boundaries.md）
    1. e-Stat の 2020 年国勢調査 小地域境界（町丁・字等, 世界測地系緯度経度）を 4 市町分ダウンロードし、
       町丁字を「合併前の旧市町」にまとめる。
         にかほ市   : 名前が「象潟町」で始まる → 旧象潟町、それ以外 → 旧仁賀保町・旧金浦町
         由利本荘市 : 町丁字コード（KIHON1）の区間が 2005 年合併の旧市町の順に並んでいるので区間で判定
                      （矢島町・鳥海町・西目町・岩城・東由利は名前の接頭辞でも一致することを検証）
         遊佐町     : 全部
         酒田市     : 名前が「飛島」で始まる → 飛島、旧八幡町（湯ノ台のある町丁字コード区間）→ 酒田・湯ノ台。
                      --sakata mainland で酒田市本土全体に広げられる（旧酒田市・旧松山町・旧平田町は既定では 8 区分の外）
       地点の所属に合わせた例外（旧市町の境界と地点の所属が食い違う 2 か所）:
         大字西沢のうち基本単位区「西沢字南由利原」（旧由利町。南由利原青少年旅行村）→ 矢島・祓川・百宅
         大字馬場（旧仁賀保町）のうち北緯 39.20 度以南（中島台・獅子ヶ鼻湿原）→ 象潟・中島台（直線で切る近似）
    2. 地理院 標高タイル（dem, z=13）から 1,000 m と 1,600 m の等高線ポリゴンを作る（山頂を含む最大のもの）。
         山上 = 1,600 m 以上の山頂部（アプリの zone=summit の目安）
              + 1,000〜1,600 m のうち にかほ市・遊佐町側（象潟口・吹浦口＝ブルーライン側）
         1,000〜1,600 m のうち 由利本荘市側（矢島口・祓川）は 矢島エリア、
         酒田市側と遊佐町の南斜面（湯ノ台口。山頂から方位 160〜230 度の扇形）は 酒田・湯ノ台エリアに残す。
    3. 山上ポリゴンを他のエリアから引き、小さな穴（町丁字の継ぎ目のすき間、0.05 km2 未満）を埋め、
       境界線を共有したまま簡略化（約 40 m）して書き出す。
    4. 56 地点が自分のエリアに入ることと、エリア同士が重ならないことを検査する。

使い方（ネットワークが必要。ダウンロードは backend/.cache/area_boundaries/ にキャッシュ）
    python3 -m venv .venv-geo && .venv-geo/bin/pip install shapely pyshp numpy contourpy matplotlib requests
    .venv-geo/bin/python chokai_knowledge/tools/build_area_boundaries.py

出典・利用規約
    e-Stat 政府統計の総合窓口「国勢調査 小地域境界データ」 https://www.e-stat.go.jp/gis/  （利用規約に従い出典を表示）
    国土地理院 標高タイル https://maps.gsi.go.jp/development/ichiran.html#dem （国土地理院コンテンツ利用規約。出典「国土地理院」）
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import re
import sys
import time
import zipfile
from pathlib import Path

import numpy as np

try:
    import contourpy
    import requests
    import shapefile  # pyshp
    from shapely.geometry import LineString, MultiPolygon, Point, Polygon, mapping, shape
    from shapely.ops import linemerge, polygonize, unary_union
except ImportError as e:  # pragma: no cover
    sys.exit(f"依存パッケージが足りません（{e}）。冒頭の『使い方』の venv を使ってください。")

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "chokai_knowledge" / "data"
OUT_GEOJSON = DATA / "area_boundaries.geojson"
OUT_PNG = ROOT / "docs" / "research" / "area_boundaries_preview.png"
DEFAULT_CACHE = ROOT / "backend" / ".cache" / "area_boundaries"
UA = "chokai-agent-research/1.0 (area_boundaries builder)"

ESTAT_URL = (
    "https://www.e-stat.go.jp/gis/statmap-search/data?dlserveyId=A002005212020"
    "&code={code}&coordSys=1&format=shape&downloadType=5&datum=2011"
)
ESTAT_BLOCK_URL = ESTAT_URL.replace("A002005212020", "B002005212020")  # 基本単位区（町丁字より細かい）
ESTAT_PAGE = "https://www.e-stat.go.jp/gis/statmap-search?page=1&type=2&aggregateUnitForBoundary=A&toukeiCode=00200521"
ESTAT_LICENSE = "政府統計の総合窓口（e-Stat）利用規約（出典の記載が必要）"
ESTAT_SOURCE = "e-Stat 国勢調査（2020年）小地域境界データ"
GSI_URL = "https://cyberjapandata.gsi.go.jp/xyz/dem/{z}/{x}/{y}.txt"
GSI_PAGE = "https://maps.gsi.go.jp/development/ichiran.html#dem"
GSI_LICENSE = "国土地理院コンテンツ利用規約（出典「国土地理院」の表示が必要）"
GSI_SOURCE = "国土地理院 標高タイル（dem, z=13）"

MUNICIPALITIES = {"05214": "にかほ市", "05210": "由利本荘市", "06461": "遊佐町", "06204": "酒田市"}

# 由利本荘市の町丁字コード（KIHON1 の先頭 4 桁）は 2005 年合併の旧市町の順に区間で並ぶ。
# 接頭辞がある旧町（矢島町・岩城・西目町・鳥海町・東由利）は名前でも検証する。
YURIHONJO_BLOCKS = [
    # (from, to, 旧市町, 名前の接頭辞 or None)
    (10, 750, "本荘市", None),
    (760, 870, "矢島町", "矢島町"),
    (880, 1060, "岩城町", "岩城"),
    (1070, 1290, "由利町", None),
    (1300, 1330, "西目町", "西目町"),
    (1340, 1570, "鳥海町", "鳥海町"),
    (1580, 1650, "東由利町", "東由利"),
    (1660, 1930, "大内町", None),
    (1940, 1950, "本荘市", None),  # 「本荘」「大門」（後から追加された大字）
]
# 旧市町 → エリア id。None は 8 区分の外（鳥海山から遠い旧岩城町・旧東由利町・旧大内町）。
YURIHONJO_AREA = {
    "本荘市": "honjo_yurihara",
    "西目町": "honjo_yurihara",
    "由利町": "honjo_yurihara",
    "矢島町": "yashima_haraigawa",
    "鳥海町": "yashima_haraigawa",
    "岩城町": None,
    "東由利町": None,
    "大内町": None,
}
# 酒田市の町丁字コード区間（2005 年合併: 酒田市・八幡町・松山町・平田町の順）。既定（--sakata hachiman）はこの区間だけ
SAKATA_HACHIMAN_BLOCK = (1480, 1770)  # 市条〜下黒川（湯ノ台・草津・升田を含む旧八幡町）
# 地点の所属に合わせた例外（旧市町の規則から外す）
NISHIZAWA_TO_YASHIMA = (
    "05210",
    "西沢",
    "西沢字南由利原",
)  # 旧由利町 大字西沢のうち基本単位区「南由利原」→ 矢島・祓川・百宅
MIN_HOLE_KM2 = 0.05  # これより小さい穴は町丁字の継ぎ目のすき間とみなして埋める
BABA_SPLIT = ("05214", "馬場", 39.20)  # 旧仁賀保町 大字馬場の北緯 39.20 度以南（中島台・獅子ヶ鼻湿原）→ 象潟・中島台

SUMMIT = (140.048723, 39.099412)  # 新山（lon, lat）
MOUNTAIN_M = 1000.0  # zone=mountain（5合目以上）の目安
SUMMIT_M = 1600.0  # zone=summit（御浜以上）の目安
YUNODAI_SECTOR = (160.0, 230.0)  # 遊佐町内で「湯ノ台口側」とみなす、山頂からの方位（度、北=0 時計回り）
DEM_Z = 13
DEM_BBOX = (139.88, 38.96, 140.22, 39.24)  # lon0, lat0, lon1, lat1（鳥海山の 1,000 m 以上を余裕で含む）
SIMPLIFY_DEG = 0.0004  # 約 40 m

AREA_EN = {
    "kisakata_nakajimadai": "Kisakata & Nakajimadai",
    "nikaho_north": "Nikaho & Konoura",
    "honjo_yurihara": "Honjo, Nishime & Yurihara",
    "hokodate_blueline": "Hokodate & Blue Line (mountain)",
    "yashima_haraigawa": "Yashima, Haraigawa & Momoyake",
    "yuza": "Yuza (Fukura & Maruike-sama)",
    "sakata_yunodai": "Sakata & Yunodai",
    "tobishima": "Tobishima",
}
AREA_METHOD = {
    "kisakata_nakajimadai": "にかほ市の町丁字のうち名前が「象潟町」で始まるもの（旧象潟町）に、大字馬場の北緯 39.20 度以南（中島台・獅子ヶ鼻湿原。直線で切る近似）を加え、山上（1,000 m 以上）を除いた",
    "nikaho_north": "にかほ市の町丁字のうち旧象潟町以外（旧仁賀保町・旧金浦町）を結合した（大字馬場の北緯 39.20 度以南は象潟・中島台へ）",
    "honjo_yurihara": "由利本荘市の町丁字コード区間で旧本荘市・旧西目町・旧由利町を選んで結合した（旧由利町の西沢字南由利原は矢島へ。旧岩城町・旧東由利町・旧大内町は 8 区分の外）",
    "hokodate_blueline": "地理院 DEM の 1,600 m 以上の山頂部に、1,000〜1,600 m のうち にかほ市・遊佐町側（象潟口・吹浦口）を加えた。遊佐町の南斜面（山頂から方位 160〜230 度）は湯ノ台口として除く",
    "yashima_haraigawa": "由利本荘市の町丁字コード区間で旧矢島町・旧鳥海町に、旧由利町の基本単位区「西沢字南由利原」を加えて結合し、1,600 m 以上の山頂部を除いた（祓川・竜ヶ原の 1,000 m 以上は含む）",
    "yuza": "遊佐町の全町丁字を結合し、山上（1,600 m 以上と、1,000〜1,600 m の象潟口・吹浦口側）を除いた",
    "sakata_yunodai": "酒田市の町丁字コード区間で旧八幡町（湯ノ台・草津・升田など）を選んで結合し、1,600 m 以上の山頂部を除いた。遊佐町側の湯ノ台口中腹（1,000〜1,600 m、山頂から方位 160〜230 度）を加えた（旧酒田市・旧松山町・旧平田町は 8 区分の外）",
    "tobishima": "酒田市の町丁字のうち名前が「飛島」で始まるものを結合した",
}


def http_get(url: str, dest: Path, binary: bool, session: requests.Session, sleep: float = 0.1) -> bytes | str:
    if dest.exists():
        return dest.read_bytes() if binary else dest.read_text(encoding="utf-8")
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = session.get(url, timeout=60)
    r.raise_for_status()
    time.sleep(sleep)
    if binary:
        dest.write_bytes(r.content)
        return r.content
    dest.write_text(r.text, encoding="utf-8")
    return r.text


def load_estat(
    code: str, cache: Path, session: requests.Session, blocks: bool = False
) -> list[tuple[str, int, Polygon | MultiPolygon]]:
    """(町丁字名, KIHON1 の整数, geometry) のリスト。zip はキャッシュから読む。blocks=True で基本単位区。"""
    zpath = cache / "estat" / (f"b{code}.zip" if blocks else f"{code}.zip")
    raw = http_get((ESTAT_BLOCK_URL if blocks else ESTAT_URL).format(code=code), zpath, True, session, sleep=1.0)
    zf = zipfile.ZipFile(io.BytesIO(raw))
    names = {Path(n).suffix.lower(): n for n in zf.namelist()}
    reader = shapefile.Reader(
        shp=io.BytesIO(zf.read(names[".shp"])),
        shx=io.BytesIO(zf.read(names[".shx"])),
        dbf=io.BytesIO(zf.read(names[".dbf"])),
        encoding="cp932",
    )
    out = []
    for sr in reader.shapeRecords():
        geom = shape(sr.shape.__geo_interface__)
        if not geom.is_valid:
            geom = geom.buffer(0)
        out.append((sr.record["S_NAME"], int(sr.record["KIHON1"]), geom))
    return out


def former_town_areas(cache: Path, session: requests.Session, sakata: str, include_outer: bool) -> dict[str, list]:
    """エリア id → 町丁字ポリゴンのリスト（行政界だけの段階）。sakata は "hachiman"（既定）か "mainland"。"""
    parts: dict[str, list] = {k: [] for k in AREA_EN}
    found = {"nishizawa": 0, "baba": 0}
    for code, muni in MUNICIPALITIES.items():
        recs = load_estat(code, cache, session)
        print(f"  e-Stat {code} {muni}: {len(recs)} 町丁字")
        for name, kihon, geom in recs:
            if (code, name) == NISHIZAWA_TO_YASHIMA[:2]:
                blocks = [
                    g for n, _, g in load_estat(code, cache, session, blocks=True) if n == NISHIZAWA_TO_YASHIMA[2]
                ]
                if len(blocks) != 1:
                    raise SystemExit(f"基本単位区 {NISHIZAWA_TO_YASHIMA[2]} が {len(blocks)} 件")
                parts["yashima_haraigawa"].append(geom.intersection(blocks[0]))
                parts["honjo_yurihara"].append(geom.difference(blocks[0]))
                found["nishizawa"] += 1
                continue
            if (code, name) == BABA_SPLIT[:2]:
                south = Polygon([(130, 30), (150, 30), (150, BABA_SPLIT[2]), (130, BABA_SPLIT[2])])
                parts["kisakata_nakajimadai"].append(geom.intersection(south))
                parts["nikaho_north"].append(geom.difference(south))
                found["baba"] += 1
                continue
            if code == "05214":
                area = "kisakata_nakajimadai" if name.startswith("象潟町") else "nikaho_north"
            elif code == "05210":
                blocks = [b for b in YURIHONJO_BLOCKS if b[0] <= kihon <= b[1]]
                if len(blocks) != 1:
                    raise SystemExit(f"由利本荘市の町丁字コード {kihon}（{name}）が区間表に無い")
                _, _, town, prefix = blocks[0]
                if prefix and not name.startswith(prefix):
                    raise SystemExit(f"旧{town}の区間に接頭辞の合わない名前: {kihon} {name}")
                if not prefix and name.startswith(("矢島町", "岩城", "西目町", "鳥海町", "東由利")):
                    raise SystemExit(f"接頭辞付きの名前が区間外: {kihon} {name}")
                area = YURIHONJO_AREA[town]
                if area is None:
                    if not include_outer:
                        continue
                    area = "honjo_yurihara"
            elif code == "06461":
                area = "yuza"
            else:
                if name.startswith("飛島"):
                    area = "tobishima"
                elif sakata == "hachiman" and not (SAKATA_HACHIMAN_BLOCK[0] <= kihon <= SAKATA_HACHIMAN_BLOCK[1]):
                    continue
                else:
                    area = "sakata_yunodai"
            parts[area].append(geom)
    if found != {"nishizawa": 1, "baba": 1}:
        raise SystemExit(f"例外にする大字が見つからない/重複: {found}")
    return parts


def tile_xy(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2**z
    x = int((lon + 180.0) / 360.0 * n)
    la = math.radians(lat)
    y = int((1.0 - math.log(math.tan(la) + 1.0 / math.cos(la)) / math.pi) / 2.0 * n)
    return x, y


def load_dem(cache: Path, session: requests.Session):
    lon0, lat0, lon1, lat1 = DEM_BBOX
    x0, y1 = tile_xy(lon0, lat0, DEM_Z)
    x1, y0 = tile_xy(lon1, lat1, DEM_Z)
    xs, ys = range(x0, x1 + 1), range(y0, y1 + 1)
    grid = np.full((len(ys) * 256, len(xs) * 256), np.nan)
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            dest = cache / "dem" / f"{DEM_Z}_{x}_{y}.txt"
            try:
                text = http_get(GSI_URL.format(z=DEM_Z, x=x, y=y), dest, False, session)
            except requests.HTTPError as e:
                if e.response is not None and e.response.status_code == 404:
                    dest.write_text("", encoding="utf-8")
                    continue
                raise
            if not text.strip():
                continue
            rows = [[float(v) if v != "e" else np.nan for v in line.split(",")] for line in text.strip().split("\n")]
            grid[j * 256 : (j + 1) * 256, i * 256 : (i + 1) * 256] = np.array(rows)
    n = 2**DEM_Z
    lons = np.array([(x0 + (k + 0.5) / 256) / n * 360.0 - 180.0 for k in range(grid.shape[1])])
    lats = np.array(
        [
            math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y0 + (k + 0.5) / 256) / n))))
            for k in range(grid.shape[0])
        ]
    )
    print(f"  DEM: {len(xs) * len(ys)} タイル, {grid.shape[1]}x{grid.shape[0]} px")
    # contourpy は y 昇順が扱いやすいので上下を反転
    return lons, lats[::-1], grid[::-1, :]


def contour_polygon(lons, lats, grid, level: float) -> Polygon:
    """level 以上の領域のうち、山頂を含むポリゴン（穴は埋める）。"""
    cg = contourpy.contour_generator(
        x=lons, y=lats, z=np.ma.masked_invalid(grid), fill_type=contourpy.FillType.OuterOffset
    )
    pts_list, off_list = cg.filled(level, 1e6)
    summit = Point(SUMMIT)
    for pts, offs in zip(pts_list, off_list):
        outer = Polygon(pts[offs[0] : offs[1]])
        if outer.contains(summit):
            return outer  # 外周だけ（穴は埋める）
    raise SystemExit(f"{level} m の等高線ポリゴンに山頂が含まれない")


def sector_polygon(center: tuple[float, float], bearings: tuple[float, float], radius_km: float = 20.0) -> Polygon:
    lon0, lat0 = center
    pts = [(lon0, lat0)]
    b0, b1 = bearings
    for b in np.linspace(b0, b1, 141):
        rad = math.radians(b)
        pts.append(
            (
                lon0 + radius_km * math.sin(rad) / (111.32 * math.cos(math.radians(lat0))),
                lat0 + radius_km * math.cos(rad) / 110.57,
            )
        )
    return Polygon(pts)


def simplify_shared(areas: dict[str, Polygon | MultiPolygon], tol: float) -> dict[str, Polygon | MultiPolygon]:
    """全ポリゴンの境界線をノード分割 → 線ごとに簡略化 → 面に戻して元のエリアに割り当てる。"""
    lines = unary_union([g.boundary for g in areas.values()])
    merged = linemerge(lines) if lines.geom_type != "LineString" else lines
    segs = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
    simplified = [s.simplify(tol, preserve_topology=True) for s in segs]
    faces = list(polygonize(unary_union(simplified)))
    out: dict[str, list] = {k: [] for k in areas}
    for f in faces:
        p = f.representative_point()
        owner = [k for k, g in areas.items() if g.contains(p)]
        if len(owner) == 1:
            out[owner[0]].append(f)
        elif len(owner) > 1:  # 原理上は起きない
            out[max(owner, key=lambda k: areas[k].intersection(f).area)].append(f)
        # 誰のものでもない細片（面積ほぼ 0）は捨てる
    return {k: unary_union(v) for k, v in out.items()}


def fill_small_holes(geom, min_km2: float):
    """面積 min_km2 未満の穴（町丁字の継ぎ目のすき間）を埋める。"""
    km2 = 111.32 * 110.57 * math.cos(math.radians(39.1))
    polys = geom.geoms if hasattr(geom, "geoms") else [geom]
    out = [Polygon(p.exterior, [r for r in p.interiors if Polygon(r).area * km2 >= min_km2]) for p in polys]
    return unary_union(out)


def round_geom(geom, nd: int = 5):
    return shape(json.loads(json.dumps(mapping(geom)), parse_float=lambda s: round(float(s), nd)))


def check(areas: dict, sites: list[dict]) -> list[str]:
    problems = []
    for s in sites:
        p = Point(s["point"]["lon"], s["point"]["lat"])
        inside = [k for k, g in areas.items() if g.covers(p)]
        if s["area"] not in inside:
            problems.append(f"{s['id']} {s['name_ja']} は {s['area']} の外（入っているのは {inside or 'なし'}）")
    keys = list(areas)
    for i, a in enumerate(keys):
        for b in keys[i + 1 :]:
            ov = areas[a].intersection(areas[b]).area
            if ov > 1e-10:
                problems.append(f"{a} と {b} が重なる（{ov * 111.32 * 110.57:.4f} km2）")
    for k, g in areas.items():
        if not g.is_valid:
            problems.append(f"{k} のジオメトリが不正: {g.is_valid_reason if hasattr(g, 'is_valid_reason') else ''}")
    return problems


def render(areas: dict, area_names: dict, sites: list[dict], png: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MPath

    for cand in ["Noto Sans CJK JP", "Noto Sans JP", "IPAexGothic", "IPAGothic", "TakaoGothic", "VL Gothic"]:
        if any(f.name == cand for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = cand
            break
    colors = {
        "kisakata_nakajimadai": "#4e9a9b",
        "nikaho_north": "#7fb069",
        "honjo_yurihara": "#c9b458",
        "hokodate_blueline": "#8c6bb1",
        "yashima_haraigawa": "#d98c5f",
        "yuza": "#5b8fd9",
        "sakata_yunodai": "#d9657a",
        "tobishima": "#3a7d7e",
    }
    fig, ax = plt.subplots(figsize=(11, 12))
    for k, g in areas.items():
        polys = g.geoms if hasattr(g, "geoms") else [g]
        for p in polys:
            verts, codes = [], []
            for ring in [p.exterior, *p.interiors]:
                xy = np.asarray(ring.coords)
                verts.extend(xy)
                codes.extend([MPath.MOVETO] + [MPath.LINETO] * (len(xy) - 2) + [MPath.CLOSEPOLY])
            ax.add_patch(PathPatch(MPath(verts, codes), facecolor=colors[k], edgecolor="white", lw=0.8, alpha=0.55))
        c = g.representative_point()
        ax.annotate(
            area_names[k],
            (c.x, c.y),
            ha="center",
            va="center",
            fontsize=10,
            fontweight="bold",
            color="#222",
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.75),
        )
    for s in sites:
        ax.plot(s["point"]["lon"], s["point"]["lat"], "o", ms=5, mfc=colors[s["area"]], mec="black", mew=0.6)
    ax.plot(*SUMMIT, "^", ms=9, mfc="white", mec="black")
    ax.set_xlim(139.50, 140.30)
    ax.set_ylim(38.84, 39.46)
    ax.set_aspect(1 / math.cos(math.radians(39.1)))
    ax.set_title("鳥海国定公園 計画エリア 8 区分の境界（点＝56 地点、色＝所属エリア）", fontsize=12)
    ax.set_xlabel("出典: e-Stat 国勢調査 小地域境界データ（2020）／国土地理院 標高タイル", fontsize=8)
    ax.grid(alpha=0.2)
    png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png, dpi=120, bbox_inches="tight")
    print(f"  preview: {png}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    ap.add_argument("--no-png", action="store_true")
    ap.add_argument(
        "--sakata",
        choices=["mainland", "hachiman"],
        default="hachiman",
        help="酒田・湯ノ台の範囲: hachiman=旧八幡町だけ（既定） / mainland=酒田市本土すべて",
    )
    ap.add_argument(
        "--include-outer-yurihonjo",
        action="store_true",
        help="旧岩城町・旧東由利町・旧大内町も本荘・西目・由利原に含める（既定は 8 区分の外）",
    )
    args = ap.parse_args()
    cache: Path = args.cache_dir
    cache.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers["User-Agent"] = UA

    geo = json.loads((DATA / "site_geo.json").read_text(encoding="utf-8"))
    area_names = {a["id"]: a["name_ja"] for a in geo["areas"]}
    sites = geo["sites"]
    assert set(area_names) == set(AREA_EN), "site_geo.json の areas と AREA_EN が一致しない"

    print("1. 行政界（e-Stat）")
    parts = former_town_areas(cache, session, args.sakata, args.include_outer_yurihonjo)
    admin = {k: unary_union(v) for k, v in parts.items()}

    print("2. 山上（地理院 DEM）")
    lons, lats, grid = load_dem(cache, session)
    m1000 = contour_polygon(lons, lats, grid, MOUNTAIN_M)
    m1600 = contour_polygon(lons, lats, grid, SUMMIT_M)
    band = m1000.difference(m1600)
    yunodai_sector = sector_polygon(SUMMIT, YUNODAI_SECTOR)
    hokodate = unary_union(
        [
            m1600,
            band.intersection(admin["kisakata_nakajimadai"]),
            band.intersection(admin["nikaho_north"]),
            band.intersection(admin["yuza"]).difference(yunodai_sector),
        ]
    )
    yunodai_upper = band.intersection(admin["yuza"]).intersection(yunodai_sector)
    km2 = 111.32 * 110.57 * math.cos(math.radians(39.1))
    print(
        f"  1,000 m 以上 {m1000.area * km2:.1f} km2 / 1,600 m 以上 {m1600.area * km2:.1f} km2 / "
        f"山上エリア {hokodate.area * km2:.1f} km2 / 遊佐町側の湯ノ台口中腹 {yunodai_upper.area * km2:.1f} km2"
    )

    print("3. 組み立て")
    areas = {k: g.difference(hokodate) for k, g in admin.items()}
    areas["yuza"] = areas["yuza"].difference(yunodai_upper)
    areas["sakata_yunodai"] = unary_union([areas["sakata_yunodai"], yunodai_upper])
    areas["hokodate_blueline"] = hokodate
    # 多角形以外（線・点の細片）を捨てる
    for k, g in areas.items():
        if g.geom_type == "GeometryCollection":
            areas[k] = unary_union([p for p in g.geoms if p.geom_type in ("Polygon", "MultiPolygon")])
    areas = {k: fill_small_holes(g, MIN_HOLE_KM2) for k, g in areas.items()}
    before = {k: g.area for k, g in areas.items()}
    areas = simplify_shared(areas, SIMPLIFY_DEG)
    areas = {k: round_geom(g) for k, g in areas.items()}
    for k in areas:
        if not areas[k].is_valid:
            areas[k] = areas[k].buffer(0)
        print(
            f"  {k:22s} {areas[k].area * km2:8.1f} km2  (簡略化前比 {areas[k].area / before[k] * 100:6.2f} %)"
            f"  頂点 {sum(len(p.exterior.coords) + sum(len(i.coords) for i in p.interiors) for p in (areas[k].geoms if hasattr(areas[k], 'geoms') else [areas[k]]))}"
        )

    print("4. 検査")
    problems = check(areas, sites)
    for p in problems:
        print("  NG", p)

    counts = {k: sum(1 for s in sites if s["area"] == k) for k in areas}
    if args.sakata == "mainland":
        AREA_METHOD["sakata_yunodai"] = (
            "酒田市の町丁字のうち飛島以外（本土。旧酒田市・旧八幡町・旧松山町・旧平田町）を結合し、1,600 m 以上の山頂部を除いた。"
            "遊佐町側の湯ノ台口中腹（1,000〜1,600 m、山頂から方位 160〜230 度）を加えた"
        )
    features = []
    for a in geo["areas"]:
        k = a["id"]
        src = GSI_SOURCE if k == "hokodate_blueline" else ESTAT_SOURCE
        if k == "hokodate_blueline":
            src = f"{GSI_SOURCE}＋{ESTAT_SOURCE}"
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": k,
                    "name_ja": a["name_ja"],
                    "name_en": AREA_EN[k],
                    "source": src,
                    "source_url": GSI_PAGE if k == "hokodate_blueline" else ESTAT_PAGE,
                    "license": f"{GSI_LICENSE}／{ESTAT_LICENSE}" if k == "hokodate_blueline" else ESTAT_LICENSE,
                    "method": AREA_METHOD[k],
                    "site_count": counts[k],
                },
                "geometry": mapping(areas[k]),
            }
        )
    fc = {
        "type": "FeatureCollection",
        "name": "chokai_planning_areas",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "generated_at": dt.date.today().isoformat(),
        "generator": "chokai_knowledge/tools/build_area_boundaries.py",
        "description": "鳥海国定公園の計画エリア 8 区分の境界。行政界（旧市町）と鳥海山の標高（1,000 m／1,600 m）から作成。山上以外の 1,000 m 以上は登山口の側（矢島口・湯ノ台口）のエリアに残す。",
        "sources": [
            {
                "name": ESTAT_SOURCE,
                "url": ESTAT_PAGE,
                "license": ESTAT_LICENSE,
                "note": "町丁・字等 境界データ（世界測地系緯度経度・Shapefile）。にかほ市 05214・由利本荘市 05210・遊佐町 06461・酒田市 06204。由利本荘市は基本単位区データも 1 区画（西沢字南由利原）に使用",
            },
            {
                "name": GSI_SOURCE,
                "url": GSI_PAGE,
                "license": GSI_LICENSE,
                "note": "1,000 m と 1,600 m の等高線ポリゴン（山頂を含む最大のもの）",
            },
        ],
        "features": features,
    }
    OUT_GEOJSON.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"  wrote {OUT_GEOJSON} ({OUT_GEOJSON.stat().st_size / 1024:.0f} KB)")
    if not args.no_png:
        render(areas, area_names, sites, OUT_PNG)
    if problems:
        print(f"検査 NG: {len(problems)} 件")
        return 1
    print("検査 OK: 56 地点すべて所属エリア内、エリア同士の重なりなし")
    return 0


if __name__ == "__main__":
    sys.exit(main())
