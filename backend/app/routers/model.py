"""Logged-in, read-only model information for the composer."""
from fastapi import APIRouter

from app.core.settings import get_settings
from app.routers._deps import CurrentUser
from app.routers._errors import errors
from app.usecases import llm_profile

router = APIRouter(tags=["model"], responses=errors(401, 503))


@router.get("/model")
async def model(user: CurrentUser):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    settings = get_settings()
    return {
        "active": llm_profile.state.active,
        "switching": llm_profile.state.switching,
        "models": llm_profile.model_options(settings),
    }
