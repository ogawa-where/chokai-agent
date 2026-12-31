"""表示中のプランの操作を計画エンジンへ渡す。

ターン状態の部品は tools.py のものを使うため、互いに関数の中で import する（tools.py の plan_day もここの `engine`・`record_edit` を使う）。
`engine` はテストが偽のエンジンへ差し替える口。
"""

from __future__ import annotations

import importlib
import inspect
import json
import logging
import time

from langchain_core.tools import StructuredTool, tool
from pydantic import BaseModel, Field, ValidationError

from app.clients.jma_client import fetch_weather_context
from app.usecases.planning.core.dates import JST
from app.usecases.planning.read.edit_request import PlanEditOp

logger = logging.getLogger(__name__)


class EditPlanArgs(BaseModel):
    ops: list[PlanEditOp] = Field(min_length=1, max_length=4)


def engine():
    """計画エンジンの plan_edit モジュールを、使うときに取る。段を多数 import する重いモジュールなので読み込みを遅らせ、
    テストはこの関数を差し替えて偽のエンジンを渡す。"""
    return importlib.import_module("app.usecases.planning.run.plan_edit")


async def shown_plan_block(turn, settings):
    """表示済み payload を渡し、再計画せずに構造化する。"""
    from datetime import datetime

    from app.catalog.activity_store import get_planning_data

    now = (turn.now or datetime.now(JST)).astimezone(JST)
    if turn.weather is None:
        turn.weather = await fetch_weather_context(settings=settings)
    value = engine().plan_context_block(
        turn.plan_payload,
        turn.plan_payload.plan_state,
        get_planning_data(settings),
        now=now,
        weather=turn.weather,
        lang=turn.lang,
    )
    return await value if inspect.isawaitable(value) else value


def answered_candidate_ops(turn):
    """聞き返し（key=wish）の候補名だけを答えた発話は、その候補を入れる操作にする（LLM が別の操作を書いても、それを使わない）。"""
    from app.usecases.planning.read.edit_parse import edit_answer

    shown = turn.latest or turn.plan_payload
    q = shown.question if shown else None
    spec = edit_answer(shown, turn.user_text) if q and q.key == "wish" else None
    from app.usecases.planning.read.edit_request import from_spec

    return [from_spec(spec)] if spec else []


def supported_ops(parsed, read_ops, turn):
    """LLM が選んだ操作のうち、利用者の文に根拠があるもの。文から読めた操作が無く、直しの依頼とも読めない発話
    （「I don't need a guide」）で、LLM が外す・入れ替える・絞る操作を作っても実行しない（関係ない体験を外さない）。"""
    if read_ops:
        return parsed
    from app.usecases.dialogue.edit_requested import edit_requested

    if edit_requested(turn):
        return parsed
    return [op for op in parsed if op.op not in ("remove", "replace", "keep_only")]


