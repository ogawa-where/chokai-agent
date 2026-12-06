"""登録・ログイン・ログアウト・ログイン中の利用者（routers層）。

docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1。管理者はパスワードで確認する。
POST /auth/register・/login・/logout、GET /auth/me、PUT /auth/interests・/auth/lang。
セッションのトークンは HttpOnly Cookie `session`（SameSite=Lax・Path=/・7日。公開時は Secure）。
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request, Response

from app.core.settings import get_settings
from app.core.startup import get_repos
from app.routers._deps import SESSION_COOKIE, CurrentUser, current_session, utcnow
from app.schemas.accounts import LangRequest, LoginRequest, MeResponse, RegisterRequest, RegisterResponse
from app.schemas.plan import InterestTag
from app.usecases import accounts
from app.usecases.i18n import t

router = APIRouter(prefix="/auth", tags=["auth"])


def _me_response(user: accounts.UserRow, is_admin: bool) -> MeResponse:
    return MeResponse(login_id=user.login_id, display_name=user.display_name, lang=user.lang,
                      role=user.role, is_admin=is_admin)  # pyright: ignore[reportArgumentType] - UserRow.role は str、MeResponse.role は Literal['admin','member']（食い違いは判断待ち）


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


@router.post("/register", response_model=RegisterResponse)
async def register(payload: RegisterRequest, response: Response,
                   accept_language: str | None = Header(default=None)) -> RegisterResponse:
    """登録。言語は Accept-Language の先頭のタグが ja なら ja、ほかは en（無指定は ja）（設計書 2026-10-17 §7）。"""
    lang = accounts.lang_from_accept_language(accept_language)
    try:
        user, token = await accounts.register(get_repos(), payload.display_name, lang, utcnow())
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=t("auth.name_taken", lang)) from exc
    _set_session_cookie(response, token)
    return RegisterResponse(login_id=user.login_id, display_name=user.display_name, role=user.role)  # pyright: ignore[reportArgumentType] - UserRow.role は str、RegisterResponse.role は Literal（同上）


@router.post("/login", response_model=MeResponse)
async def login(payload: LoginRequest, response: Response, request: Request,
                accept_language: str | None = Header(default=None)) -> MeResponse:
    lang = accounts.lang_from_accept_language(accept_language)
    ip = request.headers.get("X-Real-IP") or (request.client.host if request.client else "")
    try:
        result = await accounts.login(get_repos(), payload.name, utcnow(), payload.password, ip, lang)
    except accounts.LoginFailure as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc
    if result is None:
        raise HTTPException(status_code=404, detail=t("auth.name_not_found", lang))
    user, token = result
    _set_session_cookie(response, token)
    return _me_response(user, await accounts.token_is_admin(get_repos(), user, token))


@router.post("/logout")
async def logout(request: Request, response: Response) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await accounts.logout(get_repos(), token, utcnow())
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax",
                           secure=get_settings().cookie_secure)
    return {"ok": True}


@router.get("/me", response_model=MeResponse)
async def me(pair: tuple[accounts.UserRow, accounts.SessionRow] = Depends(current_session)) -> MeResponse:
    user, session = pair
    return _me_response(user, accounts.session_is_admin(user, session))


@router.put("/interests", status_code=204)
async def put_interests(user: CurrentUser,
                        tags: list[InterestTag] = Body(embed=True)) -> Response:
    """オンボーディングで選んだ関心を嗜好に保存する（§3.2・§4.3）。ログイン必須。

    本文は {tags: list[InterestTag]}。知らないタグは 422。
    """
    await accounts.set_onboarding_interests(get_repos(), user.id, list(tags))
    return Response(status_code=204)


@router.put("/lang", status_code=204)
async def put_lang(payload: LangRequest, user: CurrentUser) -> Response:
    """利用者の言語を変える（設計書 2026-10-17 §7）。本文は {lang: "ja"|"en"}。それ以外は 422。ログイン必須。"""
    await accounts.set_lang(get_repos(), user.id, payload.lang)
    return Response(status_code=204)
