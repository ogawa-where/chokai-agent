"""SSE イベントの組み立てと、ターンで共有する定型文・定数・エラーの分類。

- 定型文・定数: エラー文・空の本文の定型文・プランのツール名・プラン後の検索の上限
- エラーの分類: vLLM 不達・時間切れ（error イベントの code を決める）
- SSE イベント: `{"event", "data"}` の組み立て
"""
from __future__ import annotations

import re
from typing import Any, Literal

import httpx
import openai

from app.schemas.chat import (
    DoneEvent,
    ToolEndEvent,
    ToolStartEvent,
)
from app.usecases.i18n import t

# 定型文・定数
# ---------------------------------------------------------------------------

ERROR_UNREACHABLE = t("error.unreachable")


ERROR_GENERIC = t("error.generic")


# LLM が本文を1文字も返さずに終わったときの定型文（思考モデルが出力枠を推論で使い切る等）。
# 無言で終わると「入ってよいか」等の安全の質問に答えないまま会話が止まるため、必ず何か返す
EMPTY_ANSWER = t("answer.empty")


# 照合で本文がすべて落ちたときの定型文（通常のターン）
NO_GROUNDED_ANSWER = t("answer.no_grounded")


# 日本語でない発話のターン（lang.py）で使う英語版
EMPTY_ANSWER_EN = t("answer.empty", "en")


NO_GROUNDED_ANSWER_EN = t("answer.no_grounded", "en")


# plan_day と同時・以後に実行できる検索（search・grep）の回数（設計書 field-experiment-design §5.3）。3回目は実行せず
# POST_PLAN_INSTRUCTION を返す
POST_PLAN_SEARCH_MAX = 2


FACT_NOT_GROUNDED = t("answer.fact_not_grounded")


PLAN_TOOL_NAMES = frozenset({'plan_day', 'edit_plan'})


# エラーの分類
# ---------------------------------------------------------------------------


def _network_failures(exc: BaseException) -> list[BaseException]:
    """vLLM との通信の失敗とみなす例外：例外そのもの、または openai の例外の直接の原因（httpx の接続・時間切れ）。
    原因の連鎖を奥までたどらない（DB の接続リセットや、通信エラーの処理中に出た別の誤りまで「不達」にしない）。"""
    found = [exc]
    if isinstance(exc, openai.APIError) and exc.__cause__ is not None:
        found.append(exc.__cause__)
    return [e for e in found if isinstance(e, (openai.APIConnectionError, httpx.ConnectError, httpx.TimeoutException))]


def looks_unreachable(exc: BaseException) -> bool:
    """vLLM 不達か（04編 §5: recoverable: false で返す）。openai の APIConnectionError・APITimeoutError と httpx の接続・時間切れだけ。"""
    return bool(_network_failures(exc))


def error_code(exc: BaseException) -> Literal["llm_timeout", "llm_unreachable"]:
    """不達のうち、時間切れは llm_timeout、ほかは llm_unreachable（ErrorEvent.code。最終レビュー I3）。"""
    timed_out = any(isinstance(e, (openai.APITimeoutError, httpx.TimeoutException)) for e in _network_failures(exc))
    return "llm_timeout" if timed_out else "llm_unreachable"


# SSE イベント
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
