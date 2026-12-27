"""グラフの tools ノード（run_tools）：1回の生成が呼んだツールを実行し、予算・失敗・プラン後の検索を数える。

`run_tools` が段を順に呼ぶ: 重複の省略（dedupe_calls）→ ツールの実行（execute_calls）→ 状態の更新。
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig

from app.usecases.chat_turn.events import PLAN_TOOL_NAMES, POST_PLAN_SEARCH_MAX
from app.usecases.chat_turn.graph_state import GraphDeps, ToolFailure, TurnState
from app.usecases.chat_turn.prompt_blocks import tool_combo_hint
from app.usecases.lang import answer_language
from app.usecases.planning.read.request_kind import asks_fact_beyond_plan, has_question_clause_after_request
from app.usecases.prompts.answer import POST_PLAN_INSTRUCTION
from app.usecases.tools import SEARCH_TOOL_NAMES, TOOL_ERROR_MESSAGE, ToolContext, use_tool_context

logger = logging.getLogger(__name__)


def filter_tool_args(tool, call):
    """定義が分かるツールだけ、LLM が足した未知の引数を除く。"""
    schema = getattr(tool, "args_schema", None)
    fields = schema.get("properties") if isinstance(schema, dict) else getattr(schema, "model_fields", None)
    if not isinstance(fields, Mapping) or not isinstance(call.get("args"), dict):
        return call
    dropped = call["args"].keys() - fields.keys()
    if dropped:
        logger.info("ツール %s の未知の引数を除去: %s", call.get("name"), sorted(dropped))
        return {**call, "args": {k: v for k, v in call["args"].items() if k in fields}}
    return call


@dataclass
class ToolBatch:
    """1回の tools ノードで集める結果と、連続失敗・プラン後の検索回数の途中経過。"""

    out_by_id: dict[int, BaseMessage] = field(default_factory=dict)
    calls: list[tuple[int, dict]] = field(default_factory=list)  # 実行する呼び出し（plan_day を先に）
    plan_seen: bool = False
    error_tool: str | None = None
    error_streak: int = 0
    post_plan_searches: int = 0


def dedupe_calls(tool_calls: list[dict], batch: ToolBatch) -> None:
    """同じバッチの重複と plan_day の多重実行を省き、実行する呼び出しを batch.calls に置く（plan_day が先）。"""
    seen_calls: set[tuple[str, str]] = set()
    calls = []
    for idx, call in enumerate(tool_calls):
        key = (call["name"], json.dumps(call["args"], sort_keys=True,
                                        ensure_ascii=False, separators=(",", ":")))
        reason = None
        if call["name"] in PLAN_TOOL_NAMES and batch.plan_seen:
            reason = "同じターンで plan_day は1回だけ"
        elif key in seen_calls:
            reason = "同じバッチの重複呼び出しは省略しました"
        if reason is not None:
            batch.out_by_id[idx] = ToolMessage(
                content=reason, tool_call_id=call["id"], name=call["name"])
            continue
        seen_calls.add(key)
        batch.plan_seen = batch.plan_seen or call["name"] in PLAN_TOOL_NAMES
        calls.append((idx, call))
    if batch.out_by_id:
        logger.debug("同じバッチのツール呼び出しを %d 件省略", len(batch.out_by_id))
    # plan_day を同じ生成の検索より先に実行する（plan イベントを先に出す。21編 §7.1）
    calls.sort(key=lambda ic: ic[1]["name"] not in PLAN_TOOL_NAMES)
    batch.calls = calls


async def execute_calls(deps: GraphDeps, state: TurnState, config: RunnableConfig, ctx: ToolContext,
                        last: Any, batch: ToolBatch, *, planning: bool, fact: bool, combo_hint: str | None) -> None:
    """batch.calls を順に実行し、結果を batch.out_by_id に入れる。同一ツールが2連続で失敗したら ToolFailure。"""
    settings, tools_by_name = deps.settings, deps.tools_by_name
    with use_tool_context(ctx):
        for idx, call in batch.calls:
            if planning and call["name"] in SEARCH_TOOL_NAMES:
                # plan_day と同時・以後の検索は、事実を聞かれたときの search・grep を
                # POST_PLAN_SEARCH_MAX 回まで（21編 §17・設計書 field-experiment-design §5.3）。超えた分は実行せず
                # POST_PLAN_INSTRUCTION を返す（書くことを明示する）
                # 質問のターン（plan_day が turn.question を立てた）も事実の問いとして検索を許す
                if not (settings.allow_search_after_plan and (fact or getattr(ctx.plan_turn, "question", False))):
                    batch.out_by_id[idx] = ToolMessage(
                        content='{"skipped": true}', tool_call_id=call["id"], name=call["name"])
                    continue
                if batch.post_plan_searches >= POST_PLAN_SEARCH_MAX:
                    batch.out_by_id[idx] = ToolMessage(
                        content=json.dumps({"skipped": True, "instruction": POST_PLAN_INSTRUCTION},
                                           ensure_ascii=False),
                        tool_call_id=call["id"], name=call["name"])
                    continue
                batch.post_plan_searches += 1
            tool = tools_by_name.get(call["name"])
            if tool is None:
                batch.out_by_id[idx] = ToolMessage(
                    content=f"未知のツールです: {call['name']}",
                    tool_call_id=call["id"],
                    name=call["name"],
                    status="error",
                )
                continue
            if call["name"] == "scope_note" and (
                    state.get("planned") or any(c["name"] in PLAN_TOOL_NAMES for c in last.tool_calls)):
                # plan_day のあと（同時も含む）の scope_note は意味が無い。定義から外しても
                # モデルが名前を出すことがあった（D3 の実測）ので、実行せず閉じる
                batch.out_by_id[idx] = ToolMessage(content='{"skipped": true}', tool_call_id=call["id"],
                                                    name=call["name"])
                continue
            ctx.tool_call_count += 1  # 実行分だけ数える。2回目以降は top_k を縮小（03編 §3）
            failures = len(ctx.errors)
            try:
                message = await tool.ainvoke(filter_tool_args(tool, call), config)
            except asyncio.CancelledError:
                raise
            except Exception:  # ツール側で拾えなかった異常（04編 §5）
                logger.exception("ツール実行に失敗: %s", call["name"])
                ctx.errors.append(call["name"])
                message = ToolMessage(
                    content=TOOL_ERROR_MESSAGE,
                    tool_call_id=call["id"],
                    name=call["name"],
                    status="error",
                )
            if idx == 0 and combo_hint and len(ctx.errors) == failures:
                message = message.model_copy(update={"content": str(message.content) + "\n" + combo_hint})
            ctx.context_chars_used += len(str(message.content))
            batch.out_by_id[idx] = message
            if len(ctx.errors) > failures:
                # 同一ツールが2連続で失敗したらターンを打ち切る（04編 §5）
                batch.error_streak = batch.error_streak + 1 if batch.error_tool == call["name"] else 1
                batch.error_tool = call["name"]
                if batch.error_streak >= 2:
                    raise ToolFailure(call["name"])
            else:
                batch.error_tool, batch.error_streak = None, 0


async def run_tools(deps: GraphDeps, state: TurnState, config: RunnableConfig) -> dict:
    """対話試験 2026-10-19（L2-JA-PREF-002）：同じバッチの重複と plan_day の多重実行を防ぐ。"""
    last: Any = state["messages"][-1]
    ctx = ToolContext(
        settings=deps.settings,
        store=deps.store,
        seen_chunk_ids=set(state.get("seen_chunk_ids") or []),
        tool_call_count=state.get("tool_call_count", 0),
        context_chars_used=state.get("context_chars_used", 0),
        plan_turn=(config.get("configurable") or {}).get("plan_turn") if config else None,
    )
    batch = ToolBatch(error_tool=state.get("error_tool"), error_streak=state.get("error_streak", 0),
                      post_plan_searches=state.get("post_plan_searches", 0))
    planning = state.get("planned", False) or any(c["name"] in PLAN_TOOL_NAMES for c in last.tool_calls)
    text = getattr(ctx.plan_turn, "user_text", "") or ""
    conf = (config.get("configurable") or {}) if config else {}
    # 同じ生成で併用済み・プランありの場合も案内は不要。履歴の過去ターンは数えない。
    batch_names = {c["name"] for c in last.tool_calls}
    combo_hint = None
    if not planning and not ctx.tool_call_count and not batch_names >= SEARCH_TOOL_NAMES:
        combo_hint = tool_combo_hint(
            text, [last.tool_calls[0]["name"]], conf.get("lang", answer_language(text)))
    fact = asks_fact_beyond_plan(text) or has_question_clause_after_request(text)
    dedupe_calls(last.tool_calls, batch)
    await execute_calls(deps, state, config, ctx, last, batch, planning=planning, fact=fact, combo_hint=combo_hint)
    out = [batch.out_by_id[i] for i in range(len(last.tool_calls)) if i in batch.out_by_id]
    # プランだけのターンは LLM を呼ばずに終える（説明文はコードが書く）。事実も聞かれたターンは
    # 検索1回とその答えの段落のために LLM へ戻す。plan_day が失敗した（プランが無い）ときも戻す
    plan_end = bool(batch.plan_seen and ctx.plan_turn is not None and ctx.plan_turn.latest is not None
                    and not getattr(ctx.plan_turn, "question", False)
                    and not fact)
    if (planning and batch.post_plan_searches > state.get("post_plan_searches", 0)
            and batch.post_plan_searches >= POST_PLAN_SEARCH_MAX):
        # 検索はこれで最後。ツールの無い生成でツールを呼ぼうとして本文が空になった（実測）ので、
        # 書くことを明示する（force_answer と同じ形）
        out.append(HumanMessage(content=POST_PLAN_INSTRUCTION))
    return {
        "messages": out,
        "tool_call_count": ctx.tool_call_count,
        "context_chars_used": ctx.context_chars_used,
        "seen_chunk_ids": sorted(ctx.seen_chunk_ids),
        "error_tool": batch.error_tool,
        "error_streak": batch.error_streak,
        "planned": planning,
        "post_plan_searches": batch.post_plan_searches,
        "plan_end": plan_end,
    }
