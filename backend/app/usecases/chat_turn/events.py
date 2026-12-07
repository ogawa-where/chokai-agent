"""SSE イベント（`{"event", "data"}`）の組み立て。"""
from __future__ import annotations

import logging
import re
from typing import Any

from app.schemas.chat import (
    DoneEvent,
    ToolEndEvent,
    ToolStartEvent,
)
from app.usecases.chat_turn.constants import PLAN_TOOL_NAMES

logger = logging.getLogger(__name__)


# SSE ストリーム
# ---------------------------------------------------------------------------


def sse_event(name: str, model: Any) -> dict:
    return {"event": name, "data": model.model_dump(exclude_none=True)}


def done_event(*, highlights: list[Any] | None = None, tool_calls: int = 0) -> dict:
    """途中で返す経路の done。finish_reason=stop・citations 空・context_chars_used=0 は全経路で同じ。"""
    return sse_event('done', DoneEvent(highlights=[] if highlights is None else highlights, finish_reason='stop',
                                    citations=[], tool_calls=tool_calls, context_chars_used=0))


def tool_start_event(run_id: str, tool: str, args: Any, *, presearch: bool = False) -> ToolStartEvent:
    args = args if isinstance(args, dict) else {}
    queries = args.get("queries")
    pattern = args.get("pattern")
    if tool in PLAN_TOOL_NAMES:
        label = "プランを組んでいます"
    elif queries:
        label = "鳥海の情報を探しています: " + " / ".join(str(q) for q in queries)
    elif pattern:
        label = f"表記で検索中: {pattern}"
    elif tool == "scope_note":
        label = "ご案内できる範囲かを確かめています"
    else:
        label = "検索中"
    return ToolStartEvent(
        id=run_id,
        tool=tool,
        label=label,
        queries=[str(q) for q in queries] if queries else None,
        pattern=str(pattern) if pattern else None,
        presearch=presearch,
        out_of_scope=tool == "scope_note" and bool(re.search(
            r"無関係|関係な|範囲外|関連(?:が)?な|unrelated|out of scope|not related|irrelevant", str(args.get("reason") or ""), re.I)),
    )


def plan_tool_end(run_id: str, payload: Any, elapsed_ms: int) -> ToolEndEvent:
    """plan_day の tool_end（hit_count＝体験を置いた枠の数、no_hit＝プランが無い）。"""
    if payload is None:
        return ToolEndEvent(id=run_id, tool="plan_day", no_hit=True, elapsed_ms=elapsed_ms)
    n = sum(1 for s in payload.slots if s.activity_id)
    return ToolEndEvent(id=run_id, tool="plan_day", hit_count=n, no_hit=n == 0, elapsed_ms=elapsed_ms)
