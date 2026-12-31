"""発話の地名から地域を決める照合"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.catalog.activity_store import PlanningData
from app.catalog.knowledge_store import load_aliases
from app.usecases.planning.read.matching import fold, kana

# 地名の語から地域を引く表を作るときに外す語（複数の地域にまたがる・一般的すぎる）
AREA_GENERIC = {
    "鳥海山",
    "鳥海",
    "鳥海高原",
    "山頂",
    "海水浴場",
    "神社",
    "牧場",
    "キャンプ場",
    "道の駅",
    "温泉",
    "湿原",
    "公園",
    "海岸",
    "ビジターセンター",
    "鳥海温泉",
    "大物忌神社",
    "鳥海山大物忌神社",
}


_AREA_SPLIT = re.compile(r"[・（）()「」／/\s]+")


# 場所の中の見どころ・施設の名前（site_geo の場所名に出ない語）。地域は含む場所から決めた
AREA_LANDMARKS = {
    "あがりこ大王": "SITE-0004",
    "出つぼ": "SITE-0004",
    "出壺": "SITE-0004",
    "鳥海マリモ": "SITE-0004",
    "末端崖": "SITE-0004",  # 獅子ヶ鼻湿原。aliases.json の末端崖の別称もここで地域が決まる
    "蚶満寺": "SITE-0008",  # 象潟・九十九島
    "鳥海湖": "SITE-0005",  # 御浜の脇
    "大平山荘": "SITE-0058",
    "鳥海山荘": "SITE-0030",
    "河原宿小屋": "SITE-0057",  # 山小屋・宿泊施設
    "花立": "SITE-0025",  # 花立牧場・花立ゲート
    "杉沢比山": "SITE-0038",  # 杉沢熊野神社で奉納
    "イヌワシみらい館": "SITE-0043",
    "ハーブワールド": "SITE-0034",  # 場所名の中の短い呼び方
    "勝浦港": "SITE-0028",  # 飛島の港
    "胴腹": "SITE-0015",  # 「胴腹の滝」とも書く
    "南由利原": "SITE-0022",  # 南由利原青少年旅行村（矢島の場所。「由利原」だけでは決めない）
    "十里塚": "SITE-0026",  # 十里塚海水浴場（遊佐町）
    "鳥海高原ライン": "SITE-0030",  # 湯ノ台口への県道368号
    # 駅（JR羽越本線・由利高原鉄道）。駅の市町村の地域が1つに決まるものだけ。酒田駅は出発地が多いので弱い語（下）
    "象潟駅": "SITE-0008",
    "金浦駅": "SITE-0023",
    "仁賀保駅": "SITE-0020",
    "遊佐駅": "SITE-0054",
    "吹浦駅": "SITE-0058",
    "矢島駅": "SITE-0053",
    "羽後本荘駅": "SITE-0051",
    "西目駅": "SITE-0051",
    # 道の駅（場所に無いもの。所在地の地域の場所で引く）
    "鳥海ふらっと": "SITE-0016",
    "道の駅鳥海": "SITE-0016",  # 道の駅鳥海「ふらっと」（遊佐町吹浦）
    "鳥海郷": "SITE-0011",
    "清水の里": "SITE-0011",
    "道の駅鳥海郷": "SITE-0011",  # 道の駅「清水の里・鳥海郷」（由利本荘市鳥海町）
}


# 地域を決めない語（覆いだけ）。「由利原」は地域名（本荘・西目・由利原）にも、矢島の場所（南由利原青少年旅行村）にも出る
_AREA_AMBIGUOUS = ("由利原",)


# ひらがなの読み（「ししがはな」「ほこだて」と書く人がいる）。ナレッジにある読み（ししがはな・きさかた・
# もとたき・なそのしらたき・でつぼ）と、地名の一般的な読み。ふつうの言葉と紛れる読みは入れない
# （ふくら＝「ふくらはぎ」、ゆらり＝「ゆらりと」、やじま＝「おやじまで」）
AREA_READINGS = {
    "ししがはな": "獅子ヶ鼻",
    "きさかた": "象潟",
    "もとたき": "元滝",
    "なそのしらたき": "奈曽の白滝",
    "でつぼ": "出つぼ",
    "ほこだて": "鉾立",
    "はらいがわ": "祓川",
    "ゆのだい": "湯ノ台",
    "とびしま": "飛島",
    "まるいけさま": "丸池様",
    "ほったい": "法体",
    "ひゃくたく": "百宅",
    "かまいそ": "釜磯",
    "にしはま": "西浜",
    "にかほこうげん": "仁賀保高原",
    "くじゅうくしま": "九十九島",
    "ちょうかいこ": "鳥海湖",
    "たきのこや": "滝の小屋",
    "ちゅうじまだい": "中島台",
    "なかじまだい": "中島台",
    "まるいけ": "丸池様",
    "くわのきだい": "桑ノ木台",
    "このうら": "金浦",
    "ゆのだいぐち": "湯ノ台口",
}


# 市町村のかなの読み。「ゆざ」だけは短く紛れるので駅・町の形だけ。「さかた」は「きさかた」の中に出るので入れない
_AREA_MUNICIPALITY_READINGS = {"ゆざまち": "遊佐町", "ゆざえき": "遊佐駅"}


# 市町村名。1つの地域にしか場所が無い市町村だけ地域を持つ（弱い語：ほかの地名があればそちらを採る）。
# にかほ市（象潟・中島台／仁賀保・金浦／鉾立）と由利本荘市（本荘・由利原／矢島・祓川）は地域が決まらないので
# None（地域は決めないが、中の「本荘」などの短い語に拾わせないための覆いになる）
_AREA_MUNICIPALITIES = {
    "遊佐町": "yuza",
    "遊佐": "yuza",
    "酒田市": "sakata_yunodai",
    "酒田": "sakata_yunodai",
    "酒田駅": "sakata_yunodai",
    "にかほ市": None,
    "にかほ": None,
    "由利本荘市": None,
    "由利本荘": None,
}


_AREA_ORIGIN = ("から", "発", "駅から")  # 「酒田から」は出発地。ほかの地名があればそちらを採る


_AREA_NEGATION = ("以外", "は除", "を除", "じゃな", "ではな", "はやめ", "は避け", "を避け")


# 「象潟か遊佐で」「遊佐と象潟」: 並べた地名は市町村名でも弱くしない（並べたら決めない）
_AREA_LIST = ("か", "と", "や", "または", "あるいは")


@dataclass(frozen=True)
class _AreaTerm:
    area: str | None  # None＝地域を決めない語（覆いだけ）
    weak: bool  # 市町村名など。強い語が無いときだけ使う


_TERMS_CACHE: dict[int, tuple[object, dict[str, _AreaTerm]]] = {}


def _area_terms(data: PlanningData) -> dict[str, _AreaTerm]:
    """_build_area_terms の結果をデータごとに1回だけ作る。"""
    hit = _TERMS_CACHE.get(id(data))
    if hit is None or hit[0] is not data:
        hit = (data, _build_area_terms(data))
        _TERMS_CACHE.clear()
        _TERMS_CACHE[id(data)] = hit
    return hit[1]


def _build_area_terms(data: PlanningData) -> dict[str, _AreaTerm]:
    """照合用の語（_fold 済み）→ 地域。場所名・地域名・aliases.json・見どころ・読み・市町村名から作る。

    場所名・地域名は区切って語にし、2つ以上の地域に出る語は捨てる。aliases.json は、見出しが表の語か
    場所名の一部に当たり地域が1つに決まるときだけ、その別称を同じ地域の語にする。
    """

    seen: dict[str, set[str]] = {}

    def add(word: str, area: str) -> None:
        w = fold(word)
        if len(w) >= 2 and w not in _GENERIC_FOLDED:
            seen.setdefault(w, set()).add(area)

    names = [(s.name, s.area) for s in data.sites.values()] + [(n, a) for a, n in data.areas.items()]
    for name, area in names:
        for w in _AREA_SPLIT.split(unicodedata.normalize("NFKC", name)):
            w = re.sub(r"[0-9]+合目$", "", w)
            if len(w) >= 2 and w not in AREA_GENERIC:
                add(w, area)
                # 「元滝伏流水」を「元滝」とだけ言う人がいるので、末尾の一般語を外した形も語にする
                short = re.sub(r"(伏流水|湿原|渓谷|高原|海岸|海水浴場|園地|牧場|神社|の滝)$", "", w)
                if short != w and len(short) >= 2 and short not in AREA_GENERIC:
                    add(short, area)
    for word, site_id in AREA_LANDMARKS.items():
        if site_id in data.sites:
            add(word, data.sites[site_id].area)
    terms = {w: _AreaTerm(next(iter(a)), False) for w, a in seen.items() if len(a) == 1}

    site_names = [(fold(s.name), s.area) for s in data.sites.values()]
    for canon, aliases in load_aliases().items():
        c = fold(canon)
        if c in _GENERIC_FOLDED:
            continue
        areas = {t.area for w, t in terms.items() if w == c}
        areas |= {a for n, a in site_names if c in n}
        if len(areas) != 1:
            continue
        area = next(iter(areas))
        for w in [c, *map(fold, aliases)]:
            if len(w) >= 2 and w not in _GENERIC_FOLDED and terms.get(w, _AreaTerm(area, False)).area == area:
                terms[w] = _AreaTerm(area, False)
    for reading, word in AREA_READINGS.items():
        t = terms.get(fold(word))
        if t is not None:
            terms.setdefault(reading, t)
    for name, area in _AREA_MUNICIPALITIES.items():
        if area is None or area in data.areas:
            terms[fold(name)] = _AreaTerm(area, True)  # 場所名から来た「遊佐」「酒田」も弱い語に置き換える
    for reading, word in _AREA_MUNICIPALITY_READINGS.items():
        t = terms.get(fold(word))
        if t is not None:
            terms.setdefault(reading, t)
    for w in _AREA_AMBIGUOUS:
        terms[fold(w)] = _AreaTerm(None, False)
    return terms


_KANA_TERMS_CACHE: dict[int, tuple[object, dict[str, _AreaTerm]]] = {}


def _kana_terms(data: PlanningData) -> dict[str, _AreaTerm]:
    """照合用の語をかなにした表。かなにして2つ以上の地域に出る語・短すぎる語は使わない。"""
    hit = _KANA_TERMS_CACHE.get(id(data))
    if hit is None or hit[0] is not data:
        seen: dict[str, set] = {}
        for w, t in _area_terms(data).items():
            k = kana(w)
            if len(k) >= 3:
                seen.setdefault(k, set()).add(t)
        hit = (data, {k: next(iter(v)) for k, v in seen.items() if len(v) == 1})
        _KANA_TERMS_CACHE.clear()
        _KANA_TERMS_CACHE[id(data)] = hit
    return hit[1]


_GENERIC_FOLDED = {fold(w) for w in AREA_GENERIC}


def area_mention(user_text: str, data: PlanningData, *, allow_origin: bool = True) -> str | None:
    """発話の地名から地域を1つに決める（「飛島へ」「獅子ヶ鼻湿原に」「ししがはな」）。決まらなければ None。

    LLM の地域の指定は適合率が低かったので、語の照合だけで決める。
    - 長い語を先に当て、その中の短い語は数えない（「象潟口」は鉾立。中の「象潟」は数えない）
    - 「◯◯以外」「◯◯は避けて」は使わない。2つ以上の地域が出たら決めない
    - 市町村名は弱い。プランの地域指定では allow_origin=False で出発地を除く。
      既定は資料検索などの場所の照合向けに出発地も読む。
    """
    t = fold(user_text)
    hits, any_term = _area_hits(t, _area_terms(data), allow_origin=allow_origin)
    if not any_term:  # 漢字のままで地名が1つも無ければ、かなにして照合する（「シシガ鼻」「なその白滝」）
        hits, _ = _area_hits(kana(t), _kana_terms(data), allow_origin=allow_origin)
    return next(iter(hits)) if len(hits) == 1 else None


def area_mentions(user_text: str, data: PlanningData, *, allow_origin: bool = False) -> list[str]:
    """発話に出た地域をすべて返す（市町村名は含む地域に広げる）。data.areas の順。"""
    text = fold(user_text)
    terms = dict(_area_terms(data))
    # 地域コードの綴りでも当てる
    aliases = {
        "nikaho_north": ["konoura"],
        "yuza": ["yuza"],
        "kisakata_nakajimadai": ["kisakata", "nakajimadai"],
        "honjo_yurihara": ["honjo", "yurihara"],
        "hokodate_blueline": ["hokodate", "blue line"],
        "yashima_haraigawa": ["yashima", "haraigawa"],
        "sakata_yunodai": ["sakata", "yunodai"],
        "tobishima": ["tobishima"],
    }
    for area, words in aliases.items():
        for word in words:
            terms[fold(word)] = _AreaTerm(area, False)
    # site_geo.json の municipality と area に合わせる。山上の鉾立・ブルーラインと、名指し専用の飛島は市町村指定から除く
    municipalities = {
        "nikaho": (["にかほ市", "にかほ", "nikaho"], ["kisakata_nakajimadai", "nikaho_north"]),
        "yurihonjo": (
            ["由利本荘市", "由利本荘", "ゆりほんじょう", "yurihonjo"],
            ["honjo_yurihara", "yashima_haraigawa"],
        ),
        "sakata": (["酒田市", "酒田", "さかた", "sakata"], ["sakata_yunodai"]),
        "yuza": (["遊佐町", "遊佐", "ゆざまち", "ゆざ", "yuza"], ["yuza"]),
    }
    for key, (words, _) in municipalities.items():
        for word in words:
            terms[fold(word)] = _AreaTerm("municipality:" + key, False)
    hits, any_term = _area_hits(text, terms, allow_origin=allow_origin)
    if not any_term:
        hits, _ = _area_hits(kana(text), _kana_terms(data), allow_origin=allow_origin)
    for key, (_, areas) in municipalities.items():
        if "municipality:" + key in hits:
            hits.update(areas)
    return [a for a in data.areas if a in hits]


def _area_hits(t: str, terms: dict[str, _AreaTerm], *, allow_origin: bool = True) -> tuple[set[str], bool]:
    """(決まった地域の集合（強い語、無ければ弱い語）, 何かの語に当たったか)。"""
    found: list[tuple[int, int, _AreaTerm]] = []
    for w, term in terms.items():
        i = t.find(w)
        while i >= 0:
            found.append((i, i + len(w), term))
            i = t.find(w, i + 1)
    taken: list[tuple[int, int]] = []
    strong: set[str] = set()
    weak: set[str] = set()
    ends = {j for _, j, _ in found}
    for i, j, term in sorted(found, key=lambda x: (x[0] - x[1], x[0])):  # 長い語から
        if any(i < b and a < j for a, b in taken):
            continue
        taken.append((i, j))
        after = t[j : j + 4]
        if term.area is None or after.startswith(_AREA_NEGATION):
            continue
        origin = after.startswith(_AREA_ORIGIN) or bool(
            re.search(
                r"(?:from|depart(?:ing)?(?: from)?|(?:start(?:ing)?|departure)(?:point|place|location)?(?:at|to|from)?"
                r"|出発地|出発点|出発|スタート地点|スタート|すたーと地点|すたーと|始点|起点)(?:を|は|も)?$",
                t[:i],
            )
        )
        if origin and not allow_origin:
            continue
        # 前の並べ方は、その前が地名で終わるときだけ（「子どもと遊佐で」の「と」は並べ方ではない）
        listed = not origin and (
            after.startswith(_AREA_LIST) or any(t[:i].endswith(c) and i - len(c) in ends for c in _AREA_LIST)
        )
        (weak if (term.weak and not listed) or origin else strong).add(term.area)
    return strong or weak, bool(found)
