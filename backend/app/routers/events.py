"""画面上の操作を、本人の会話に結び付けて記録する。"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.startup import get_repos
from app.routers._deps import current_user
from app.usecases import accounts, conversations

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
    conversation_id: int | None = Field(default=None, ge=1, le=2**63-1, strict=True)
    kind: Literal['timeline_tap']
    data: TimelineTap


@router.post('/events', status_code=204)
async def post_event(payload: EventRequest, user: accounts.UserRow = Depends(current_user)) -> Response:
    repos = get_repos()
    if payload.conversation_id is not None:
        try:
            await conversations.get_own_conversation(repos, user, payload.conversation_id)
        except conversations.ConversationNotFound as exc:
            raise HTTPException(status_code=404, detail='会話が見つかりません') from exc
    await repos.add_event(user.id, payload.conversation_id, payload.kind, payload.data.model_dump(mode='json'))
    return Response(status_code=204)
