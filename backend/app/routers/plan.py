"""POST /plan — チップ・外す・固定・元に戻す（routers層。docs/21 §7.2、設計書 2026-10-17 §4.3）。LLM を使わない。

ログイン必須。{conversation_id, action} を受け、サーバが合成した最新状態（会話の最新 snapshot＋嗜好）に
操作を適用して組み直し、新しい snapshot（trigger="plan"）と「（プランを更新しました：…）」の1行を保存する。
応答は JSON（SSE ではない）。目標は1秒以内（気象庁はキャッシュ）。
プラン・変化の1行・会話に残す1行は利用者の言語（users.lang。設計書 2026-10-17 §7）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import current_user, utcnow
from app.schemas.plan import PlanRequest, PlanResponse
from app.usecases import accounts, conversations, llm_profile
from app.usecases.i18n import t
from app.usecases.planning.preferences import ActionError

router = APIRouter(tags=["plan"])


@router.post("/plan", response_model=PlanResponse)
async def post_plan(payload: PlanRequest, background_tasks: BackgroundTasks, user: accounts.UserRow = Depends(current_user)) -> PlanResponse:
    if get_settings().question_writer and llm_profile.state.switching:
        raise HTTPException(status_code=503, detail=t("model.switching", user.lang))
    from app.usecases.llm_pool import pick_llm_endpoint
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
    plan, snap = result
    from app.usecases.conversation_titles import retitle
    background_tasks.add_task(retitle, get_repos(), user, snap.conversation_id, get_settings())
    return PlanResponse(plan=plan, snapshot_id=snap.id, conversation_id=snap.conversation_id,
                        request_message=result.request_message, question_message=result.question_message, reply_message=result.reply_message, reply_highlights=result.reply_highlights, trace=result.trace,
                        thought=result.thought, elapsed_ms=result.elapsed_ms)
