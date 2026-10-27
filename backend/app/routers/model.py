"""Logged-in, read-only model information for the composer."""
from fastapi import APIRouter, Depends
from app.routers._deps import current_user
from app.usecases import llm_profile

router = APIRouter(tags=["model"])


@router.get("/model")
async def model(user=Depends(current_user)):
    return {
        "active": llm_profile.state.active,
        "switching": llm_profile.state.switching,
        "models": [
            {"id": "detailed", "label_ja": "くわしく", "label_en": "Detailed",
             "description_ja": "日本語が得意。返事に少し時間がかかります",
             "description_en": "strong in Japanese, slower replies"},
            {"id": "fast", "label_ja": "はやい", "label_en": "Fast",
             "description_ja": "返事が速い軽いモデル",
             "description_en": "lightweight, quick replies"},
        ],
    }
