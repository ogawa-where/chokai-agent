"""場所の代表点どうしの車の移動時間（分）を OSRM の table で前計算する（計画33）。

    python3 scripts/build_travel_times.py [--osrm http://127.0.0.1:5000]
    # ホストから OSRM に届かないとき（サンドボックス）はコンテナの中で:
    docker cp scripts/build_travel_times.py chokai-backend:/tmp/ && docker cp chokai_knowledge/data/site_geo.json chokai-backend:/tmp/
    docker exec chokai-backend python /tmp/build_travel_times.py --osrm http://osrm:5000 --data /tmp
    docker cp chokai-backend:/tmp/travel_times.json chokai_knowledge/data/
    → chokai_knowledge/data/travel_times.json

plan() はネットワークを使わない（純粋）。このファイルを読み、無い組は直線距離から見積もる
（backend/app/usecases/planning/core/travel.py）。site_geo.json と lunch_spots.json の場所が増えたら作り直す。
"""
from __future__ import annotations

import argparse
import json
import math
import urllib.request
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "chokai_knowledge" / "data"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--osrm", default="http://127.0.0.1:5000")
    ap.add_argument("--data", default=str(DATA), help="site_geo.json のあるところ・書き出し先（コンテナの中で動かすとき）")
    args = ap.parse_args()
    data = Path(args.data)
    sites = json.loads((data / "site_geo.json").read_text())["sites"]
    pts = [(s["id"], s["point"]["lat"], s["point"]["lon"]) for s in sites]
    by_id = {sid: {"lat": lat, "lon": lon} for sid, lat, lon in pts}
    for origin in json.loads((data / "route_origins.json").read_text())["origins"]:
        point = by_id[origin["site_id"]] if origin.get("site_id") else origin["point"]
        pts.append((origin["id"], point["lat"], point["lon"]))
    coords = ";".join(f"{lon},{lat}" for _, lat, lon in pts)
    url = f"{args.osrm}/table/v1/driving/{coords}?annotations=duration,distance"
    with urllib.request.urlopen(url, timeout=60) as r:
        body = json.load(r)
    assert body.get("code") == "Ok", body.get("code")
    dur, dist = body["durations"], body["distances"]
    out: dict[str, dict[str, list[float]]] = {}
    for i, (a, *_ ) in enumerate(pts):
        for j, (b, *_ ) in enumerate(pts):
            if i >= j or dur[i][j] is None or dur[j][i] is None:
                continue
            # 行きと帰りの長い方（一方通行・寄せの違いで差が出る。安全側）
            m = math.ceil(max(dur[i][j], dur[j][i]) / 60)
            km = round(max(dist[i][j], dist[j][i]) / 1000, 1)
            out.setdefault(a, {})[b] = [m, km]
    doc = {
        "_comment": "場所（site_geo.json の SITE-xxxx）どうしの車の移動時間。値は [分（切り上げ）, km]。行きと帰りの長い方。"
                    "OSRM（OpenStreetMap contributors, ODbL）の table API で前計算した目安で、渋滞・通行止め・冬季閉鎖は含まない。"
                    "片側（a<b の順）だけを持つ。scripts/build_travel_times.py で作り直す（計画33）。",
        "generated_at": date.today().isoformat(),
        "source": "OSRM v5.27.1 driving profile, tohoku-latest (Geofabrik, OpenStreetMap contributors)",
        "pairs": out,
    }
    (data / "travel_times.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    print(sum(len(v) for v in out.values()), "pairs")


if __name__ == "__main__":
    main()
