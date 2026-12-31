"""ログイン中の利用者向けの、読み取り専用のモデル情報（入力欄に出す）。"""

from fastapi import APIRouter

from app.core.settings import get_settings
from app.routers._deps import CurrentUser
from app.routers._errors import errors
from app.schemas.model import PublicModelState
from app.usecases.backends import llm_profile

router = APIRouter(tags=["model"], responses=errors(401, 503))


@router.get(
    "/model", response_model=PublicModelState, operation_id="get_public_model", summary="入力欄に出すモデルの状態を取る"
)
async def model(user: CurrentUser) -> dict:
    settings = get_settings()
    return {
        "active": llm_profile.state.active,
        "switching": llm_profile.state.switching,
        "models": llm_profile.model_options(settings),
    }
