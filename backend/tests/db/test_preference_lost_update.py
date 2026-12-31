"""/chat が LLM を待っている間に別の /plan が嗜好を更新しても、/chat の保存がそれを古い値で上書きしない。

/chat は嗜好を読んでから LLM を待ち、最後に snapshot と一緒に嗜好を書く。その間に別のタブ・別の会話の /plan が
嗜好（interests）を変えると、書き戻しが /plan の変更を消していた。/chat は「このターンが変えた項目」だけを最新の嗜好へ当てる。
"""

from __future__ import annotations

import pytest

from app.core.settings import Settings
from app.schemas.plan import PlanAction
from app.usecases.planning.apply.preferences import W_CHIP, observe
from app.usecases.records import plan_action, turn_prep
from app.usecases.records.state_merge import merge_state
from tests.support.conversations_support import T0, _payload, _user, fixed_build_plan, repos
from tests.support.planning_fakes import NOW


async def _chat_turn_that_likes(repos, user, conv_id: int, tag: str):
    """/chat の 1 ターンの流れ：準備（嗜好を読む）→ LLM を待つ（ここで割り込みが入る）→ 保存。"""
    prep = await turn_prep.prepare_turn(repos, user, conv_id, "こんにちは", T0)

    async def finish():
        state = prep.plan_state.model_copy(deep=True) if prep.plan_state else merge_state(None, None)
        observe(state, tag, 2.0, W_CHIP, status="confirmed")
        payload = _payload(state)
        return await turn_prep.record_plan(repos, prep, payload, trigger="chat")

    return finish


@pytest.mark.asyncio
async def test_plan_chip_during_chat_is_kept(repos):
    user = await _user(repos)
    chat_conv = await repos.create_conversation(user.id, "A")
    other_conv = await repos.create_conversation(user.id, "B")
    finish = await _chat_turn_that_likes(repos, user, chat_conv.id, "food")  # 嗜好を読んだ後

    # LLM を待っている間に、別の会話の /plan が「もっと水辺」を押す
    action = PlanAction(kind="chip", chip_id="more:water")
    await plan_action.apply_plan_action(
        repos, user, other_conv.id, action, T0, settings=Settings(intake_questions=False)
    )
    assert (await repos.get_preferences(user.id))["interests"]["water"]["mean"] > 0

    await finish()
    interests = (await repos.get_preferences(user.id))["interests"]
    assert "water" in interests, "/plan の変更が /chat の保存で消えた"
    assert interests["food"]["mean"] > 0  # /chat 自身の変更も入る


@pytest.mark.asyncio
async def test_chat_without_changes_leaves_latest_preferences_alone(repos):
    user = await _user(repos)
    chat_conv = await repos.create_conversation(user.id, "A")
    other_conv = await repos.create_conversation(user.id, "B")
    prep = await turn_prep.prepare_turn(repos, user, chat_conv.id, "こんにちは", T0)
    await plan_action.apply_plan_action(
        repos,
        user,
        other_conv.id,
        PlanAction(kind="chip", chip_id="more:water"),
        T0,
        settings=Settings(intake_questions=False),
    )
    before = await repos.get_preferences(user.id)
    state = prep.plan_state or merge_state(None, None)
    await turn_prep.record_plan(repos, prep, _payload(state), trigger="chat")  # 嗜好を変えないターン
    assert await repos.get_preferences(user.id) == before


@pytest.mark.asyncio
async def test_chat_keeps_its_own_removal_and_other_lists(repos):
    """/chat が嗜好の項目を消した（prompted_avoid を増やす）とき、割り込みの変更と両方が残る。"""
    user = await _user(repos)
    chat_conv = await repos.create_conversation(user.id, "A")
    other_conv = await repos.create_conversation(user.id, "B")
    prep = await turn_prep.prepare_turn(repos, user, chat_conv.id, "こんにちは", T0)
    await plan_action.apply_plan_action(
        repos,
        user,
        other_conv.id,
        PlanAction(kind="chip", chip_id="more:water"),
        T0,
        settings=Settings(intake_questions=False),
    )
    state = prep.plan_state.model_copy(deep=True) if prep.plan_state else merge_state(None, None)
    state.prompted_avoid.append("food")
    await turn_prep.record_plan(repos, prep, _payload(state), trigger="chat")
    prefs = await repos.get_preferences(user.id)
    assert prefs["prompted_avoid"] == ["food"] and "water" in prefs["interests"]


