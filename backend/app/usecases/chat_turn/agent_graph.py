"""LangGraph のエージェントループを組み立てる（`build_graph`）と、agent・presearch・force_answer ノード。

グラフ: START →（場所の書かれていない質問なら presearch）→ agent →（tool_calls あり）→ budget_check →
tools → agent …、予算が尽きたら force_answer → agent。どのツールをどう束ねるかは model_choice、
ツールの実行は tool_node。`llm` を渡せばテストでモックに差し替えられる。
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Sequence
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from app.core.settings import Settings, get_settings
from app.usecases.chat_turn import llm_factory
from app.usecases.chat_turn.answer_stream import unanswered
from app.usecases.chat_turn.graph_state import (
    GraphDeps,
    TurnState,
    budget_instruction,
    config_user_text,
)
from app.usecases.chat_turn.model_choice import model_for
from app.usecases.chat_turn.prompt_blocks import current_date_block, h_shape_head
from app.usecases.chat_turn.tool_node import run_tools
from app.usecases.lang import EN, JA
from app.usecases.placeless import PRESEARCH_TOP_K
from app.usecases.plan_edit_tool import edit_plan
from app.usecases.prompts import SYSTEM_PROMPT
from app.usecases.prompts.answer import BUDGET_TOOL_MESSAGE, BUDGET_TOOL_MESSAGE_EN
from app.usecases.tools import SEARCH_TOOL_NAMES, TOOLS, TOOLS_BY_NAME, ToolContext, use_tool_context

logger = logging.getLogger(__name__)


def system_text(deps: GraphDeps, conf: dict, state: TurnState, may_search: bool = False) -> str:
    """システムプロンプト＋今日の日付・プランの要約・場所の書かれていない問いの指示・言語の指示。"""
    # 21編 §7.1: 今のプランの要約（600字以内）をシステムプロンプトの末尾に足す
    # 場所の書かれていない設備・きまりの問いへの指示（placeless.py）はプランの要約のあと
    hint = conf.get("placeless")
    place_hint = (hint.block(presearched=bool(state.get("presearched")), may_search=may_search)
                  if hint is not None else None)
    # 日本語でない発話のターンは、答えの言語と地名の英語表記の指示を最後に（lang.py）
    extra = [b for b in (current_date_block(conf.get("plan_turn")), conf.get("plan_block"), place_hint, conf.get("lang_block")) if b]
    return "\n\n".join([deps.system_prompt, *extra])


async def agent_node(deps: GraphDeps, state: TurnState, config: RunnableConfig) -> dict:
    """モデルを1回呼ぶ。先行検索のあとの生成が空なら、ツールありで1回だけ生成し直す。"""
    conf = (config.get("configurable") or {}) if config else {}
    messages = [SystemMessage(content=system_text(deps, conf, state)), *state["messages"]]
    reply = await model_for(deps, state, config).ainvoke(messages, config)
    if state.get("presearched") and not state.get("forced") and unanswered(
            reply, deps.settings.stream_token_grace_chars):
        # 先の検索のあとのツール無しの生成が空だった（実測 S023・S052: Qwen がツール無しの生成で
        # 検索を呼ぼうとし、tool_call の文字列だけ・思考だけを出して本文が空になった）。
        # 通常の流れ（ツールあり）で1回だけ生成し直す。以後は presearched を外す
        logger.warning("placeless: 先の検索のあとの本文が空だった（ツールありで生成し直す）")
        messages = [SystemMessage(content=system_text(deps, conf, state, may_search=True)), *state["messages"]]
        reply = await deps.bound.ainvoke(messages, config)
        return {"messages": [reply], "presearched": False}
    return {"messages": [reply]}


def route_agent(state: TurnState) -> str:
    """tool_calls があれば予算の確認へ、無ければ終わる。"""
    last = state["messages"][-1]
    return "budget_check" if getattr(last, "tool_calls", None) else END


async def budget_check(state: TurnState) -> dict:
    """予算の確認の通過点（判断は route_budget）。"""
    return {}


def route_budget(deps: GraphDeps, state: TurnState) -> str:
    """二重予算（03編 §3）。呼び出し回数・累積文字数のどちらかが尽きたら強制回答へ。"""
    settings = deps.settings
    if state.get("tool_call_count", 0) >= settings.loop_max_tool_calls:
        return "force_answer"
    if state.get("context_chars_used", 0) >= settings.turn_budget_chars:
        return "force_answer"
    return "tools"


async def presearch_node(deps: GraphDeps, state: TurnState, config: RunnableConfig) -> dict:
    """場所の書かれていない質問（placeless.py）: 候補の場所ごとの検索を、コードが1回の
    search_knowledge として先に実行する（queries を1本ずつ別に検索してまとめる）。

    LLM が場所ごとに検索を呼ぶと、ツール呼び出しの生成＋大きな結果を読む生成が重なり
    1ターン約25〜55秒かかった。ここで済ませれば LLM の生成は答えの1回だけになる。
    ツールは通常の経路（tool.ainvoke）で呼ぶので、SSE の tool_start／tool_end も普段どおり出る。
    結果が空・失敗なら何も足さず、従来どおり LLM に検索させる。
    """
    # 対話試験 2026-10-19 E5: 通常の実行経路で記録し、描写用のツールは残す。
    tools_by_name = deps.tools_by_name
    head = h_shape_head(config_user_text(config))
    if head and "grep_knowledge" in tools_by_name and not state.get("planned"):
        call = {"name": "grep_knowledge", "args": {"pattern": head},
                "id": "presearch_grep_1", "type": "tool_call"}
        request = AIMessage(content="", tool_calls=[call])
        result = await run_tools(deps, {**state, "messages": [*state["messages"], request]}, config)
        return {**result, "messages": [request, *result["messages"]]}
    queries = list(state.get("presearch_queries") or [])
    tool = tools_by_name.get("search_knowledge")
    if not queries or tool is None:
        return {}
    call = {"name": "search_knowledge", "args": {"queries": queries}, "id": "presearch_1",
            "type": "tool_call"}
    ctx = ToolContext(
        settings=deps.settings, store=deps.store, seen_chunk_ids=set(state.get("seen_chunk_ids") or []),
        tool_call_count=1, context_chars_used=state.get("context_chars_used", 0),
        plan_turn=(config.get("configurable") or {}).get("plan_turn") if config else None,
        per_query_top_k=PRESEARCH_TOP_K,
    )
    try:
        with use_tool_context(ctx):
            message = await tool.ainvoke(call, config)
    except asyncio.CancelledError:
        raise
    except Exception:  # 先の検索に失敗しても従来の流れで続ける
        logger.exception("placeless: 先の検索に失敗した")
        return {}
    content = str(getattr(message, "content", message))
    try:
        hits = (json.loads(content) or {}).get("hits") or []
    except (json.JSONDecodeError, TypeError, AttributeError):
        hits = []
    if not hits:
        logger.info("placeless: 先の検索で何も当たらなかった（LLM に検索させる）")
        return {}
    if not isinstance(message, ToolMessage):
        message = ToolMessage(content=content, tool_call_id=call["id"], name=call["name"])
    return {
        "messages": [AIMessage(content="", tool_calls=[call]), message],
        "tool_call_count": 1,
        "context_chars_used": ctx.context_chars_used + len(content),
        "seen_chunk_ids": sorted(ctx.seen_chunk_ids),
        "presearched": True,
    }


async def force_answer_node(state: TurnState, config: RunnableConfig) -> dict:
    """予算枯渇。保留中のツール呼び出しを未実行として閉じ、回答を指示する。"""
    conf = (config.get("configurable") or {}) if config else {}
    last = state["messages"][-1]
    out: list[BaseMessage] = [
        ToolMessage(
            content=BUDGET_TOOL_MESSAGE_EN if conf.get("lang", JA) == EN else BUDGET_TOOL_MESSAGE, tool_call_id=call["id"], name=call["name"]
        )
        for call in getattr(last, "tool_calls", [])
    ]
    out.append(HumanMessage(content=budget_instruction(conf.get("lang", JA))))
    return {"messages": out, "forced": True}


def make_deps(llm: Any, settings: Settings, tools: Sequence[Any] | None, store: Any, system_prompt: str) -> GraphDeps:
    """渡されたツールと llm から、ノードが共有する束ねたモデル・ツール表を作る。"""
    supplied_tools = list(tools if tools is not None else TOOLS)
    tools = [t for t in supplied_tools if t.name != "edit_plan"]
    tools_by_name = {t.name: t for t in tools} if tools is not None else TOOLS_BY_NAME
    if "plan_day" in tools_by_name or any(t.name == "edit_plan" for t in supplied_tools):
        tools_by_name["edit_plan"] = edit_plan
    llm = llm if llm is not None else llm_factory.build_llm(settings)
    bound = llm.bind_tools(tools) if tools else llm
    # ターン最初の1回だけツール呼び出しを強制する（05編 §7.1-1）。
    # 「検索せずに事前知識で答え、それらしい出典を書く」失敗をプロンプトでは塞げなかったため、
    # 構造で塞ぐ。挨拶・範囲外は scope_note を選べるので不自然にはならない。
    forced_first = (
        llm.bind_tools(tools, tool_choice="required")
        if tools and settings.force_first_tool_call
        else bound
    )
    # プランのあとに渡すのは検索（search・grep）だけ。回数は POST_PLAN_SEARCH_MAX まで（§5.3。以前は search
    # 1回きり：grep「獅子ヶ鼻湿原」が 01〜03編の行で上限に達し駐車場の行に届かなかったため。2回あれば言い換えられる）
    search_tools = [t for t in tools if t.name in SEARCH_TOOL_NAMES]
    post_plan = llm.bind_tools(search_tools) if search_tools else llm
    return GraphDeps(llm=llm, bound=bound, forced_first=forced_first, post_plan=post_plan, tools=tools,
                     tools_by_name=tools_by_name, search_tools=search_tools, settings=settings, store=store,
                     system_prompt=system_prompt)


def build_graph(
    llm=None,
    *,
    settings: Settings | None = None,
    tools: Sequence[Any] | None = None,
    store: Any | None = None,
    system_prompt: str = SYSTEM_PROMPT,
):
    """エージェントループを組み立てる（llm を渡せばテストでモックに差し替えられる）。"""
    settings = settings or get_settings()
    deps = make_deps(llm, settings, tools, store, system_prompt)

    async def agent(state: TurnState, config: RunnableConfig) -> dict:
        return await agent_node(deps, state, config)

    async def presearch(state: TurnState, config: RunnableConfig) -> dict:
        return await presearch_node(deps, state, config)

    async def tools_node(state: TurnState, config: RunnableConfig) -> dict:
        return await run_tools(deps, state, config)

    def route_start(state: TurnState, config: RunnableConfig) -> str:
        return "presearch" if (state.get("presearch_queries") or h_shape_head(config_user_text(config))) else "agent"

    graph = StateGraph(TurnState)
    graph.add_node("agent", agent)
    graph.add_node("budget_check", budget_check)
    graph.add_node("tools", tools_node)
    graph.add_node("force_answer", force_answer_node)
    graph.add_node("presearch", presearch)
    graph.add_conditional_edges(START, route_start,
                                {"presearch": "presearch", "agent": "agent"})
    graph.add_edge("presearch", "agent")
    graph.add_conditional_edges("agent", route_agent, {"budget_check": "budget_check", END: END})
    graph.add_conditional_edges(
        "budget_check", lambda st: route_budget(deps, st), {"tools": "tools", "force_answer": "force_answer"}
    )
    graph.add_conditional_edges("tools", lambda st: END if st.get("plan_end") else "agent",
                                {"agent": "agent", END: END})
    graph.add_edge("force_answer", "agent")
    return graph.compile()
