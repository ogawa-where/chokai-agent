"""プランの登録・マイプラン（routers層）。ログイン必須。

POST   /plans/saved        {conversation_id, snapshot_id} → 201 {id}／同じ内容が登録済みなら 200 {id, duplicate:true}
GET    /plans/saved        本人の一覧（新しい順）
GET    /plans/saved/{id}   1件（payload は登録時の snapshot のまま）
DELETE /plans/saved/{id}   204（他人・無い id は 404）
PATCH  /plans/saved/{id}   題の変更・復元（204。同名の別プランがあれば 409）。/saved-plans/{id} でも受ける
題（登録時）と一覧の枠の見出しは利用者の言語（users.lang）。
"""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.core.startup import get_repos
from app.routers._deps import CurrentUser, SavedPlanId, utcnow
from app.routers._errors import errors
from app.schemas.saved_plans import SavedArea, SavedPlanDetail, SavedPlanItem, SavedPlanPatch, SaveRequest, SaveResponse
from app.usecases.records import saved_plans

router = APIRouter(prefix="/plans/saved", tags=["saved_plans"], responses=errors(401, 503))
# 古い画面が呼ぶ別名。ドキュメントには出さない
alias_router = APIRouter(
    prefix="/saved-plans", tags=["saved_plans"], responses=errors(401, 503), include_in_schema=False
)
_RENAME_ERRORS = errors(404, 409, 422)  # 409 は復元で同じ内容の登録が既にあるとき


def _item(view: saved_plans.SavedView, lang: str = "ja") -> SavedPlanItem:
    p = view.payload
    area = p.get("area")
    return SavedPlanItem(
        id=view.row.id,
        title=view.row.title,
        saved_at=view.row.saved_at,
        date=p.get("date"),
        area=SavedArea(**area) if area else None,
        slots_summary=saved_plans.slots_summary(p, lang),
    )


@router.post(
    "",
    response_model=SaveResponse,
    response_model_exclude_none=True,
    status_code=201,
    responses=errors(404, 422, plain_422=True),
    operation_id="save_plan",
    summary="プランを登録する",
)
async def save(req: SaveRequest, response: Response, user: CurrentUser) -> SaveResponse:
    result = await saved_plans.save(get_repos(), user, req.conversation_id, req.snapshot_id, utcnow(), lang=user.lang)
    if result.duplicate:
        response.status_code = 200
        return SaveResponse(id=result.row.id, duplicate=True)
    return SaveResponse(id=result.row.id)


@router.get(
    "", response_model=list[SavedPlanItem], operation_id="list_saved_plans", summary="登録したプランの一覧を取る"
)
async def list_saved(user: CurrentUser) -> list[SavedPlanItem]:
    return [_item(v, user.lang) for v in await saved_plans.list_saved(get_repos(), user)]


@router.get(
    "/{saved_id}",
    response_model=SavedPlanDetail,
    responses=errors(404, 422),
    operation_id="get_saved_plan",
    summary="登録したプランを 1 件取る",
)
async def get_one(saved_id: SavedPlanId, user: CurrentUser) -> SavedPlanDetail:
    view = await saved_plans.get_saved(get_repos(), user, saved_id)
    if view is None:
        raise saved_plans.SavedPlanNotFound
    return SavedPlanDetail(
        id=view.row.id,
        title=view.row.title,
        saved_at=view.row.saved_at,
        conversation_id=view.row.conversation_id,
        snapshot_id=view.row.snapshot_id,
        payload=view.payload,
    )


@router.delete(
    "/{saved_id}",
    status_code=204,
    responses=errors(404, 422),
    operation_id="delete_saved_plan",
    summary="登録したプランを削除する",
)
async def delete(saved_id: SavedPlanId, user: CurrentUser) -> Response:
    if await saved_plans.delete(get_repos(), user, saved_id, utcnow()) is None:
        raise saved_plans.SavedPlanNotFound
    return Response(status_code=204)


@alias_router.patch("/{saved_id}", status_code=204, responses=_RENAME_ERRORS)
@router.patch(
    "/{saved_id}",
    status_code=204,
    responses=_RENAME_ERRORS,
    operation_id="update_saved_plan",
    summary="登録したプランの題・復元を変える",
)
async def rename(payload: SavedPlanPatch, saved_id: SavedPlanId, user: CurrentUser) -> Response:
    await saved_plans.rename(get_repos(), user, saved_id, title=payload.title, restore=payload.restore)
    return Response(status_code=204)
