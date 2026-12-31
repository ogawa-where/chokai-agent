"""数字と単位（料金・時間・距離・気温・時刻など）が、ツール結果・発話・プランに出てくるかを確かめる。

答えと根拠の両方から「数字＋単位」を同じ規則で取り出し、単位をそろえた値（分・メートル・円・時刻の分）で突き合わせる。
迷うときは通す側に倒す（見逃しより誤検出の方が害が大きい）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from app.usecases.text import nfkc

_N = r"\d+(?:\.\d+)?"

# 範囲の端に付く単位（「30〜40分」「9〜17時」の左端は右端の単位を引き継ぐ）
_RANGE_UNIT = r"時間|分|時|km|キロメートル|キロ|メートル|m(?![a-zA-Z])|万円|円|°C|%|台|cm|kg|合目"

_RANGE = re.compile(
    rf"(?<![\d.:])(?P<a>{_N})\s*(?P<ua>{_RANGE_UNIT})?\s*(?:[〜~～\-–—ー]|から)\s*(?P<b>{_N})\s*(?P<ub>{_RANGE_UNIT})"
)

# 値を取り出す規則。先に書いたものが優先（「1時間30分」を「1時間」と「30分」に割らない）
_QUANTITY = re.compile(
    rf"""(?<![\d.:])(?:
      (?P<h>{_N})\s*時間(?:\s*(?P<hm>{_N})\s*分|(?P<hhalf>半))?
    | (?P<ampm>午前|午後)?\s*(?P<ch>\d{{1,2}}):(?P<cm>\d{{2}})(?![\d:])
    | (?P<ampm2>午前|午後)?\s*(?P<kh>\d{{1,2}})\s*時(?!間)(?:\s*(?P<km_>\d{{1,2}})\s*分|(?P<khalf>半))?
    | (?P<min>{_N})\s*分(?!の\s*[\d一二三四五六七八九十]|[けかれ析類野量岐布])
    | (?P<man>{_N})\s*万(?:\s*(?P<manrest>\d+))?\s*円
    | (?P<yen>{_N})\s*円
    | (?P<kmv>{_N})\s*(?:km|キロメートル|キロ)(?![a-zA-Z/])
    | (?P<mv>{_N})\s*(?:m|メートル)(?![a-zA-Z²/])
    | (?P<cmv>{_N})\s*cm(?![a-zA-Z])
    | (?P<kgv>{_N})\s*kg(?![a-zA-Z])
    | (?P<temp>-?{_N})\s*(?:°C|度C)
    | (?P<pct>{_N})\s*%
    | (?P<car>{_N})\s*台(?![風地所帳])
    | (?P<gou>{_N})\s*合目
    )""",
    re.X,
)

# 出典の括弧・コードの囲み・「出典」の行は照合しない（見出しの中の数字）
_CITATION_PAREN = re.compile(r"[（(][^）)]*(?:出典|\.md|\d{1,2}編)[^）)]*[）)]")
_CODE_SPAN = re.compile(r"`[^`]*`")
_CITATION_LINE = re.compile(r"^[ \t>*-]*(?:出典|参考|Source)[:：].*$", re.M)

# 「約・およそ・ほど」などの概数の言い方
_APPROX_BEFORE = re.compile(
    r"(?:約|およそ|おおよそ|大体|だいたい|ざっと|概ね|おおむね|最大|最長|最短|最低|少なくとも)\s*$"
)
_APPROX_AFTER = re.compile(r"^\s*(?:ほど|程度|前後|くらい|ぐらい|強|弱|以上|以下|未満|超)")
_APPROX_TOLERANCE = 0.1

# 「1時間あたり」「1分ごと」のような単位あたりの言い方（量の主張ではない）
_RATE_AFTER = re.compile(r"^\s*(?:あたり|当たり|当り|につき|ごと|毎)")

# 値を組み合わせて言うときの言葉。この文では、根拠の値の半分・倍・和・差も根拠とみなす
_DERIVED = re.compile(r"半額|半分|倍|合計|合わせ|あわせ|往復|総額|差額|割引|割増|プラス|加え|足し|計約|総計")

# JSON の項目名から単位を補う（ツール結果は {"duration_minutes_min": 180} のように単位を名前に持つ）
_KEYED = re.compile(r'(?P<key>minutes?|_min|yen|price|_km|_m)\w*\\?"\s*:\s*(?P<val>\d+(?:\.\d+)?)(?![\d.])')
_KEY_KIND = {
    "minute": ("dur", 1),
    "minutes": ("dur", 1),
    "_min": ("dur", 1),
    "yen": ("yen", 1),
    "price": ("yen", 1),
    "_km": ("m", 1000),
    "_m": ("m", 1),
}


@dataclass(frozen=True)
class Quantity:
    kind: str  # dur（分）| clock（0 時からの分）| yen | m | cm | kg | temp | pct | car | gou
    value: float
    span: str  # 答えの中の元の書き方
    approx: bool = False
    rate: bool = False  # 「1時間あたり」のような単位あたりの言い方


def _prep(text: str) -> str:
    """NFKC・桁区切りの除去・範囲の展開（「30〜40分」→「30分、40分」）。"""
    t = nfkc(text)
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)

    def expand(m: re.Match) -> str:
        ub = m.group("ub")
        return f"{m.group('a')}{m.group('ua') or ub}、{m.group('b')}{ub}"

    return _RANGE.sub(expand, t)


def strip_citations(text: str) -> str:
    """出典の括弧・コードの囲み・「出典:」の行を空白に置き換える（照合の対象から外す）。"""
    t = _CITATION_PAREN.sub(" ", text)
    t = _CODE_SPAN.sub(" ", t)
    return _CITATION_LINE.sub(" ", t)


def quantities(text: str) -> list[Quantity]:
    """文から「数字＋単位」を取り出し、単位をそろえた値にする。"""
    t = _prep(text)
    out: list[Quantity] = []
    for m in _QUANTITY.finditer(t):
        g = m.groupdict()
        span = m.group(0).strip()
        approx = bool(_APPROX_BEFORE.search(t[: m.start()]) or _APPROX_AFTER.search(t[m.end() :]))
        q: tuple[str, float] | None = None
        if g["h"] is not None:
            q = ("dur", float(g["h"]) * 60 + (float(g["hm"]) if g["hm"] else 30 if g["hhalf"] else 0))
        elif g["ch"] is not None:
            q = ("clock", _clock(int(g["ch"]), int(g["cm"]), g["ampm"]))
        elif g["kh"] is not None:
            minute = int(g["km_"]) if g["km_"] else 30 if g["khalf"] else 0
            q = ("clock", _clock(int(g["kh"]), minute, g["ampm2"]))
        elif g["min"] is not None:
            q = ("dur", float(g["min"]))
        elif g["man"] is not None:
            q = ("yen", float(g["man"]) * 10000 + (float(g["manrest"]) if g["manrest"] else 0))
        elif g["yen"] is not None:
            q = ("yen", float(g["yen"]))
        elif g["kmv"] is not None:
            q = ("m", float(g["kmv"]) * 1000)
        elif g["mv"] is not None:
            q = ("m", float(g["mv"]))
        elif g["cmv"] is not None:
            q = ("cm", float(g["cmv"]))
        elif g["kgv"] is not None:
            q = ("kg", float(g["kgv"]))
        elif g["temp"] is not None:
            q = ("temp", float(g["temp"]))
        elif g["pct"] is not None:
            q = ("pct", float(g["pct"]))
        elif g["car"] is not None:
            q = ("car", float(g["car"]))
        elif g["gou"] is not None:
            q = ("gou", float(g["gou"]))
        if q is not None:
            rate = bool(_RATE_AFTER.search(t[m.end() :])) or t[: m.start()].endswith("毎")
            out.append(Quantity(q[0], round(q[1], 2), span, approx, rate))
    return out


def _clock(h: int, m: int, ampm: str | None) -> float:
    if ampm == "午後" and h < 12:
        h += 12
    return float((h * 60 + m) % 1440)


class NumberGrounding:
    """根拠の文章から取り出した値の集まり。照合のたびに作り直さないよう、根拠ごとに 1 つ作る。"""

    def __init__(self, source: str):
        self.values: dict[str, set[float]] = {}
        for q in quantities(source):
            self.values.setdefault(q.kind, set()).add(q.value)
        for m in _KEYED.finditer(nfkc(source)):
            kind, factor = _KEY_KIND.get(m.group("key"), (None, 0))
            if kind is not None:
                self.values.setdefault(kind, set()).add(round(float(m.group("val")) * factor, 2))

    def has(self, q: Quantity) -> bool:
        vals = self.values.get(q.kind, set())
        if q.kind == "clock":
            return any((q.value - v) % 720 == 0 for v in vals)
        if q.value in vals:
            return True
        if q.kind == "temp":
            return any(abs(q.value - v) < 1 for v in vals)
        if q.approx and q.kind in {"dur", "m", "yen", "car"}:
            return any(abs(q.value - v) <= v * _APPROX_TOLERANCE for v in vals)
        return False

    def derived(self, q: Quantity) -> bool:
        """根拠の値の半分・倍・2 つの和や差か（「半額」「合計」「往復」のある文だけで使う）。"""
        vals = sorted(self.values.get(q.kind, set()))
        if q.kind == "clock":
            return False
        if any(q.value in (v / 2, v * 2) for v in vals):
            return True
        return any(q.value in (a + b, abs(a - b)) for i, a in enumerate(vals) for b in vals[i:])


@lru_cache(maxsize=8)
def _grounding(source: str) -> NumberGrounding:
    return NumberGrounding(source)


def number_violations(sentence: str, source: str) -> list[str]:
    """文の中の「数字＋単位」のうち、根拠（source）に同じ値が無いものの書き方。"""
    grounding = _grounding(source)
    qs = quantities(strip_citations(sentence))
    derived_ok = bool(_DERIVED.search(nfkc(sentence)))
    # 同じ文の中の 2 つの時刻の差は所要時間として言ってよい（「9:30→10:45」「13:45→15:00」から約 3 時間）
    clocks = [q.value for q in qs if q.kind == "clock"]
    gaps = {(a - b) % 1440 for a in clocks for b in clocks if a != b}
    out: list[str] = []
    for q in qs:
        if q.rate or grounding.has(q):
            continue
        if q.kind == "dur" and (
            q.value in gaps or (q.approx and any(abs(q.value - g) <= g * _APPROX_TOLERANCE for g in gaps))
        ):
            continue
        if derived_ok and grounding.derived(q):
            continue
        out.append(q.span)
    return out
