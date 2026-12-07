"""利用者の嗜好（preferences 表）の読み出しと、オンボーディングで選んだ関心の書き込み（usecases層。設計書 §3.2・§4.3）。

嗜好は会話ごとの snapshot ではなく利用者に 1 つ（Repos の preferences）。会話の今の状態を作る側
（snapshot_store.current_state）と、登録後のオンボーディング（routers/accounts.py）が使う。
"""
from __future__ import annotations

import logging

from app.catalog.activity_store import get_planning_data
from app.crud.repos import Repos
from app.schemas.plan import VALUE_IDS, InterestTag
from app.usecases.event_log import add_event_quietly
from app.usecases.planning.apply.preferences import W_CHIP, W_VALUE_IMPLICIT, observe, observe_value
from app.usecases.state_merge import merge_state, split_state

logger = logging.getLogger(__name__)

# オンボーディングで選んだ関心の観測値（チップ「もっと◯◯を」と同じ v=+2。ただし status は inferred）
ONBOARDING_V = 2.0


async def get_preferences(repos: Repos, user_id: int) -> dict:
    """保存した嗜好（§4.3 の preferences の dict）。まだ無ければ {}。"""
    return await repos.get_preferences(user_id) or {}


async def set_onboarding_interests(repos: Repos, user_id: int, tags: list[InterestTag]) -> None:
    """オンボーディングで選んだ関心を嗜好に入れる（§3.2）。

    既存の嗜好から状態を組み直し、各タグに observe(v=+2, w=W_CHIP, status="inferred") を適用して保存する。
    タグの妥当性は routers の入力（InterestTag）で検査済み。
    """
    state = merge_state(None, await repos.get_preferences(user_id))
    data = get_planning_data()
    observations = []
    for tag in tags:
        observe(state, tag, ONBOARDING_V, W_CHIP, status="inferred")
        state.interests[tag] = state.interests[tag].model_copy(update={"registered": True})
        activities = [a for a in data.activities.values() if a.primary_tag == tag]
        for value in VALUE_IDS:
            if activities and sum(data.value_tags.get(a.id, {}).get(value) == 2 for a in activities) * 2 >= len(activities):
                observe_value(state, value, 2, W_VALUE_IMPLICIT, "inferred", "onboarding", record=False)
                observations.append(value)
    await repos.set_preferences(user_id, split_state(state)[0])
    for value in observations:
        await add_event_quietly(repos, logger, "value event write failed: %s", user_id, None, "value_observed", {
            "value": value, "v": 2, "w": W_VALUE_IMPLICIT, "status": "inferred", "source": "onboarding"})
