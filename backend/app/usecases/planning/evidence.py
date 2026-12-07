"""LLM の evidence（発話の語句）を最新の発話と照合する関数。幅・句読点をならして比べる。
"""
from __future__ import annotations

import re
import unicodedata

from app.usecases.text import clip_words, nfkc

_PUNCT = re.compile(r"[\s「」『』（）()、。，．,.!！?？・…〜~\"'“”‘’ー-]")


def strip_punct_lower(text: str) -> str:
    """幅（NFKC）・空白・句読点・長音をならして小文字にする。"""
    return _PUNCT.sub("", nfkc(text)).lower()


_AGE_WORDS = re.compile(r"年生|歳|才|園|幼|未就学|赤ちゃん|乳児|小学|小[1-6一二三四五六]|中学|中[1-3一二三]|高校|低学年|高学年|grade|years? old|year-old|age[ds]?\s+\d")


def evidence_ok(evidence: str | None, user_text: str) -> bool:
    ev = strip_punct_lower(evidence or "")
    return bool(ev) and ev in strip_punct_lower(user_text)


def interest_evidence(evidence: str, user_text: str) -> str | None:
    """Recover the actual spoken substring even when evidence_ok normalizes width/case."""
    target = strip_punct_lower(evidence)
    if not target:
        return None
    chars, indices = [], []
    for index, char in enumerate(user_text):
        normalized = strip_punct_lower(char)
        chars.extend(normalized)
        indices.extend([index] * len(normalized))
    start = "".join(chars).find(target)
    if start < 0:
        return None
    spoken = user_text[indices[start]:indices[start + len(target) - 1] + 1]
    return clip_words("".join(c for c in spoken if not unicodedata.category(c).startswith("P")).strip(), 40) or None


NEGATIVE_CUES = ("嫌", "苦手", "いらな", "要らな", "外し", "はず", "やめ", "止め", "興味な", "興味がな", "関心な",
                 "しない", "したくな", "行かな", "避け", "控え", "不要", "なしで", "抜き", "パス", "飽き",
                 "もういい", "十分", "しません", "以外", "なくてもいい", "なくていい")


def has_negative_cue(evidence: str) -> bool:
    """嫌い・控えるの根拠になる言葉があるか。「車がない」「時間がない」のような事実だけでは嫌いとみなさない。"""
    t = strip_punct_lower(evidence)
    return any(c in t for c in NEGATIVE_CUES)
