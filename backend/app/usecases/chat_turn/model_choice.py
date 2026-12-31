"""エージェントの各手で、どのツールをどう束ねたモデルを呼ぶかを決める（`model_for`）。

状態（予算枯渇・先行検索済み・プラン後）→ 質問・安全・天気 → プランの有無と発話の種類、の順に
見て、ツール無し・検索だけ・plan_day を強制・全ツール などを返す。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from langchain_core.runnables import RunnableConfig

from app.catalog.activity_store import get_planning_data
from app.usecases.answers.forecast import forecast_question
from app.usecases.chat_turn.graph_state import GraphDeps, TurnState, config_turn, config_user_text, is_question_turn
from app.usecases.chat_turn.sse_events import POST_PLAN_SEARCH_MAX
from app.usecases.dialogue.edit_requested import edit_requested
from app.usecases.dialogue.plan_day_routing import (
    default_plan_request,
    info_request,
    new_plan_request,
    pending_plan_allowed,
    plan_intent,
    resume_plan_request,
)
from app.usecases.dialogue.question_intent import conditional_consultation, question_not_plan
from app.usecases.plan_edit_tool import edit_plan
from app.usecases.planning.core.dates import JST
from app.usecases.planning.read.day_shape import day_shape_request
from app.usecases.planning.read.edit_parse import is_plan_question, is_plan_reflection
from app.usecases.planning.read.request_kind import (
    asks_fact_beyond_plan,
    bare_recommendation,
    has_question_clause_after_request,
    is_question,
    safety_question,
    wants_plan_first,
)
from app.usecases.planning.run.plan_readers import normal_plan_readers, recognized_plan_request


def bind_plan_first(llm: Any, tools: Any, name: str = "plan_day") -> Any:
    """OpenAI 互換の名前指定、非対応なら従来束縛。"""
    try:
        return llm.bind_tools(
            tools,
            tool_choice={"type": "function", "function": {"name": name}},
        )
    except (ValueError, TypeError, NotImplementedError):
        return llm.bind_tools(tools, tool_choice="required")


def may_search_after_plan(deps: GraphDeps, state: TurnState, config: RunnableConfig | None) -> bool:
    """plan_day のあとに検索を許すか（POST_PLAN_SEARCH_MAX 回まで）。発話が個別の事実を聞いていて、予算が残っている。"""
    settings = deps.settings
    return (
        settings.allow_search_after_plan
        and state.get("post_plan_searches", 0) < POST_PLAN_SEARCH_MAX
        and state.get("tool_call_count", 0) < settings.loop_max_tool_calls
        and state.get("context_chars_used", 0) < settings.turn_budget_chars
        and (
            asks_fact_beyond_plan(config_user_text(config))
            or has_question_clause_after_request(config_user_text(config))
            or is_question_turn(config)
        )
    )


def _state_model(deps: GraphDeps, state: TurnState, config: RunnableConfig | None) -> Any | None:
    """グラフの状態だけで決まる場合（予算枯渇・先行検索済み・プラン後）。決まらなければ None。"""
    if state.get("forced"):  # 予算枯渇後はツール無しで書かせる
        return deps.llm
    if state.get("presearched"):
        # 場所の書かれていない質問: 場所ごとの検索はコードが済ませた。書くだけ（追加の検索で遅くしない）
        return deps.llm
    if state.get("planned"):
        # plan_day のあとはツール無しで短い説明文を書かせる。ツールを残すと
        # scope_note・plan_day の再呼び出しや検索を挟み、説明文が10〜20秒遅れ、
        # 検索結果の体験名で照合に落ちることがあった。
        # ただし発話がプランと一緒に個別の事実を聞いているときは、検索（search・grep）だけを
        # POST_PLAN_SEARCH_MAX 回まで渡す（事実を次のターンに回さない）
        return deps.post_plan if may_search_after_plan(deps, state, config) else deps.llm
    return None


def _question_model(deps: GraphDeps, state: TurnState, turn: Any) -> Any | None:
    """質問・安全・天気の問いは、検索（または get_forecast）だけを渡す。該当しなければ None。"""
    llm, search_tools, settings = deps.llm, deps.search_tools, deps.settings
    if turn and turn.ask_only:
        if not state.get("tool_call_count", 0) and search_tools and settings.force_first_tool_call:
            return llm.bind_tools(search_tools, tool_choice="required")
        return deps.post_plan
    if turn and safety_question(turn.user_text):
        if not state.get("tool_call_count", 0) and search_tools:
            return llm.bind_tools(search_tools, tool_choice="required")
        return deps.post_plan
    if turn and forecast_question(turn.user_text) and "get_forecast" in deps.tools_by_name:
        if not state.get("tool_call_count", 0):
            return bind_plan_first(llm, [deps.tools_by_name["get_forecast"]], "get_forecast")
        return llm
    return None


def _intake_gate(deps: GraphDeps, state: TurnState, turn: Any, pending: bool) -> tuple[Any | None, bool | None]:
    """プラン無しの曖昧な相談・肯定は聞き取りへ。ツールを絞るときはそのモデルを返す。

    戻り値は (絞ったモデル or None, plan_day を使ってよいか or None)。
    """
    llm, tools, settings = deps.llm, deps.tools, deps.settings
    # プラン無しの曖昧な相談・肯定は聞き取りへ。質問待ちは、
    # 問いへの答え・条件の変更だけを通し、雑談・検索の間もカードを残す
    if not (turn and (pending or not turn.plan_payload)):
        return None, None
    today = (turn.now or datetime.now(JST)).date()
    allowed = (
        pending_plan_allowed(turn.plan_payload, turn.user_text, turn.lang, today, get_planning_data(settings))
        if pending
        else (
            plan_intent(turn.user_text, today)
            or default_plan_request(turn.user_text, turn.lang, today)
            or resume_plan_request(turn.user_text, turn.prev_assistant, turn.lang)
        )
    )
    if question_not_plan(turn.user_text, turn.lang) and not conditional_consultation(turn.user_text):
        allowed = False
    if not allowed:
        ordinary = [tool for tool in tools if tool.name != "plan_day"]
        if not ordinary:
            return llm, allowed
        if not state.get("tool_call_count", 0) and settings.force_first_tool_call:
            return llm.bind_tools(ordinary, tool_choice="required"), allowed
        return llm.bind_tools(ordinary), allowed
    return None, allowed


def _plan_tool_model(deps: GraphDeps, state: TurnState, turn: Any) -> Any:
    """プランの有無・質問待ち・発話の種類から、plan_day／edit_plan／検索のどれを強制するかを決める。"""
    llm, tools, tools_by_name, settings = deps.llm, deps.tools, deps.tools_by_name, deps.settings
    search_tools, post_plan = deps.search_tools, deps.post_plan
    shown = bool(turn and turn.plan_payload and turn.plan_payload.status == "ok")
    active_tools = (
        [*tools, edit_plan]
        if shown and "edit_plan" in tools_by_name and not any(t.name == "edit_plan" for t in tools)
        else tools
    )
    pending = bool(turn and turn.plan_payload and turn.plan_payload.status.startswith("need_"))
    gated, allowed = _intake_gate(deps, state, turn, pending)
    if gated is not None:
        return gated
    if (
        turn
        and not turn.plan_payload
        and allowed
        and not state.get("tool_call_count", 0)
        and "plan_day" in tools_by_name
    ):
        return bind_plan_first(llm, tools)
    if turn and is_plan_reflection(turn.user_text):
        return llm
    if (
        turn
        and shown
        and new_plan_request(turn.user_text)
        and not state.get("tool_call_count", 0)
        and "plan_day" in tools_by_name
    ):
        return bind_plan_first(llm, tools)  # 表示中のプランがあっても、新しいプランの相談は plan_day へ
    if pending and not state.get("tool_call_count", 0) and "plan_day" in tools_by_name:
        return bind_plan_first(llm, tools)  # 問いへの答え・条件の変更（plan_day が読む）
    if (
        turn
        and turn.plan_payload
        and not pending
        and not new_plan_request(turn.user_text)
        and (
            is_plan_question(turn.user_text)
            or info_request(turn.user_text)
            or (is_question(turn.user_text) and not recognized_plan_request(turn))
        )
    ):
        # 表示中のプランへの問いは検索だけを渡す。最初の1回は検索を強制する（強制が無いと
        # 検索せずに「確認できませんでした」と答えた）
        if not state.get("tool_call_count", 0) and search_tools and settings.force_first_tool_call:
            return llm.bind_tools(search_tools, tool_choice="required")
        return post_plan
    if not state.get("tool_call_count", 0):
        if shown and "edit_plan" in tools_by_name and edit_requested(turn) and not normal_plan_readers(turn):
            return bind_plan_first(llm, active_tools, "edit_plan")
        if (
            turn is not None
            and turn.plan_payload is not None
            and turn.plan_payload.status in ("ok", "no_plan")
            and (
                recognized_plan_request(turn)
                or (
                    turn.plan_payload.question
                    and turn.plan_payload.question.kind == "lunch"
                    and day_shape_request("lunch " + turn.user_text)
                )
            )
            and "plan_day" in tools_by_name
        ):
            return bind_plan_first(llm, tools)
        # 表示済みプランでは判定しない。
        if (
            turn is not None
            and turn.plan_payload is None
            and "plan_day" in tools_by_name
            and (wants_plan_first(turn.user_text) or bare_recommendation(turn.user_text))
        ):
            return bind_plan_first(llm, tools)
        if shown:
            return (
                llm.bind_tools(active_tools, tool_choice="required")
                if settings.force_first_tool_call
                else llm.bind_tools(active_tools)
            )
        return deps.forced_first
    return llm.bind_tools(active_tools) if shown else deps.bound


def model_for(deps: GraphDeps, state: TurnState, config: RunnableConfig | None = None) -> Any:
    """この手で呼ぶモデル（ツールの束ね方込み）を返す。"""
    model = _state_model(deps, state, config)
    if model is not None:
        return model
    turn = config_turn(config)
    model = _question_model(deps, state, turn)
    if model is not None:
        return model
    return _plan_tool_model(deps, state, turn)
