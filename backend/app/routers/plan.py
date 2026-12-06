"""POST /plan — チップ・外す・固定・元に戻す（routers層。docs/21 §7.2、§21.64）。質問文生成時だけ LLM の枠を取る。

ログイン必須。{conversation_id, action} を受け、サーバが合成した最新状態（会話の最新 snapshot＋嗜好）に
操作を適用して組み直し、新しい snapshot（trigger="plan"）と「（プランを更新しました：…）」の1行を保存する。
応答は JSON、Accept: text/event-stream なら待機通知と結果を SSE で返す。
プラン・変化の1行・会話に残す1行は利用者の言語（users.lang。設計書 2026-10-17 §7）。
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from time import monotonic

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import CurrentUser, utcnow
from app.routers._sse import SSE_HEADERS, admission_error, format_sse
from app.schemas.plan import PlanRequest, PlanResponse
from app.usecases import accounts, conversation_titles, conversations, llm_profile
from app.usecases.chat_limit import ChatBusy, ChatCapacity, configured_limiter, plan_admission
from app.usecases.i18n import t
from app.usecases.llm_pool import pick_llm_endpoint
from app.usecases.planning.preferences import ActionError

logger = logging.getLogger(__name__)
router = APIRouter(tags=["plan"])


@router.post("/plan", response_model=PlanResponse)
async def post_plan(payload: PlanRequest, background_tasks: BackgroundTasks, user: CurrentUser, request: Request = None):
    if request is not None and "text/event-stream" in request.headers.get("accept", ""):
        return StreamingResponse(_plan_stream(payload, background_tasks, user), media_type="text/event-stream", headers=SSE_HEADERS)
    lease = None
    async def admit() -> None:
        nonlocal lease
        if lease is None:
            lease = await configured_limiter(get_settings()).acquire(user.id)
    token = plan_admission.set(admit)
    try:
        return await _post_plan(payload, background_tasks, user)
    except (ChatBusy, ChatCapacity) as exc:
        raise admission_error(exc) from exc
    finally:
        plan_admission.reset(token)
        if lease is not None:
            lease.release()


async def _plan_stream(payload: PlanRequest, background_tasks: BackgroundTasks, user: accounts.UserRow) -> AsyncIterator[str]:
    events = asyncio.Queue()
    lease = None
    async def admit() -> None:
        nonlocal lease
        if lease is not None:
            return
        lease = configured_limiter(get_settings()).reserve(user.id)
        while not lease.active:
            events.put_nowait({"event": "queue", "data": {"position": lease.position}})
            lease.changed.clear()
            try:
                await asyncio.wait_for(lease.changed.wait(), max(0, lease.deadline - monotonic()))
            except TimeoutError:
                raise ChatCapacity() from None
        events.put_nowait({"event": "queue", "data": {"position": None}})
    async def run() -> None:
        token = plan_admission.set(admit)
        try:
            result = await _post_plan(payload, background_tasks, user)
            events.put_nowait({"event": "result", "data": result.model_dump(mode="json")})
        except (ChatBusy, ChatCapacity) as exc:
            code = "chat_busy" if isinstance(exc, ChatBusy) else "chat_capacity"
            events.put_nowait({"event": "error", "data": {"code": code, "message": code}})
        except HTTPException as exc:
            events.put_nowait({"event": "error", "data": {"message": str(exc.detail)}})
        except Exception:
            logger.exception("プランのストリーム処理に失敗した")
            events.put_nowait({"event": "error", "data": {"code": "generic", "message": "プランを更新できませんでした"}})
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
        raise HTTPException(status_code=503, detail=t("model.switching", user.lang))
    try:
        with pick_llm_endpoint(get_settings(), payload.conversation_id):
            result = await conversations.apply_plan_action(
                get_repos(), user, payload.conversation_id, payload.action, utcnow(), get_settings(),
                lang=user.lang, answer=payload.answer, here=payload.here)
    except conversations.ConversationNotFound as e:
        raise HTTPException(status_code=404, detail="会話が見つかりません") from e
    except ActionError as e:
        # 設計書 2026-10-20 計画11：複数条件の意味的な不正は400。既存操作の422は維持。
        status = 400 if payload.action is not None and payload.action.kind == "set_conditions" else 422
        raise HTTPException(status_code=status, detail=str(e)) from e
    plan, snap = result.payload, result.snapshot  # PlanActionResult の __iter__ は型が付かないので、項目で受ける
    conversation_id = snap.conversation_id
    background_tasks.add_task(conversation_titles.retitle, get_repos(), user, conversation_id, get_settings())
    return PlanResponse(plan=plan, snapshot_id=snap.id, conversation_id=conversation_id,
                        request_message=result.request_message, question_message=result.question_message, reply_message=result.reply_message, reply_highlights=result.reply_highlights, trace=result.trace,
                        thought=result.thought, elapsed_ms=result.elapsed_ms)