async def execute_edit(ops):
    from app.usecases.prompts.plan import INSTRUCTION_OK
    from app.usecases.tools import current_context, ensure_plan_turn, to_plain_data

    ctx = current_context()
    turn = ensure_plan_turn(ctx)
    started = time.monotonic()
    edit_ops = engine()
    try:
        parsed = EditPlanArgs.model_validate({"ops": to_plain_data(ops)}).ops
        parsed = [edit_ops.PlanEditOp.model_validate(to_plain_data(op)) for op in parsed]
    except (ValidationError, TypeError, ValueError):
        parsed = []
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.plan_readers import normal_plan_readers
    from app.usecases.planning.run.run_plan_day import run_plan_day

    if normal_plan_readers(turn):
        payload = await run_plan_day(PlanDayArgs(), turn, ctx.settings)
        request = {
            "source": "llm",
            "ops": [op.model_dump(mode="json", by_alias=True, exclude_none=True) for op in parsed],
            "delegated": "plan_day",
        }
        summary = {"status": payload.status, "applied": [], "not_applied": []}
        payload.__pydantic_private__ = dict(
            payload.__pydantic_private__ or {}, _edit_tool_log={"request": request, "result": summary}
        )
        logger.info(
            "edit_plan delegated=plan_day ops=%s status=%s", json.dumps(request, ensure_ascii=False), payload.status
        )
        from app.usecases.planning.write.plan_summary import question_summary, summarize_payload

        if turn.plan_payload:
            payload.other_proposals = turn.plan_payload.other_proposals
        text = (
            question_summary(turn.plan_payload or payload, lang=turn.lang, user_text=turn.user_text)
            if turn.question
            else summarize_payload(
                payload,
                lang=turn.lang,
                previous=next((p for p in reversed(turn.payloads) if p is not payload), turn.plan_payload),
            )
        )
        turn.summaries.append(text)
        return text
    answered = answered_candidate_ops(turn)
    read_ops = answered or edit_ops.ops_from_text(turn.user_text, turn)
    parsed = answered or supported_ops(parsed, read_ops, turn)
    effective_ops = read_ops or parsed
    value = edit_ops.run_plan_edit(parsed, turn, ctx.settings, user_text=turn.user_text)
    payload = await value if inspect.isawaitable(value) else value
    # 結果の表示も SSE・snapshot も plan_day と同じ PlanTurn を使う。
    if turn.latest is not payload:
        turn.payloads.append(payload)
    summary = record_edit(payload, effective_ops, source="text" if read_ops or not parsed else "llm", started=started)
    payload.__pydantic_private__["_edit_tool_log"]["request"]["llm_ops"] = [
        op.model_dump(mode="json", by_alias=True, exclude_none=True) for op in parsed
    ]
    text = json.dumps({**summary, "instruction": INSTRUCTION_OK}, ensure_ascii=False)
    turn.summaries.append(text)
    return text


def record_edit(payload, ops, *, source, started):
    from app.usecases.tools import to_plain_data

    summary = {k: to_plain_data(payload.edit_result[k]) for k in ("status", "applied", "not_applied")}
    request = {
        "source": source,
        "ops": [
            op.model_dump(mode="json", by_alias=True, exclude_none=True)
            if isinstance(op, BaseModel)
            else to_plain_data(op)
            for op in ops
        ],
    }
    payload.__pydantic_private__ = dict(
        payload.__pydantic_private__ or {}, _edit_tool_log={"request": request, "result": summary}
    )
    logger.info(
        "edit_plan ops=%s status=%s ms=%d",
        json.dumps(request, ensure_ascii=False),
        summary["status"],
        int((time.monotonic() - started) * 1000),
    )
    return summary


@tool("edit_plan", args_schema=EditPlanArgs)
async def edit_plan(ops: list[PlanEditOp]) -> str:
    """1依頼1操作。対象は表示番号。
    減らして→fewer; Remove spa→remove(target="3");
    遅くなってもいい、いっぱい→extend_evening + more(count=2);
    11時とか／やっぱり10時から→set_start(time="11時"／"10時"); Back by 17:00→set_end(time="17:00");
    昼食も考えて→set_lunch; Swap 2 for sea→replace(target="2",kind="sea");
    丸池様も→add(target="丸池様"); 乗馬を午後に→move(target="2",when="afternoon"); Only 1→keep_only(target="1").
    時刻→time逐語・計算禁止。
    Time phrases → time verbatim; never calculate. Place questions use search.
    """
    return await execute_edit(ops)


class _ValidatedEditTool(StructuredTool):
    def _parse_input(self, tool_input, tool_call_id):
        # 検証失敗もツールの正常な開始・終了イベント内で扱う。
        try:
            return super()._parse_input(tool_input, tool_call_id)
        except (ValidationError, TypeError, ValueError):
            return {"ops": []}


edit_plan = _ValidatedEditTool.from_function(
    coroutine=edit_plan.coroutine,
    name=edit_plan.name,
    description=edit_plan.description,
    args_schema=EditPlanArgs,
)
