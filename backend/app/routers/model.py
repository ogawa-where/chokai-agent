"""Logged-in, read-only model information for the composer."""
from fastapi import APIRouter

from app.core.settings import get_settings
from app.routers._deps import CurrentUser
from app.usecases import llm_profile

router = APIRouter(tags=["model"])


@router.get("/model")
async def model(user: CurrentUser):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    settings = get_settings()
    return {
        "active": llm_profile.state.active,
        "switching": llm_profile.state.switching,
        "models": [
            {"id": "detailed", "display_name": settings.model_display_names.get(settings.vllm_model, settings.vllm_model), "label_ja": "くわしい", "label_en": "Detailed",
             "description_ja": "説明がていねいで正確。返事は少しゆっくり",
             "description_en": "thorough and accurate, slower replies"},
            {"id": "fast", "display_name": settings.model_display_names.get(settings.vllm_fast_model, settings.vllm_fast_model), "label_ja": "はやい", "label_en": "Fast",
             "description_ja": "返事が速い軽いモデル",
             "description_en": "lightweight, quick replies"},
        ],
    }
