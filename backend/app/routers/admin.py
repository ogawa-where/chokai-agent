"""管理者の利用者管理とモデル切り替え API。"""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Response
from pydantic import BaseModel, ConfigDict

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import require_admin
from app.routers._errors import errors
from app.schemas.limits import INT64_MAX
from app.usecases import accounts, admin, llm_profile

router = APIRouter(prefix="/admin", tags=["admin"], responses=errors(401, 403, 503))


class RoleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["admin", "member"]


class ModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["detailed", "fast"]


@router.get("/users")
async def users(user: accounts.UserRow = Depends(require_admin)):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    return await admin.users(get_repos(), user.id)


@router.put("/users/{user_id}/role", responses=errors(404, 409, 422))
async def role(user_id: Annotated[int, Path(ge=1, le=INT64_MAX)], payload: RoleRequest, user: accounts.UserRow = Depends(require_admin)):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    return await admin.change_role(get_repos(), user.id, user_id, payload.role)


@router.get("/model")
async def model(user: accounts.UserRow = Depends(require_admin)):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    return await llm_profile.state.status(get_settings())


@router.post("/model", responses={**errors(409, 422), 202: {"description": "切り替えを始めた（もう同じ状態なら 200）"}})
async def switch_model(payload: ModelRequest, response: Response, user: accounts.UserRow = Depends(require_admin)):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    started = await llm_profile.state.start(get_repos(), get_settings(), user.id, payload.target)
    response.status_code = 202 if started else 200
    return {"active": llm_profile.state.active, "switching": llm_profile.state.switching, "target": llm_profile.state.target}
