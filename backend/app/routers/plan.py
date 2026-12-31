"""POST /plan — チップ・外す・固定・元に戻す（routers層）。質問文生成時だけ LLM の枠を取る。

ログイン必須。{conversation_id, action} を受け、サーバが合成した最新状態（会話の最新 snapshot＋嗜好）に
操作を適用して組み直し、新しい snapshot（trigger="plan"）と「（プランを更新しました：…）」の1行を保存する。
応答は JSON、Accept: text/event-stream なら待機通知と結果を SSE で返す。
プラン・変化の1行・会話に残す1行は利用者の言語（users.lang）。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import StreamingResponse

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import CurrentUser, utcnow
from app.routers._errors import ApiError, errors
from app.routers._sse import SSE_HEADERS, format_sse, sse_error, sse_error_for
from app.schemas.plan import PlanRequest, PlanResponse
from app.usecases.accounts import accounts
from app.usecases.backends import llm_profile
from app.usecases.backends.chat_limit import configured_limiter, plan_admission
from app.usecases.backends.llm_pool import pick_llm_endpoint
from app.usecases.i18n import t
from app.usecases.planning.apply.preferences import ActionError
from app.usecases.records import conversation_titles, plan_action

logger = logging.getLogger(__name__)
router = APIRouter(tags=["plan"], responses=errors(401, 503))


@router.post(
    "/plan",
    response_model=PlanResponse,
    responses=errors(400, 404, 409, 422, plain_422=True),
    operation_id="update_plan",
    summary="プランを組み直す（Accept が text/event-stream なら SSE）",
)
async def post_plan(
    payload: PlanRequest, background_tasks: BackgroundTasks, user: CurrentUser, request: Request
) -> PlanResponse | StreamingResponse:
    if "text/event-stream" in request.headers.get("accept", ""):
        return StreamingResponse(
            _plan_stream(payload, background_tasks, user), media_type="text/event-stream", headers=SSE_HEADERS
        )
    lease = None

    async def admit() -> None:
        nonlocal lease
        if lease is None:
            lease = await configured_limiter(get_settings()).acquire(user.id)

    token = plan_admission.set(admit)
    try:
        return await _post_plan(
            payload, background_tasks, user
        )  # 生成枠に入れなければ ChatBusy・ChatCapacity（routers/_errors.py が 409・503 にする）
    finally:
        plan_admission.reset(token)
        if lease is not None:
            lease.release()


async def _plan_stream(
    payload: PlanRequest, background_tasks: BackgroundTasks, user: accounts.UserRow
) -> AsyncIterator[str]:
    events = asyncio.Queue()
    lease = None

    async def admit() -> None:
        nonlocal lease
        if lease is not None:
            return
        lease = configured_limiter(get_settings()).reserve(user.id)
        async with aclosing(lease.queue_positions()) as positions:
            async for position in positions:
                events.put_nowait({"event": "queue", "data": {"position": position}})
        # /chat は待たされたときだけ「待ち終わり」を流すが、/plan は待たずに入れたときも 1 件流す（SSE の外から見える挙動を変えない）
        events.put_nowait({"event": "queue", "data": {"position": None}})

    async def run() -> None:
        token = plan_admission.set(admit)
        try:
            result = await _post_plan(payload, background_tasks, user)
            events.put_nowait({"event": "result", "data": result.model_dump(mode="json")})
        except Exception as exc:
            # 対応表（routers/_errors.py）にある例外は HTTP と同じ code・文面、無ければ generic
            event = sse_error_for(exc)
            if event is None:
                logger.exception("プランのストリーム処理に失敗した")
                event = sse_error("generic", "プランを更新できませんでした")
            events.put_nowait(event)
        finally:
            plan_admission.reset(token)
            if lease is not None:
                lease.release()
            events.put_nowait(None)

    task = asyncio.create_task(run())
    try:
        while (event := await events.get()) is not None:
            yield format_sse(event)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _post_plan(payload: PlanRequest, background_tasks: BackgroundTasks, user: accounts.UserRow) -> PlanResponse:
    if get_settings().question_writer and llm_profile.state.switching:
        raise ApiError(503, t("model.switching", user.lang), "model_switching")
    try:
        with pick_llm_endpoint(get_settings(), payload.conversation_id):
            result = await plan_action.apply_plan_action(
                get_repos(),
                user,
                payload.conversation_id,
                payload.action,
                utcnow(),
                get_settings(),
                lang=user.lang,
                answer=payload.answer,
                here=payload.here,
            )
    except ActionError as e:
        # 複数条件の意味的な不正は400。既存操作の422は維持。
        status = 400 if payload.action is not None and payload.action.kind == "set_conditions" else 422
        raise ApiError(status, str(e), "invalid_action") from e
    plan, snap = result.payload, result.snapshot  # PlanActionResult の __iter__ は型が付かないので、項目で受ける
    conversation_id = snap.conversation_id
    background_tasks.add_task(conversation_titles.retitle, get_repos(), user, conversation_id, get_settings())
    return PlanResponse(
        plan=plan,
        snapshot_id=snap.id,
        conversation_id=conversation_id,
        request_message=result.request_message,
        question_message=result.question_message,
        reply_message=result.reply_message,
        reply_highlights=result.reply_highlights,
        trace=result.trace,
        thought=result.thought,
        elapsed_ms=result.elapsed_ms,
    )
