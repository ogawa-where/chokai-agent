"""システムプロンプトに足すブロック（日付・英語の指示）と、問いの型の判定（H 型の事前 grep・ツール併用の案内）。"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Sequence
from datetime import datetime

from app.catalog.knowledge_store import load_aliases
from app.core.settings import Settings
from app.usecases.answers.facility_questions import (
    PLAN_REQUEST_HINT,
)
from app.usecases.lang import EN, language_block
from app.usecases.planning.core.dates import JST, weekday_ja

logger = logging.getLogger(__name__)


# 日本語でない発話のターンの、固有名の書き方（路線名を勝手に英訳したり、日本語の文の断片を残したりしないため）。
# lang.language_block のあとに足す（固定のプロンプトには入れない）
EN_NAME_RULES = (
    "Names: use the English names above as written. For other Japanese names, romanize only a reading you are "
    "sure of; if unsure, write the Japanese name as it appears in the tool results. Never invent or translate "
    "names. Apart from a name in parentheses, do not put Japanese words or phrases in the answer."
)


def current_date_block(turn=None) -> str:

    now = getattr(turn, "now", None) or datetime.now(JST)
    day = now.astimezone(JST).date()
    return f"今日は{day.year}年{day.month}月{day.day}日（{weekday_ja(day)}）（日本時間）"


def english_turn_block(settings: Settings | None = None) -> str:
    return (
        language_block(settings)
        + '\nFor unconfirmed points, say "I couldn\'t confirm this in the materials I have".\n'
        + EN_NAME_RULES
    )


_DESCRIPTIVE_CUE = re.compile(
    r"どんな|雰囲気|景色|様子|特徴|魅力|見どころ|おすすめ(?:の|は)|とは|"
    r"what is it like|what's it like|atmosphere|scenery|view|what can (?:we|i) see|highlights",
    re.I,
)


_FACILITY_DETAIL_CUE = re.compile(
    r"予約|料金|電話|営業時間|収容|定員|price|phone|hours|reservation|capacity",
    re.I,
)


def facility_alias_heads(user_text: str) -> set[str]:
    """併用案内と事前 grep で同じ施設別名を解決する。"""
    text = unicodedata.normalize("NFKC", user_text).casefold()
    return {
        head
        for head, alts in load_aliases().items()
        if any(unicodedata.normalize("NFKC", name).casefold() in text for name in (head, *alts))
    }


_H_DESCRIPTIVE_CUE = re.compile(
    r"どんな|雰囲気|景色|様子|特徴|魅力|見どころ|what is it like|what's it like|atmosphere|scenery|view", re.I
)


_H_PLAN_CUE = re.compile(r"\b(?:plan|itinerary|trip|course)\b", re.I)


def h_shape_head(user_text: str) -> str | None:
    """単一施設の諸元と描写を聞くH型だけ事前 grep する。"""
    if (
        PLAN_REQUEST_HINT.search(user_text)
        or _H_PLAN_CUE.search(user_text)
        or not _FACILITY_DETAIL_CUE.search(user_text)
        or not _H_DESCRIPTIVE_CUE.search(user_text)
    ):
        return None
    heads = facility_alias_heads(user_text)
    return next(iter(heads)) if len(heads) == 1 else None


def tool_combo_hint(user_text: str, tools_so_far: Sequence[str], lang: str) -> str | None:
    """最初のツール結果だけに添える併用の案内（履歴は現在の呼び出しを含む）。"""
    if len(tools_so_far) != 1:
        return None
    if tools_so_far[0] == "grep_knowledge" and _DESCRIPTIVE_CUE.search(user_text):
        return (
            "Note: use search_knowledge for the descriptive part (atmosphere, scenery)."
            if lang == EN
            else "※ 雰囲気・景色などの説明は search_knowledge で補えます。"
        )
    if tools_so_far[0] == "search_knowledge" and _FACILITY_DETAIL_CUE.search(user_text):
        if facility_alias_heads(user_text):
            return (
                "Note: use grep_knowledge for the facility details (reservation, price, phone)."
                if lang == EN
                else "※ 予約・料金・電話などの諸元は grep_knowledge で確かめられます。"
            )
    return None
