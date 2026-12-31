"""登録・ログイン・ログアウト・ログイン中の利用者（routers層）。

管理者はパスワードで確認する。
POST /auth/register・/login・/logout、GET /auth/me、PUT /auth/interests・/auth/lang。
セッションのトークンは HttpOnly Cookie `session`（SameSite=Lax・Path=/・7日。公開時は Secure）。
"""

from __future__ import annotations

from fastapi import APIRouter, Body, Header, Request, Response

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import SESSION_COOKIE, CurrentSession, CurrentUser, utcnow
from app.routers._errors import ApiError, errors
from app.schemas.accounts import LangRequest, LoginRequest, MeResponse, RegisterRequest, RegisterResponse
from app.schemas.plan import InterestTag
from app.usecases.accounts import accounts
from app.usecases.i18n import t
from app.usecases.records import user_preferences

router = APIRouter(prefix="/auth", tags=["auth"])


def _me_response(user: accounts.UserRow, is_admin: bool) -> MeResponse:
    return MeResponse(
        login_id=user.login_id, display_name=user.display_name, lang=user.lang, role=user.role, is_admin=is_admin
    )


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(accounts.SESSION_TTL.total_seconds()),
        path="/",
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )


def _client_ip(request: Request) -> str:
    """ログイン・登録の失敗回数を数える相手の IP（nginx が付ける X-Real-IP を優先）。"""
    return request.headers.get("X-Real-IP") or (request.client.host if request.client else "")


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=201,
    responses=errors(401, 409, 422, 429, 503),
    operation_id="register",
    summary="登録する",
)
async def register(
    payload: RegisterRequest, response: Response, request: Request, accept_language: str | None = Header(default=None)
) -> RegisterResponse:
    """登録。言語は Accept-Language の先頭のタグが ja なら ja、ほかは en（無指定は ja）。"""
    lang = accounts.lang_from_accept_language(accept_language)
    try:
        user, token = await accounts.register(
            get_repos(), payload.display_name, lang, utcnow(), payload.password, _client_ip(request)
        )
    except ValueError as exc:
        raise ApiError(409, t("auth.name_taken", lang), "name_taken") from exc
    _set_session_cookie(response, token)
    return RegisterResponse(
        login_id=user.login_id,
        display_name=user.display_name,
        role=user.role,
        is_admin=await accounts.token_is_admin(get_repos(), user, token),
    )


@router.post(
    "/login",
    response_model=MeResponse,
    responses=errors(401, 404, 422, 429, 503),
    operation_id="login",
    summary="ログインする",
)
async def login(
    payload: LoginRequest, response: Response, request: Request, accept_language: str | None = Header(default=None)
) -> MeResponse:
    lang = accounts.lang_from_accept_language(accept_language)
    ip = _client_ip(request)
    result = await accounts.login(
        get_repos(), payload.name, utcnow(), payload.password, ip, lang
    )  # 拒否は LoginFailure（対応表が 401・429 にする）
    if result is None:
        raise ApiError(404, t("auth.name_not_found", lang), "name_not_found")
    user, token = result
    _set_session_cookie(response, token)
    return _me_response(user, await accounts.token_is_admin(get_repos(), user, token))


@router.post("/logout", status_code=204, responses=errors(503), operation_id="logout", summary="ログアウトする")
async def logout(request: Request) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await accounts.logout(get_repos(), token, utcnow())
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=get_settings().cookie_secure)
    return response


@router.get(
    "/me",
    response_model=MeResponse,
    responses=errors(401, 503),
    operation_id="get_me",
    summary="ログイン中の利用者を取る",
)
async def me(pair: CurrentSession) -> MeResponse:
    user, session = pair
    return _me_response(user, accounts.session_is_admin(user, session))


@router.put(
    "/interests",
    status_code=204,
    responses=errors(401, 422, 503),
    operation_id="update_interests",
    summary="関心を保存する",
)
async def put_interests(user: CurrentUser, tags: list[InterestTag] = Body(embed=True)) -> Response:
    """オンボーディングで選んだ関心を嗜好に保存する。ログイン必須。

    本文は {tags: list[InterestTag]}。知らないタグは 422。
    """
    await user_preferences.set_onboarding_interests(get_repos(), user.id, list(tags))
    return Response(status_code=204)


@router.put(
    "/lang", status_code=204, responses=errors(401, 422, 503), operation_id="update_lang", summary="言語を変える"
)
async def put_lang(payload: LangRequest, user: CurrentUser) -> Response:
    """利用者の言語を変える。本文は {lang: "ja"|"en"}。それ以外は 422。ログイン必須。"""
    await accounts.set_lang(get_repos(), user.id, payload.lang)
    return Response(status_code=204)
