"""グラフの状態（TurnState）・メッセージ変換・グラフが共有する道具（GraphDeps）。

TurnState は1ユーザーターンの状態。GraphDeps は build_graph が1回だけ作り、各ノード（agent・presearch・
force_answer・tools）へ引数で渡す束ねたモデルと設定。
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Required, TypedDict, cast

from langchain_core.messages import AIMessage, AnyMessage, BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph.message import add_messages

from app.core.errors import ChokaiError
from app.core.settings import Settings
from app.usecases.lang import EN, JA
from app.usecases.prompts.answer import BUDGET_INSTRUCTION, BUDGET_INSTRUCTION_EN


class TurnState(TypedDict, total=False):
    """1ユーザーターンの状態（R10 で確定した4項目＋制御用フラグ）。"""

    messages: Required[Annotated[list[AnyMessage], add_messages]]
    tool_call_count: int
    context_chars_used: int
    seen_chunk_ids: list[str]
    forced: bool  # 予算枯渇で「ここまでの情報で回答」を注入済み
    error_tool: str | None  # 直前に例外を出したツール名
    error_streak: int  # 同一ツールの連続例外回数（2でループ打ち切り）
    planned: bool  # plan_day を呼んだ（以後は scope_note を外す。21編 §14）
    plan_end: bool  # plan_day のあと LLM を呼ばずに終える（本文はコードが書く）
    post_plan_searches: int  # plan_day と同時・以後に実行した検索の回数（POST_PLAN_SEARCH_MAX まで。§5.3）
    presearch_queries: list[str]  # 場所の書かれていない質問で、コードが先に検索するクエリ（場所ごと）
    presearched: bool  # 先の検索で結果があった → LLM はツール無しで書くだけ


class ToolFailure(ChokaiError, RuntimeError):
    """同一ツールが2回連続で例外（04編 §5: error で打ち切り）。"""


# ---------------------------------------------------------------------------
# メッセージ変換
# ---------------------------------------------------------------------------



# ---------------------------------------------------------------------------
# メッセージ変換
# ---------------------------------------------------------------------------


def to_lc_messages(messages: Iterable[Any]) -> list[BaseMessage]:
    """API の {role, content} 列を LangChain メッセージへ（system は受け付けない）。"""
    out: list[BaseMessage] = []
    for m in messages:
        if isinstance(m, BaseMessage):
            out.append(m)
            continue
        role = m["role"] if isinstance(m, dict) else m.role
        content = m["content"] if isinstance(m, dict) else m.content
        if role == "user":
            out.append(HumanMessage(content=content))
        elif role == "assistant":
            out.append(AIMessage(content=content))
        else:  # pragma: no cover - routers 層で 422 にしている
            raise ValueError(f"未対応の role: {role}")
    return out



def budget_instruction(lang: str = JA) -> str:
    return BUDGET_INSTRUCTION_EN if lang == EN else BUDGET_INSTRUCTION


def initial_state(messages: Iterable[Any], presearch_queries: Sequence[str] = ()) -> TurnState:
    """ターン開始時の状態（予算の消費・失敗・フラグはすべて初期値）。"""
    return TurnState(
        presearch_queries=list(presearch_queries),
        presearched=False,
        messages=cast(list[AnyMessage], to_lc_messages(messages)),
        tool_call_count=0,
        context_chars_used=0,
        seen_chunk_ids=[],
        forced=False,
        error_tool=None,
        error_streak=0,
        planned=False,
        post_plan_searches=0,
        plan_end=False,
    )


# ---------------------------------------------------------------------------
# 応答トークンの取り出し（04編 §2.2: 最終応答のみを流す）
# ---------------------------------------------------------------------------


@dataclass
class GraphDeps:
    """build_graph が作る、各ノードが共有する束ねたモデルとツール・設定。"""

    llm: Any
    bound: Any  # 全ツールを束ねたモデル
    forced_first: Any  # ターン最初の1回だけツール呼び出しを強制するモデル（05編 §7.1-1）
    post_plan: Any  # プランのあとに渡す検索だけのモデル
    tools: list[Any]
    tools_by_name: dict[str, Any]
    search_tools: list[Any]
    settings: Settings
    store: Any
    system_prompt: str


def config_turn(config: RunnableConfig | None) -> Any:
    """RunnableConfig に載せた PlanTurn（無ければ None）。"""
    return (config.get("configurable") or {}).get("plan_turn") if config else None


def config_user_text(config: RunnableConfig | None) -> str:
    """そのターンの利用者の発話。"""
    return getattr(config_turn(config), "user_text", "") or ""


def is_question_turn(config: RunnableConfig | None) -> bool:
    """plan_day を表示中のプランへの質問として扱った（組み直していない。§5.3）。検索して答える。"""
    return bool(getattr(config_turn(config), "question", False))
