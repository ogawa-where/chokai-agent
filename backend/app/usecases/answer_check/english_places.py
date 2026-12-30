"""英語の答えに出る、作られた地名の検出と除去。"""

from __future__ import annotations

import re

from app.usecases.answer_check.common import _CITATION_HINT
from app.usecases.answer_check.turn_types import TurnSources
from app.usecases.lang import EN, english_names, text_language

# 英語の答えの地名。英語の地名表（lang.english_names）・発話・ツール結果・公園の市町村名に無いローマ字の
# 地名を含む括弧書きは外す（「Aomoto Prefectural Road 58, Katakai-Yajima line」のように地名を作ることがある）。
# 地の文の地名は直さない（決まった直し方が無い）。
# 日本語の断片（「(ペットは入山禁止 / 連れての入山は禁止)」）の括弧書きも外す（名前だけの括弧は残す）
_ROMAJI_SYL = (
    r"(?:(?:kk|ss|tt|pp|cch)?(?:ky|gy|sh|ch|ny|hy|my|ry|by|py|j|ts|[kgsztdnhbpmyrwf])?"
    r"[aiueoāīūēōâîûêô]|n(?![aiueoyāīūēō]))"
)


_ROMAJI = re.compile(rf"(?:{_ROMAJI_SYL})+", re.I)


_CAP_WORD = re.compile(r"(?<![A-Za-z])[A-Z][a-zāīūēōâîûêô]{3,}(?![A-Za-z])")


# ローマ字の形をしている英語の語（地名とみなさない）
_EN_ROMAJI_LIKE = {
    "some",
    "same",
    "take",
    "made",
    "make",
    "more",
    "here",
    "name",
    "home",
    "note",
    "ride",
    "side",
    "wide",
    "hike",
    "site",
    "gate",
    "date",
    "rate",
    "time",
    "come",
    "gone",
    "done",
    "none",
    "one",
    "tone",
    "zone",
    "nine",
    "mine",
    "fine",
    "line",
    "wine",
    "dine",
    "safe",
    "game",
    "came",
    "tame",
    "sure",
    "pure",
    "use",
    "rope",
    "hope",
    "nature",
    "future",
    "route",
    "yoga",
    "karate",
    "sake",
    "tofu",
    "sushi",
    "anime",
    "tune",
    "dune",
    "june",
    "rare",
    "care",
    "dare",
    "mere",
    "were",
    "wire",
    "fire",
    "hire",
    "tire",
}


# 公園の市町村・地区・主な場所のローマ字（英語の地名表に無いが、ナレッジの範囲のもの）
BASE_ROMAJI = {
    "chokai",
    "akita",
    "yamagata",
    "nikaho",
    "kisakata",
    "konoura",
    "kanaura",
    "yuza",
    "sakata",
    "yurihonjo",
    "honjo",
    "yashima",
    "yajima",
    "tobishima",
    "fukura",
    "hokodate",
    "haraigawa",
    "nakajimadai",
    "shishigahana",
    "mototaki",
    "kotaki",
    "hottai",
    "tamasudare",
    "ninotaki",
    "dewa",
    "tohoku",
    "shonai",
    "japan",
    "tokyo",
    "sendai",
    "niigata",
    "agariko",
    "detsubo",
    "marimo",
    "ottomo",
    "fujisato",
    "nishihama",
    "takinokoya",
    "ohira",
    "oomonoimi",
    "omonoimi",
    "jinja",
    "taki",
    "yama",
    "onsen",
    "hama",
    "ike",
    "kumadas",
    "kuwanokidai",
    "chokaisan",
    "ugo",
    "yuzamachi",
    "fukiura",
    "warabioka",
}


_JA_FRAGMENT = re.compile(r"[ぁ-ゖ]")


def _is_romaji_name(word: str) -> bool:
    w = word.lower()
    return w not in _EN_ROMAJI_LIKE and _ROMAJI.fullmatch(w) is not None


def english_place_vocabulary(sources: TurnSources | None = None, settings=None) -> frozenset[str]:
    """英語の答えで使ってよいローマ字の語（英語の地名表・公園の地名・発話とツール結果のラテン文字の語）。"""
    words = set(BASE_ROMAJI)
    try:
        _, pairs = english_names(settings)
        for _, en in pairs:
            words |= {w.lower() for w in re.findall(r"[A-Za-zāīūēōâîûêô]+", en)}
    except Exception:  # noqa: BLE001 - 表が読めなくても公園の地名で照合する
        pass
    if sources is not None:
        words |= {w.lower() for w in re.findall(r"[A-Za-zāīūēōâîûêô]+", sources.user_text + "\n" + sources.tools)}
    return frozenset(words)


def unknown_place_words(text: str, vocabulary: frozenset[str]) -> list[str]:
    """ローマ字の形の固有名（大文字で始まる語。ハイフンの前後は別の語）のうち、vocabulary に無いもの。"""
    out: list[str] = []
    for m in _CAP_WORD.finditer(text):
        w = m.group(0)
        if w.lower() in vocabulary or not _is_romaji_name(w):
            continue
        out.append(w)
    return out


_ANY_PAREN = re.compile(r"\s?[（(]([^（）()\n]*)[）)]")


def fix_english_place_names(text: str, vocabulary: frozenset[str]) -> str:
    """英語の答えの括弧書きのうち、作った地名・日本語の文の断片を含むものを外す（日本語の答えはそのまま）。"""

    if text_language(text) != EN:
        return text

    def sub(m: re.Match) -> str:
        inner = m.group(1)
        line_start = text.rfind("\n", 0, m.start()) + 1
        line_end = text.find("\n", m.end())
        line = text[line_start : line_end if line_end >= 0 else len(text)]
        if _CITATION_HINT.search(line) or re.search(r"https?://", inner):
            return m.group(0)  # 出典の見出しの括弧・URL はそのまま
        if unknown_place_words(inner, vocabulary):
            return ""
        ja = "".join(re.findall(r"[ぁ-ゖァ-ヺー一-龯々]", inner))
        if len(ja) >= 6 and _JA_FRAGMENT.search(inner) and not re.search(r"[A-Za-z]", inner):
            return ""  # 「ペットは入山禁止 / 連れての入山は禁止」のような文の断片（名前の併記ではない）
        return m.group(0)

    return _ANY_PAREN.sub(sub, text)
