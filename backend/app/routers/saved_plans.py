"""プランの登録・マイプラン（routers層。設計書 2026-10-17 §5.1 C、§4.3 二重登録）。ログイン必須。

POST   /plans/saved        {conversation_id, snapshot_id} → 201 {id}／同じ内容が登録済みなら 200 {id, duplicate:true}
GET    /plans/saved        本人の一覧（新しい順）
GET    /plans/saved/{id}   1件（payload は登録時の snapshot のまま）
DELETE /plans/saved/{id}   204（他人・無い id は 404）
題（登録時）と一覧の枠の見出しは利用者の言語（users.lang。設計書 2026-10-17 §7）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Response

from app.core.startup import get_repos
from app.routers._deps import current_user, utcnow
from app.schemas.saved_plans import SavedArea, SavedPlanDetail, SavedPlanItem, SavedPlanPatch, SaveRequest, SaveResponse
from app.usecases import accounts, saved_plans

router = APIRouter(prefix="/plans/saved", tags=["saved_plans"])
alias_router = APIRouter(prefix="/saved-plans", tags=["saved_plans"])

_NOT_FOUND = "登録したプランが見つかりません"
_SNAPSHOT_NOT_FOUND = "プランが見つかりません"


def _item(view: saved_plans.SavedView, lang: str = "ja") -> SavedPlanItem:
    p = view.payload
    area = p.get("area")
    return SavedPlanItem(
        id=view.row.id, title=view.row.title, saved_at=view.row.saved_at, date=p.get("date"),
        area=SavedArea(**area) if area else None, slots_summary=saved_plans.slots_summary(p, lang),
    )


@router.post("", response_model=SaveResponse, response_model_exclude_none=True, status_code=201)
async def save(req: SaveRequest, response: Response,
               user: accounts.UserRow = Depends(current_user)) -> SaveResponse:
    try:
        result = await saved_plans.save(get_repos(), user, req.conversation_id, req.snapshot_id, utcnow(),
                                        lang=user.lang)
    except saved_plans.SnapshotNotFound as e:
        raise HTTPException(status_code=404, detail=_SNAPSHOT_NOT_FOUND) from e
    except saved_plans.NotSavable as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    if result.duplicate:
        response.status_code = 200
        return SaveResponse(id=result.row.id, duplicate=True)
    return SaveResponse(id=result.row.id)


@router.get("", response_model=list[SavedPlanItem])
async def list_saved(user: accounts.UserRow = Depends(current_user)) -> list[SavedPlanItem]:
    return [_item(v, user.lang) for v in await saved_plans.list_saved(get_repos(), user)]


@router.get("/{saved_id}", response_model=SavedPlanDetail)
async def get_one(saved_id: int = Path(ge=1, le=2**63-1), user: accounts.UserRow = Depends(current_user)) -> SavedPlanDetail:
    view = await saved_plans.get_saved(get_repos(), user, saved_id)
    if view is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return SavedPlanDetail(id=view.row.id, title=view.row.title, saved_at=view.row.saved_at,
                           conversation_id=view.row.conversation_id, snapshot_id=view.row.snapshot_id,
                           payload=view.payload)


@router.delete("/{saved_id}", status_code=204)
async def delete(saved_id: int = Path(ge=1, le=2**63-1), user: accounts.UserRow = Depends(current_user)) -> Response:
    if await saved_plans.delete(get_repos(), user, saved_id, utcnow()) is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return Response(status_code=204)


@alias_router.patch("/{saved_id}", status_code=204)
@router.patch("/{saved_id}", status_code=204)
async def rename(payload: SavedPlanPatch, saved_id: int = Path(ge=1, le=2**63-1), user: accounts.UserRow = Depends(current_user)):
    repos = get_repos()
    row = await repos.get_saved(saved_id)
    if row is None or row.user_id != user.id or (row.deleted_at is not None and not payload.restore):
        raise HTTPException(404, _NOT_FOUND)
    if payload.restore:
        existing = await repos.find_saved_by_hash(user.id, row.content_hash)
        if existing is not None and existing.id != saved_id:
            raise HTTPException(409, "同じ内容のプランが登録済みです")
        await repos.restore_saved(saved_id)
    if payload.title is not None:
        await repos.rename_saved(saved_id, payload.title.strip())
    return Response(status_code=204)
