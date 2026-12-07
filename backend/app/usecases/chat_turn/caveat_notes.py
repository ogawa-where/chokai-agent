"""問いの場所・行為に合う安全上の注意（caveats.py の規則の文）を本文に足すかの判定と組み立て。"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.usecases import plan_day as plan_day_module
from app.usecases.answer_check import (
    TurnSources,
    fact_name_groups,
    out_of_scope_terms,
)
from app.usecases.caveats import render_caveats, required_caveats
from app.usecases.conversation_memory import (
    novel_caveats,
)
from app.usecases.lang import JA
from app.usecases.placeless import (
    PlacelessHint,
)
from app.usecases.tools import (
    SEARCH_TOOL_NAMES,
)

logger = logging.getLogger(__name__)


def caveats_apply(user_text: str, tools_used: Sequence[str], hint: PlacelessHint | None,
                   tool_texts: list[str], settings: Settings) -> bool:
    """安全上の注意を足すターンか。場所を聞き返すターン・検索しなかったターン（挨拶・範囲外の申告）・
    範囲外の対象の問い（岩木山など）には足さない。"""
    if hint is not None and not hint.from_plan:
        return False
    if not any(t in SEARCH_TOOL_NAMES for t in tools_used):
        return False
    try:
        groups = fact_name_groups(get_planning_data(settings))
        if out_of_scope_terms(user_text, TurnSources(tool_texts=tool_texts, user_text=user_text), groups):
            return False
    except Exception:
        logger.exception("caveats: 範囲外の判定に失敗した")
        return False
    return True


def caveat_block(user_text: str, answer_text: str, now, settings: Settings, lang: str = JA, history=()) -> str:
    """答えに足す安全上の注意（caveats.py）。足すものが無い・失敗したときは空文字。"""

    try:
        when = (now or datetime.now(plan_day_module.JST)).astimezone(plan_day_module.JST)
        cav = required_caveats(user_text, answer_text, when, get_planning_data(settings))
        return render_caveats(novel_caveats(cav, history, user_text, lang, render_caveats), lang=lang)
    except Exception:  # 注意が作れなくても答えは返す
        logger.exception("caveats: 注意を選べなかった")
        return ""