def test_rebase_applies_only_what_this_turn_changed():
    from app.usecases.records.state_merge import rebase_preferences

    base = {
        "interests": {"food": {"mean": 1}, "snow": {"mean": 1}},
        "values": {},
        "learned": {"a": True},
        "prompted_avoid": ["food"],
        "dismissed": [{"id": "ACT-1", "reason": "visited"}],
    }
    mine = {
        "interests": {"food": {"mean": 2}},
        "values": {},
        "learned": {"a": True},  # food を更新・snow を消した
        "prompted_avoid": [],
        "dismissed": [{"id": "ACT-1", "reason": "visited"}, {"id": "ACT-2", "reason": "visited"}],
    }
    latest = {
        "interests": {"food": {"mean": 1}, "snow": {"mean": 1}, "water": {"mean": 3}},
        "values": {"x": {"mean": 1}},
        "learned": {"a": True, "b": False},
        "prompted_avoid": ["food", "onsen"],
        "dismissed": [{"id": "ACT-1", "reason": "visited"}, {"id": "ACT-9", "reason": "visited"}],
    }
    out = rebase_preferences(base, mine, latest)
    assert out["interests"] == {"food": {"mean": 2}, "water": {"mean": 3}}
    assert out["values"] == {"x": {"mean": 1}}
    assert out["learned"] == {"a": True, "b": False}
    assert out["prompted_avoid"] == ["onsen"]
    assert [d["id"] for d in out["dismissed"]] == ["ACT-1", "ACT-9", "ACT-2"]


def test_rebase_with_nothing_stored_gives_this_turns_result():
    from app.usecases.records.state_merge import rebase_preferences, split_state

    empty = split_state(merge_state(None, None))[0]
    mine = {**empty, "learned": {"a": True}}
    assert rebase_preferences(empty, mine, {}) == {**empty, "learned": {"a": True}}


def test_rebase_adds_up_two_observations_of_the_same_entry():
    """同じ関心を /chat と別の保存が同時に観測したら、n と mean×n を足し合わせる（片方が消えない）。"""
    from app.usecases.records.state_merge import rebase_preferences

    def prefs(mean: float, n: float, **flags) -> dict:
        return {
            "interests": {"water": {"mean": mean, "n": n, **flags}},
            "values": {},
            "learned": {},
            "prompted_avoid": [],
            "dismissed": [],
        }

    base = prefs(1.0, 1.0, status="inferred")
    mine = prefs(1.5, 2.0, status="confirmed")  # v=2 を観測
    latest = prefs(0.5, 2.0, status="inferred")  # v=0 を観測
    water = rebase_preferences(base, mine, latest)["interests"]["water"]
    assert water["n"] == 3.0
    assert water["mean"] == 1.0  # mean×n は 1 + (3-1) + (1-1) = 3、n=3
    assert water["status"] == "confirmed"  # 旗はこのターンが変えたほうを使う


def test_rebase_lets_a_direct_overwrite_win_over_a_concurrent_observation():
    from app.usecases.records.state_merge import rebase_preferences

    base = {"interests": {"a": {"mean": 2.0, "n": 3.0}}}
    mine = {"interests": {"a": {"mean": 0.5, "n": 3.0}}}  # n を変えずに mean を置き直した（「◯◯を中心に」の下げ）
    latest = {"interests": {"a": {"mean": 2.0, "n": 4.0}}}
    assert rebase_preferences(base, mine, latest)["interests"]["a"] == {"mean": 0.5, "n": 3.0}
