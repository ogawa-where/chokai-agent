"""認証済みの音声入力。受信サイズを逐次制限してメモリだけで中継する。"""

import time
from typing import Literal

from fastapi import APIRouter, Request, Response

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import CurrentUser
from app.routers._errors import VOICE_PROBLEMS, ApiError, errors
from app.schemas.stt import SttResponse
from app.usecases.backends import voice
from app.usecases.i18n import t

router = APIRouter(tags=["stt"], responses=errors(401, 503))
TYPES = {
    "audio/webm",
    "audio/ogg",
    "audio/mp4",
    "audio/aac",
    "audio/x-m4a",
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "video/webm",
    "video/mp4",
}


def get_limiter(request: Request) -> voice.VoiceLimiter:
    # アプリ単位で保持する（複数ワーカーにはしない）。
    if not hasattr(request.app.state, "voice_limiter"):
        request.app.state.voice_limiter = voice.VoiceLimiter()
    return request.app.state.voice_limiter


@router.post(
    "/stt",
    response_model=SttResponse,
    responses=errors(400, 413, 415, 422, 429, plain_422=True),
    operation_id="transcribe_audio",
    summary="音声を文字に起こす",
)
async def post_stt(
    request: Request, response: Response, user: CurrentUser, lang: Literal["ja", "en", "auto"] = "ja"
) -> dict:
    started = time.monotonic()
    content_type = request.headers.get("content-type", "")
    if content_type.split(";", 1)[0].strip().lower() not in TYPES:
        raise ApiError(415, "unsupported_media_type", "unsupported_media_type")
    try:
        length = request.headers.get("content-length")
        if length is not None and int(length) > voice.MAX_BYTES:
            raise voice.VoiceError("too_large")
        with get_limiter(request).acquire(user.id):
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > voice.MAX_BYTES:
                    raise voice.VoiceError("too_large")
                body.extend(chunk)
            if not body:
                raise ApiError(400, "empty_body", "empty_body")
            result = await voice.transcribe(
                get_repos(), user, get_settings().stt_url, bytes(body), content_type, lang, started
            )
    except voice.VoiceError as exc:
        status, code = VOICE_PROBLEMS[exc.key]
        raise ApiError(status, t("stt." + exc.key, user.lang), code) from None
    except ValueError:
        raise ApiError(400, "invalid_content_length", "invalid_content_length") from None
    response.headers["Cache-Control"] = "no-store"
    return result
