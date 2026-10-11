"""POST /plan — チップ・外す・固定・元に戻す（routers層。docs/21 §7.2）。LLM を使わない。

応答は JSON（SSE ではない）。目標は1秒以内（気象庁はキャッシュ）。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.schemas.plan import PlanRequest, PlanResponse
from app.usecases.planning.engine import build_plan
from app.usecases.planning.preferences import ActionError

router = APIRouter(tags=["plan"])


@router.post("/plan", response_model=PlanResponse)
async def post_plan(payload: PlanRequest) -> PlanResponse:
    try:
        plan = await build_plan(payload.plan_state, payload.action)
    except ActionError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return PlanResponse(plan=plan)
