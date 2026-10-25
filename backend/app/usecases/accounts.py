"""登録・ログイン・セッション（usecases層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1）。

呼び名の照合キーで登録・ログインする。旧ランダム ID も引き続き照合する。
セッションは7日間有効で、ログアウトで無効化する。
"""
from __future__ import annotations

import logging
import secrets
import unicodedata
from datetime import datetime, timedelta

from app.crud.repos import Repos, UserRow
from app.crud.activity_store import get_planning_data
from app.schemas.plan import VALUE_IDS
from app.usecases.planning.preferences import observe_value, W_VALUE_IMPLICIT
from app.usecases.planning.preferences import W_CHIP, observe
from app.usecases.state_merge import merge_state, split_state

logger = logging.getLogger(__name__)

SESSION_TTL = timedelta(days=7)
# オンボーディングで選んだ関心の観測値（チップ「もっと◯◯を」と同じ v=+2。ただし status は inferred）
ONBOARDING_V = 2.0


def name_key(name: str) -> str:
    """NFKC → 前後空白除去 → 空白の連続を1つ → casefold。"""
    return " ".join(unicodedata.normalize("NFKC", name).split()).casefold()


def new_session_token() -> str:
    """セッションの不透明なトークン（32バイトの乱数を URL 安全な文字列に）。"""
    return secrets.token_urlsafe(32)


async def _start_session(repos: Repos, user: UserRow, now: datetime) -> str:
    token = new_session_token()
    await repos.create_session(token, user.id, now + SESSION_TTL)
    return token


async def register(repos: Repos, display_name: str, lang: str, now: datetime) -> tuple[UserRow, str]:
    """利用者とセッションを作る。名前の重複は Repos の ValueError を返す。"""
    user = await repos.create_user(name_key(display_name), display_name.strip(), lang)
    return user, await _start_session(repos, user, now)


async def login(repos: Repos, name: str, now: datetime) -> tuple[UserRow, str] | None:
    """名前を優先し、見つからなければ旧 ID でも照合する。"""
    user = await repos.get_user_by_login(name_key(name))
    if user is None:
        legacy_id = "".join(unicodedata.normalize("NFKC", name).split()).upper()
        user = await repos.get_user_by_login(legacy_id)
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
    data = get_planning_data()
    observations = []
    for tag in tags:
        observe(state, tag, ONBOARDING_V, W_CHIP, status="inferred")
        activities = [a for a in data.activities.values() if a.primary_tag == tag]
        for value in VALUE_IDS:
            if activities and sum(data.value_tags.get(a.id, {}).get(value) == 2 for a in activities) * 2 >= len(activities):
                observe_value(state, value, 2, W_VALUE_IMPLICIT, "inferred", "onboarding", record=False)
                observations.append(value)
    await repos.set_preferences(user_id, split_state(state)[0])
    for value in observations:
        try:
            await repos.add_event(user_id, None, "value_observed", {
                "value": value, "v": 2, "w": W_VALUE_IMPLICIT, "status": "inferred", "source": "onboarding"})
        except Exception as e:
            logger.warning("value event write failed: %s", e)
