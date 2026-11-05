"""ルート検索（routers層。設計書 2026-10-17 §6.3・§4.2）。ログイン必須。

POST /route          {conversation_id, snapshot_id, origin?, origin_mode?, origin_ref?} → RoutePayload
                     点は本人の会話の snapshot のプランからだけ取る（任意の点は受けない）。会話が他人のもの・
                     snapshot がその会話のものでなければ 404。OSRM が取れなくても 200（legs から落とし error に書く）。
                     error の文は利用者の言語（users.lang。設計書 2026-10-17 §7）。
GET  /route/origins  出発点の候補（道の駅・主な施設）[{id, label, lat, lon, kind}]。先頭が既定（道の駅象潟）
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import current_user
from app.schemas.route import RouteOriginItem, RoutePayload, RouteRequest
from app.usecases import accounts, conversations, routes

router = APIRouter(prefix="/route", tags=["route"])

_NOT_FOUND = "プランが見つかりません"


@router.post("", response_model=RoutePayload)
async def post_route(req: RouteRequest, user: accounts.UserRow = Depends(current_user)) -> RoutePayload:
    try:
        return await routes.route_for_snapshot(
            get_repos(), user, req.conversation_id, req.snapshot_id, req.origin, get_settings(),
            # 設計書 2026-10-20 §4：手段と要求のきっかけを usecases に渡す。
            destination=req.destination, destination_mode=req.destination_mode, destination_ref=req.destination_ref,
            profile=req.profile, trigger=req.trigger, origin_mode=req.origin_mode, origin_ref=req.origin_ref, lang=user.lang)
    except (conversations.ConversationNotFound, routes.SnapshotNotFound) as e:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from e


@router.get("/origins", response_model=list[RouteOriginItem])
async def get_origins(user: accounts.UserRow = Depends(current_user)) -> list[RouteOriginItem]:
    return routes.origin_candidates(get_settings(), lang=user.lang)


@router.get("/places")
async def get_places(q: str = Query(default="", max_length=200), limit: int = Query(default=10, ge=1, le=50), user: accounts.UserRow = Depends(current_user)):
    from app.usecases.places import search_places
    from app.usecases.planning.out_of_area import known_place
    outside = known_place(q)
    if outside:
        return {'out_of_area': outside}
    return search_places(q, limit, user.lang)
