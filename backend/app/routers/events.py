"""POST /events — 画面上の操作（タイムラインのタップ）を、本人の会話に結び付けて記録する（204）。"""
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.startup import get_repos
from app.routers._deps import CurrentUser
from app.schemas.limits import INT64_MAX
from app.usecases import conversations, ui_events

router = APIRouter(tags=['events'])


class TimelineTap(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['activity', 'leg', 'pin']
    # 0 は出発、100 は到着（帰着）の印。帰りの区間を押すと to_no=100 で届く（2026-11-05 に 422 になっていた）
    no: int | None = Field(default=None, ge=0, le=100, strict=True)
    from_no: int | None = Field(default=None, ge=0, le=100, strict=True)
    to_no: int | None = Field(default=None, ge=0, le=100, strict=True)


class EventRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    conversation_id: int | None = Field(default=None, ge=1, le=INT64_MAX, strict=True)
    kind: Literal['timeline_tap']
    data: TimelineTap


@router.post('/events', status_code=204)
async def post_event(payload: EventRequest, user: CurrentUser) -> Response:
    try:
        await ui_events.record_ui_event(get_repos(), user, payload.conversation_id, payload.kind,
                                     payload.data.model_dump(mode='json'))
    except conversations.ConversationNotFound as exc:
        raise HTTPException(status_code=404, detail='会話が見つかりません') from exc
    return Response(status_code=204)
