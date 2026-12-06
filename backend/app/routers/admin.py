"""管理者の利用者管理とモデル切り替え API。"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import require_admin
from app.usecases import accounts, admin, llm_profile

router = APIRouter(prefix="/admin", tags=["admin"])


class RoleRequest(BaseModel):
    role: Literal["admin", "member"]


class ModelRequest(BaseModel):
    target: Literal["detailed", "fast"]


@router.get("/users")
async def users(user: accounts.UserRow = Depends(require_admin)):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    return await admin.users(get_repos(), user.id)


@router.put("/users/{user_id}/role")
async def role(user_id: int, payload: RoleRequest, user: accounts.UserRow = Depends(require_admin)):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    try:
        return await admin.change_role(get_repos(), user.id, user_id, payload.role)
    except admin.RoleError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc


@router.get("/model")
async def model(user: accounts.UserRow = Depends(require_admin)):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    return await llm_profile.state.status(get_settings())


@router.post("/model")
async def switch_model(payload: ModelRequest, response: Response, user: accounts.UserRow = Depends(require_admin)):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    try:
        started = await llm_profile.state.start(get_repos(), get_settings(), user.id, payload.target)
    except llm_profile.ProfileConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    response.status_code = 202 if started else 200
    return {"active": llm_profile.state.active, "switching": llm_profile.state.switching, "target": llm_profile.state.target}
