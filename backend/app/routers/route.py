"""ルート検索（routers層）。ログイン必須。

POST /route          {conversation_id, snapshot_id, origin?, origin_mode?, origin_ref?} → RoutePayload
                     点は本人の会話の snapshot のプランからだけ取る（任意の点は受けない）。会話が他人のもの・
                     snapshot がその会話のものでなければ 404。OSRM が取れなくても 200（legs から落とし error に書く）。
                     error の文は利用者の言語（users.lang）。
GET  /route/origins  出発点の候補（道の駅・主な施設）[{id, label, lat, lon, kind}]。先頭が既定（道の駅おおうち「ぽぽろっこ」）
GET  /route/places   場所の検索 ?q=&limit=。圏外の地名なら {out_of_area}、それ以外は候補の一覧
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import CurrentUser
from app.routers._errors import SNAPSHOT_NOT_FOUND, ApiError, errors
from app.schemas.route import PlaceSearchResult, RouteOriginItem, RoutePayload, RouteRequest
from app.usecases.geo import place_lookup, route_legs
from app.usecases.records import conversations

router = APIRouter(prefix="/route", tags=["route"], responses=errors(401, 503))


@router.post(
    "",
    response_model=RoutePayload,
    responses=errors(404, 422),
    operation_id="compute_route",
    summary="プランの道順を求める",
)
async def post_route(req: RouteRequest, user: CurrentUser) -> RoutePayload:
    try:
        return await route_legs.route_for_snapshot(
            get_repos(),
            user,
            req.conversation_id,
            req.snapshot_id,
            req.origin,
            get_settings(),
            # 手段と要求のきっかけを usecases に渡す。
            destination=req.destination,
            destination_mode=req.destination_mode,
            destination_ref=req.destination_ref,
            profile=req.profile,
            trigger=req.trigger,
            origin_mode=req.origin_mode,
            origin_ref=req.origin_ref,
            lang=user.lang,
        )
    except (conversations.ConversationNotFound, conversations.SnapshotNotFound) as e:
        # 会話が無いときも文面は「プランが見つかりません」（今までどおり。対応表の「会話が見つかりません」にしない）
        raise ApiError(404, SNAPSHOT_NOT_FOUND, "snapshot_not_found") from e


@router.get(
    "/origins", response_model=list[RouteOriginItem], operation_id="list_route_origins", summary="出発点の候補を取る"
)
async def get_origins(user: CurrentUser) -> list[RouteOriginItem]:
    return route_legs.origin_candidates(get_settings(), lang=user.lang)


@router.get(
    "/places",
    response_model=PlaceSearchResult,
    responses=errors(422),
    operation_id="search_route_places",
    summary="場所を名前で検索する",
)
async def get_places(
    user: CurrentUser, q: str = Query(default="", max_length=200), limit: int = Query(default=10, ge=1, le=50)
) -> dict[str, str] | list[dict]:
    return place_lookup.lookup_places(q, limit, user.lang)
