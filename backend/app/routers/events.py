"""POST /events — 画面上の操作（タイムラインのタップ）を、本人の会話に結び付けて記録する（204）。"""
from fastapi import APIRouter, Response

from app.core.startup import get_repos
from app.routers._deps import CurrentUser
from app.routers._errors import errors
from app.schemas.events import EventRequest
from app.usecases import ui_events

router = APIRouter(tags=['events'], responses=errors(401, 503))


@router.post('/events', status_code=204, responses=errors(404, 422), operation_id='record_event',
             summary='画面の操作を記録する')
async def post_event(payload: EventRequest, user: CurrentUser) -> Response:
    await ui_events.record_ui_event(get_repos(), user, payload.conversation_id, payload.kind,
                                    payload.data.model_dump(mode='json'))
    return Response(status_code=204)
