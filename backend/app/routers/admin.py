"""管理者の利用者管理とモデル切り替え API。"""

from fastapi import APIRouter, Response

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import CurrentAdmin, UserId
from app.routers._errors import errors
from app.schemas.admin import AdminUser, AdminUsers, ModelRequest, RoleRequest
from app.schemas.model import AdminModelStatus, ModelSwitchResponse
from app.usecases.accounts import admin
from app.usecases.backends import llm_profile

router = APIRouter(prefix="/admin", tags=["admin"], responses=errors(401, 403, 503))


@router.get("/users", response_model=AdminUsers, operation_id="list_admin_users", summary="利用者の一覧を取る")
async def users(user: CurrentAdmin) -> dict:
    return await admin.users(get_repos(), user.id)


@router.put(
    "/users/{user_id}/role",
    response_model=AdminUser,
    responses=errors(404, 409, 422),
    operation_id="change_user_role",
    summary="利用者の役割を変える",
)
async def role(user_id: UserId, payload: RoleRequest, user: CurrentAdmin) -> dict:
    return await admin.change_role(get_repos(), user.id, user_id, payload.role)


@router.get(
    "/model", response_model=AdminModelStatus, operation_id="get_admin_model", summary="モデル切り替えの状態を取る"
)
async def model(user: CurrentAdmin) -> dict:
    return await llm_profile.state.status(get_settings())


@router.post(
    "/model",
    response_model=ModelSwitchResponse,
    responses={
        **errors(409, 422),
        202: {"model": ModelSwitchResponse, "description": "切り替えを始めた（もう同じ状態なら 200）"},
    },
    operation_id="switch_admin_model",
    summary="モデルを切り替える",
)
async def switch_model(payload: ModelRequest, response: Response, user: CurrentAdmin) -> dict:
    started = await llm_profile.state.start(get_repos(), get_settings(), user.id, payload.target)
    response.status_code = 202 if started else 200
    return {
        "active": llm_profile.state.active,
        "switching": llm_profile.state.switching,
        "target": llm_profile.state.target,
    }
