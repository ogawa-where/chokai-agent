"""登録・ログイン・セッション（usecases層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1）。

パスワードは無い（利用者の決定）。ユーザー名を入れるとログイン ID（英大文字＋数字の8文字）を発行し、
以後はログイン ID だけでログインする。セッションはサーバが発行する不透明なトークンで、有効期限は7日。
ログアウトで revoked_at を立てて無効化する。Web フレームワークは知らない（Cookie は routers 層が扱う）。
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from app.crud.repos import Repos, UserRow
from app.usecases.planning.preferences import W_CHIP, observe
from app.usecases.state_merge import merge_state, split_state

# 読み上げやすく打ち間違えにくい文字だけ（紛らわしい 0 O 1 I を除く）
LOGIN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LOGIN_ID_LENGTH = 8
SESSION_TTL = timedelta(days=7)
# オンボーディングで選んだ関心の観測値（チップ「もっと◯◯を」と同じ v=+2。ただし status は inferred）
ONBOARDING_V = 2.0
# login_id の衝突（32^8 ≈ 1.1兆通り）で再生成する上限。実地実験の規模では1回目でまず通る
_MAX_ID_ATTEMPTS = 10


def new_login_id() -> str:
    """ログイン ID（LOGIN_ALPHABET から8文字。secrets で選ぶ）。"""
    return "".join(secrets.choice(LOGIN_ALPHABET) for _ in range(LOGIN_ID_LENGTH))


def new_session_token() -> str:
    """セッションの不透明なトークン（32バイトの乱数を URL 安全な文字列に）。"""
    return secrets.token_urlsafe(32)


async def _start_session(repos: Repos, user: UserRow, now: datetime) -> str:
    token = new_session_token()
    await repos.create_session(token, user.id, now + SESSION_TTL)
    return token


async def register(repos: Repos, display_name: str, lang: str, now: datetime) -> tuple[UserRow, str]:
    """利用者を作ってセッションを始める。(user, token) を返す。login_id が衝突したら作り直す。"""
    for _ in range(_MAX_ID_ATTEMPTS):
        try:
            user = await repos.create_user(new_login_id(), display_name, lang)
        except ValueError:  # login_id の重複（Repos の契約）
            continue
        return user, await _start_session(repos, user, now)
    raise RuntimeError("ログイン ID を発行できない（衝突が続いた）")


async def login(repos: Repos, login_id: str, now: datetime) -> tuple[UserRow, str] | None:
    """ログイン ID でセッションを始める。知らない ID なら None。"""
    user = await repos.get_user_by_login(login_id)
    if user is None:
        return None
    return user, await _start_session(repos, user, now)


async def logout(repos: Repos, token: str, now: datetime) -> None:
    """セッションを無効化する（revoked_at を立てる。無いトークンなら何もしない）。"""
    await repos.revoke_session(token, now)


async def resolve_session(repos: Repos, token: str | None, now: datetime) -> UserRow | None:
    """トークンから利用者を引く。無い・ログアウト済み・期限切れ（now >= expires_at）なら None。"""
    if not token:
        return None
    session = await repos.get_session(token)
    if session is None or session.revoked_at is not None or now >= session.expires_at:
        return None
    return await repos.get_user(session.user_id)


async def set_lang(repos: Repos, user_id: int, lang: str) -> None:
    """利用者の言語（ja / en）を変える（設計書 2026-10-17 §7）。値の妥当性は routers の入力で検査済み。

    以後のプラン・注記・見出し・道順の誤り・登録名がこの言語になる。LLM の答えは発話の言語のまま。
    """
    await repos.set_user_lang(user_id, lang)


def lang_from_accept_language(header: str | None) -> str:
    """登録時の言語：Accept-Language の先頭の言語タグが ja で始まれば "ja"、ほかの言語は "en"（§7）。

    無い・空のときは "ja"（今までの既定）。中国語・韓国語などの端末で日本語の画面にしない（最終レビュー I2）。
    """
    first = (header or "").split(",", 1)[0].split(";", 1)[0].strip().lower()
    if not first:
        return "ja"
    return "ja" if first.startswith("ja") else "en"


async def get_preferences(repos: Repos, user_id: int) -> dict:
    """保存した嗜好（§4.3 の preferences の dict）。まだ無ければ {}。"""
    return await repos.get_preferences(user_id) or {}


async def set_onboarding_interests(repos: Repos, user_id: int, tags: list[str]) -> None:
    """オンボーディングで選んだ関心を嗜好に入れる（§3.2）。

    既存の嗜好から状態を組み直し、各タグに observe(v=+2, w=W_CHIP, status="inferred") を適用して保存する。
    タグの妥当性は routers の入力（InterestTag）で検査済み。
    """
    state = merge_state(None, await repos.get_preferences(user_id))
    for tag in tags:
        observe(state, tag, ONBOARDING_V, W_CHIP, status="inferred")
    await repos.set_preferences(user_id, split_state(state)[0])
