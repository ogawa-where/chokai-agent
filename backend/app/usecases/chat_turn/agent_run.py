"""LangGraph のエージェントを走らせ、グラフのイベントを SSE（token・tool_start・tool_end・plan）に変える。

`start_agent_run` が言語の指示・今のプランの要約・場所の書かれていない問いの指示を用意して AgentRun
（走らせている間の状態）を作り、`stream_agent_events` が graph.astream_events を読んでイベントを返す。
グラフのイベント1件ごとの処理は `on_*` の関数（イベントのリストを返す）。流し終えたあとの
照合・整形は finalize.py。
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from langchain_core.runnables import RunnableConfig

from app.core.errors import describe_failure
from app.schemas.chat import ErrorEvent, TokenEvent
from app.usecases import plan_edit_tool
from app.usecases.answers.facility_questions import PlacelessHint
from app.usecases.chat_turn import agent_graph, plan_narration, sources
from app.usecases.chat_turn.answer_stream import AnswerStreamer
from app.usecases.chat_turn.context import TurnContext, last_user_text
from app.usecases.chat_turn.graph_state import ToolFailure, initial_state
from app.usecases.chat_turn.prompt_blocks import english_turn_block
from app.usecases.chat_turn.sse_events import (
    ERROR_GENERIC,
    ERROR_UNREACHABLE,
    PLAN_TOOL_NAMES,
    done_event,
    error_code,
    looks_unreachable,
    plan_tool_end,
    sse_event,
    tool_start_event,
)
from app.usecases.chat_turn.tool_trace import ToolTrace, grounding_text, summarize_tool_output, tool_output_text
from app.usecases.dialogue.question_writer import plan_event_data
from app.usecases.lang import EN, answer_language
from app.usecases.planning.read.request_kind import asks_fact_beyond_plan
from app.usecases.planning.run.run_plan_day import current_plan_block
from app.usecases.planning.run.shown_plan_replies import sun_note

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunInputs:
    """`start_agent_run` が走らせる前に用意する、変わらない入力（言語・プランの要約・場所の書かれていない問いの指示）。"""

    graph: Any
    lang: str
    lang_block: str | None
    plan_block: str | None
    sun_text: str | None
    hint: PlacelessHint | None


@dataclass
class PlanHold:
    """plan_day・edit_plan が走ったターンの本文の扱い（照合してから流す）。

    agent_run の `on_*` が書き、finalize の `settle_plan_turn` が読む。
    """

    plan_mode: bool = False
    # plan_day のあとの本文。生成ごとに分けて持ち、ツール呼び出しを含んだ生成の本文（前置き）は捨てて、
    # 最後の生成だけを使う
    held: dict[str, list[str]] = field(default_factory=dict)
    held_order: list[str] = field(default_factory=list)
    # コードが書いたプランの説明文を流したときの payload（同じターンで plan_day が2回走ったら差し替える）
    plan_text_for: Any = None
    plan_text: str = ""
    prepared_plan_text: str = ""
    streamed_runs: set[str] = field(
        default_factory=set
    )  # 本文を流した生成（plan_day を呼んだ生成の前置きが流れたかを見る）
    preamble_leaked: bool = False
    # このターンで最初に plan_day を呼んだ生成の本文（流れた前置き＋猶予窓に残っていた文）
    run_text: dict[str, list[str]] = field(default_factory=dict)
    text_before_plan: str = ""


@dataclass
class FinishNotes:
    """流し終えたあとの整形（finalize）が書き留める、本文以外の結果（done・answer_replace に効く）。"""

    extra_calls: int = 0
    recheck_reasons: list[str] = field(default_factory=list)
    fallback: bool = False
    answer_check_failed: bool | None = None


@dataclass
class AgentRun:
    """エージェントを走らせている間と、そのあとの整形（finalize）が共有する状態。

    変わらない入力は `inputs`、plan_day のあとの本文の扱いは `hold`、整形の結果の記録は `notes`。
    最終本文そのもの（差し替えと強調の除外位置）はここに持たず、finalize の `FinalBody` が段から段へ渡る。
    """

    ctx: TurnContext
    inputs: RunInputs
    streamer: AnswerStreamer
    hold: PlanHold = field(default_factory=PlanHold)
    notes: FinishNotes = field(default_factory=FinishNotes)
    trace: ToolTrace = field(default_factory=ToolTrace)
    started_at: dict[str, float] = field(default_factory=dict)
    answer: list[str] = field(default_factory=list)  # ここまでに流した本文
    tool_texts: list[str] = field(default_factory=list)
    search_outputs: list[str] = field(default_factory=list)  # 検索のメタ情報は事実の照合に入れない
    final_state: dict | None = None
    tool_calls_seen: int = 0
    tools_used: list[str] = field(default_factory=list)  # このターンで走ったツール（安全の注意を足すかの判定）
    finished: bool = False  # ターンをここで終える（エラー・変更なしの返事）。finalize へ進まない

    def emit(self, text: str, run_id: str) -> dict | None:
        """本文の断片を流す。plan_day のあとは流さず held に溜める（照合してから流す）。"""
        self.hold.streamed_runs.add(run_id)
        if self.hold.plan_mode:
            if run_id not in self.hold.held:
                self.hold.held[run_id] = []
                self.hold.held_order.append(run_id)
            self.hold.held[run_id].append(text)
            return None
        self.hold.run_text.setdefault(run_id, []).append(text)
        self.answer.append(text)
        return sse_event("token", TokenEvent(text=text))


async def start_agent_run(ctx: TurnContext) -> AgentRun:
    """グラフを用意し、言語・今のプラン・場所の書かれていない問いの指示を作って AgentRun を返す。"""
    turn, settings, messages = ctx.turn, ctx.settings, ctx.messages
    graph = ctx.graph if ctx.graph is not None else agent_graph.build_graph(ctx.llm, settings=settings, store=ctx.store)
    turn.user_text = turn.user_text or last_user_text(messages)

    # 質問と同じ言語で答える（利用者の決定。lang.py）。日本語でなければ指示を足し、コードの文は英語版
    lang = answer_language(turn.user_text)
    lang_block = None
    if lang == EN:
        try:
            lang_block = english_turn_block(settings)
        except Exception:  # 指示が作れなくても会話は続ける
            logger.exception("言語の指示を作れなかった")
    plan_block = None
    if turn.plan_payload is not None:  # 表示中のプランがあるときだけ（保存済み payload の要約）
        try:
            if turn.plan_payload.status == "ok":
                plan_block = await plan_edit_tool.shown_plan_block(turn, settings)
            else:
                plan_block = await current_plan_block(
                    turn.plan_payload.plan_state,
                    payload=turn.plan_payload,
                    now=turn.now,
                    weather=turn.weather,
                    settings=settings,
                    lang=turn.lang,
                )
        except Exception:  # 要約が作れなくても会話は続ける
            logger.exception("今のプランの要約を作れなかった")
            plan_block = await current_plan_block(
                turn.plan_payload.plan_state,
                payload=turn.plan_payload,
                now=turn.now,
                weather=turn.weather,
                settings=settings,
                lang=turn.lang,
            )
    sun_text = sun_note(turn, turn.lang)
    if sun_text:
        plan_block = (plan_block + "\n\n" if plan_block else "") + sun_text
    hint = await sources.placeless_hint_for_turn(turn, messages, settings)
    if hint is not None:
        logger.info("placeless: topic=%s places=%s from_plan=%s", hint.topic, hint.places, hint.from_plan)
    inputs = RunInputs(
        graph=graph, lang=lang, lang_block=lang_block, plan_block=plan_block, sun_text=sun_text, hint=hint
    )
    return AgentRun(ctx=ctx, inputs=inputs, streamer=AnswerStreamer(settings.stream_token_grace_chars))


def on_model_stream(run: AgentRun, run_id: str, event: dict) -> list[dict]:
    """モデルの出力の断片から、最終応答の本文だけを取り出して流す。"""
    out = []
    for text in run.streamer.feed(run_id, event["data"]["chunk"]):
        if (ev := run.emit(text, run_id)) is not None:
            out.append(ev)
    return out


def on_model_end(run: AgentRun, run_id: str, event: dict) -> list[dict]:
    """1回の生成が終わった。猶予窓の残りを流し、plan_day を呼んだ生成の前置きの扱いを決める。"""
    out = []
    for text in run.streamer.close(run_id):
        if (ev := run.emit(text, run_id)) is not None:
            out.append(ev)
    out_msg = (event.get("data") or {}).get("output")
    withheld = run.streamer.withheld(run_id)
    streamed_text = "".join(run.hold.run_text.pop(run_id, []))
    if not run.hold.plan_mode and any(
        c.get("name") in PLAN_TOOL_NAMES for c in getattr(out_msg, "tool_calls", None) or []
    ):
        # plan_day を呼んだ生成が書いた本文（この直後の on_tool_start で plan_mode になる）
        run.hold.text_before_plan = streamed_text + withheld
    if run.hold.plan_mode and run_id in run.hold.held and getattr(out_msg, "tool_calls", None):
        run.hold.held.pop(run_id)  # ツールを呼んだ生成の前置き（最終応答ではない）
    if (
        not run.hold.plan_mode
        and run_id in run.hold.streamed_runs
        and any(c.get("name") in PLAN_TOOL_NAMES for c in getattr(out_msg, "tool_calls", None) or [])
    ):
        run.hold.preamble_leaked = True  # 猶予窓より長い前置きを流してから plan_day を呼んだ
    return out


def on_tool_start(run: AgentRun, run_id: str, event: dict) -> dict:
    """ツールが始まった。plan_day・edit_plan が走るなら以後の本文は照合のため溜める。"""
    run.started_at[run_id] = time.monotonic()
    run.tool_calls_seen += 1
    run.tools_used.append(event["name"])
    if event["name"] in PLAN_TOOL_NAMES:
        run.hold.plan_mode = True
    return sse_event(
        "tool_start",
        tool_start_event(
            run_id,
            event["name"],
            event["data"].get("input"),
            presearch=(event.get("metadata") or {}).get("langgraph_node") == "presearch",
        ),
    )


def on_tool_end(run: AgentRun, run_id: str, event: dict) -> list[dict]:
    """ツールが終わった。plan_day・edit_plan は plan カード・説明文を先に流し、他は tool_end に要約する。"""
    elapsed = int((time.monotonic() - run.started_at.pop(run_id, time.monotonic())) * 1000)
    output = event["data"].get("output")
    run.tool_texts.append(grounding_text(tool_output_text(output)))
    if event["name"] == "search_knowledge":
        run.search_outputs.append(tool_output_text(output))
    if event["name"] in PLAN_TOOL_NAMES:
        return _on_plan_tool_end(run, run_id, event, elapsed)
    return [
        sse_event(
            "tool_end",
            summarize_tool_output(event["name"], run_id, output, elapsed, run.trace),
        )
    ]


def _edit_log_events(payload: Any) -> list[dict]:
    """edit_plan の記録（要求と結果）があれば、そのイベント2件。"""
    edit_log = (payload.__pydantic_private__ or {}).get("_edit_tool_log")
    if edit_log:
        return [
            {"event": "edit_requested", "data": edit_log["request"]},
            {"event": "edit_result", "data": edit_log["result"]},
        ]
    return []


def _on_plan_tool_end(run: AgentRun, run_id: str, event: dict, elapsed: int) -> list[dict]:
    ctx = run.ctx
    turn, settings = ctx.turn, ctx.settings
    out: list[dict] = []
    payload = turn.latest
    if payload is None and turn.question:
        # 表示中のプランへの質問（組み直していない）：plan イベントを出さず（保存もされない）、
        # 以後は普通の検索のターンとして本文を流す（照合・裏取りも普段どおり）
        out.extend(_edit_log_events(turn.plan_payload))
        if (
            event["name"] == "edit_plan"
            and not asks_fact_beyond_plan(turn.user_text)
            and turn.plan_payload is not None
            and turn.plan_payload.status == "ok"
        ):
            # 委任が、編集の payload なしで表示中のプランを問いとして返した。
            # モデルに書かせる編集の説明は無い：履歴を真似させない
            text = "The plan remains unchanged." if run.inputs.lang == EN else "プランは変えていません。"
            out.append(
                sse_event(
                    "tool_end",
                    plan_tool_end(run_id, turn.plan_payload, elapsed).model_copy(update={"tool": event["name"]}),
                )
            )
            out.append(sse_event("token", TokenEvent(text=text)))
            out.append(done_event(tool_calls=run.tool_calls_seen))
            run.finished = True
            return out
        run.hold.plan_mode = False
        run.hold.held.clear()
        run.hold.held_order.clear()
        out.append(
            sse_event(
                "tool_end", plan_tool_end(run_id, turn.plan_payload, elapsed).model_copy(update={"tool": event["name"]})
            )
        )
        return out
    if payload is not None:
        # 永続化の前に組み立て、premise_shown を plan イベントに入れる
        run.hold.prepared_plan_text = plan_narration.chat_plan_text(payload, turn, settings)
        # カードは本文より先に
        out.extend(_edit_log_events(payload))
        out.append({"event": "plan", "data": plan_event_data(payload)})
    out.append(
        sse_event("tool_end", plan_tool_end(run_id, payload, elapsed).model_copy(update={"tool": event["name"]}))
    )
    if payload is not None and run.hold.plan_text_for is None:
        # 説明文はコードが payload から組む（LLM を待たない）
        run.hold.plan_text = run.hold.prepared_plan_text
        run.hold.plan_text_for = payload
        run.answer.append(run.hold.plan_text)
        out.append(sse_event("token", TokenEvent(text=run.hold.plan_text)))
    return out


async def stream_agent_events(run: AgentRun) -> AsyncIterator[dict]:
    """graph.astream_events を読み、イベントを順に返す。エラーは error イベントにして run.finished を立てる。"""
    ctx = run.ctx
    settings, turn = ctx.settings, ctx.turn
    try:
        # 予算6回ぶんのノード遷移（agent→budget_check→tools）＋強制回答が収まる上限
        config: RunnableConfig = {
            "recursion_limit": 4 * settings.loop_max_tool_calls + 10,
            "configurable": {
                "plan_turn": turn,
                "plan_block": run.inputs.plan_block,
                "placeless": run.inputs.hint,
                "lang": run.inputs.lang,
                "lang_block": run.inputs.lang_block,
            },
        }
        start = initial_state(ctx.messages, run.inputs.hint.queries() if run.inputs.hint is not None else ())
        async for event in run.inputs.graph.astream_events(start, config, version="v2"):
            kind = event["event"]
            run_id = str(event.get("run_id", ""))

            if kind == "on_chat_model_stream":
                for ev in on_model_stream(run, run_id, event):
                    yield ev
            elif kind == "on_chat_model_end":
                for ev in on_model_end(run, run_id, event):
                    yield ev
            elif kind == "on_tool_start":
                yield on_tool_start(run, run_id, event)
            elif kind == "on_tool_end":
                for ev in on_tool_end(run, run_id, event):
                    yield ev
                if run.finished:
                    return
            elif kind == "on_chain_end" and not event.get("parent_ids"):
                output = event["data"].get("output")
                if isinstance(output, dict) and "messages" in output:
                    run.final_state = output

    except asyncio.CancelledError:
        raise
    except ToolFailure:
        logger.warning("同一ツールが連続で失敗したためターンを打ち切った")
        run.finished = True
        yield sse_event("error", ErrorEvent(message=ERROR_GENERIC, recoverable=True, code="generic"))
    except Exception as exc:  # 内部例外文字列は流さない
        unreachable = looks_unreachable(exc)
        if unreachable:  # 想定内（vLLM に届かない）：1 行だけ。スタックトレースは想定外のときだけ
            logger.warning("チャットターンが失敗した（LLM に届かない）: %s", describe_failure(exc))
        else:
            logger.exception("チャットターンが失敗した")
        run.finished = True
        yield sse_event(
            "error",
            ErrorEvent(
                message=ERROR_UNREACHABLE if unreachable else ERROR_GENERIC,
                recoverable=not unreachable,
                # 画面は code で利用者の言語の文を選ぶ（message は日本語のまま）
                code=error_code(exc) if unreachable else "generic",
            ),
        )
