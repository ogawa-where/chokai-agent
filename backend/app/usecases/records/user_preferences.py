"""利用者の嗜好（preferences 表）の読み出しと、オンボーディングで選んだ関心の書き込み。

嗜好は会話ごとの snapshot ではなく利用者に 1 つ（Repos の preferences）。会話の今の状態を作る側
（snapshot_store.current_state）と、登録後のオンボーディング（routers/accounts.py）が使う。
"""

from __future__ import annotations

import logging

from app.catalog.activity_store import get_planning_data
from app.crud.repos import Repos
from app.schemas.plan import VALUE_IDS, InterestTag
from app.usecases.planning.apply.preferences import W_CHIP, W_VALUE_IMPLICIT, observe, observe_value
from app.usecases.records.event_log import add_event_quietly
from app.usecases.records.state_merge import merge_state, rebase_preferences, split_state

logger = logging.getLogger(__name__)

# オンボーディングで選んだ関心の観測値（チップ「もっと◯◯を」と同じ v=+2。ただし status は inferred）
ONBOARDING_V = 2.0


async def get_preferences(repos: Repos, user_id: int) -> dict:
    """保存した嗜好（preferences の dict）。まだ無ければ {}。"""
    return await repos.get_preferences(user_id) or {}


def preferences_of(stored: dict | None) -> dict:
    """保存した嗜好を、split_state の prefs と同じ形（項目がそろった dict）にする。ターンの始めの値（base）を作るのに使う。"""
    return split_state(merge_state(None, stored))[0]


async def save_preferences(repos: Repos, user_id: int, base: dict | None, mine: dict) -> None:
    """嗜好を書く唯一の入口（usecases から repos.set_preferences を直に呼ばない。tests/architecture/test_layering.py が見張る）。

    base は読んだ時点の嗜好、mine は自分の結果（どちらも split_state の prefs の形）。利用者の行をロックして最新を読み直し、
    base と mine で違う項目だけを最新へ当てる（rebase_preferences）。読んでから書くまでの間に別の保存が入っても消さない。
    transaction() の中で呼ぶ（ロックは終わりまで続く）。base が None なら最新を base とみなす（mine を最新へそのまま当てる）。
    """
    await repos.lock_preferences(user_id)
    latest = await repos.get_preferences(user_id) or {}
    await repos.set_preferences(user_id, rebase_preferences(latest if base is None else base, mine, latest))


async def set_onboarding_interests(repos: Repos, user_id: int, tags: list[InterestTag]) -> None:
    """オンボーディングで選んだ関心を嗜好に入れる。

    既存の嗜好から状態を組み直し、各タグに observe(v=+2, w=W_CHIP, status="inferred") を適用して保存する。
    タグの妥当性は routers の入力（InterestTag）で検査済み。
    """
    async with repos.transaction() as tx:
        await tx.lock_preferences(user_id)  # 読む前に取る（読んだ値が書くまで古くならない）
        state = merge_state(None, await tx.get_preferences(user_id))
        base = split_state(state)[0]
        observations = _observe_onboarding(state, tags)
        await save_preferences(tx, user_id, base, split_state(state)[0])
    for value in observations:
        await add_event_quietly(
            repos,
            logger,
            "value event write failed: %s",
            user_id,
            None,
            "value_observed",
            {"value": value, "v": 2, "w": W_VALUE_IMPLICIT, "status": "inferred", "source": "onboarding"},
        )


def _observe_onboarding(state, tags: list[InterestTag]) -> list:
    """state に選んだ関心の観測を当て、観測した価値の一覧を返す。"""
    data = get_planning_data()
    observations = []
    for tag in tags:
        observe(state, tag, ONBOARDING_V, W_CHIP, status="inferred")
        state.interests[tag] = state.interests[tag].model_copy(update={"registered": True})
        activities = [a for a in data.activities.values() if a.primary_tag == tag]
        for value in VALUE_IDS:
            if activities and sum(data.value_tags.get(a.id, {}).get(value) == 2 for a in activities) * 2 >= len(
                activities
            ):
                observe_value(state, value, 2, W_VALUE_IMPLICIT, "inferred", "onboarding", record=False)
                observations.append(value)
    return observations
