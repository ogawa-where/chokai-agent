"""状態の分割と合成（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.3）。

嗜好（interests・「行ったことがある」の dismissed・prompted_avoid）は preferences に、残りは会話の snapshot に。
読み出しでは snapshot を土台に preferences を上書きする。
"""
from __future__ import annotations

from app.schemas.plan import Dismissed, Interest, PlanState
from app.usecases.state_merge import PREFERENCE_KEYS, merge_state, split_state


def _state() -> PlanState:
    s = PlanState(
        interests={"water": Interest(mean=1.5, n=2.0, status="confirmed")},
        dismissed=[Dismissed(id="a1", reason="visited"), Dismissed(id="a2", reason="not_interested"),
                   Dismissed(id="a3", reason="too_hard")],
        prompted_avoid=["snow"],
        excluded_areas=["yuza"],
        weather_mode="rain",
    )
    s.conditions.party_size.value = 4
    return s


def test_preference_keys():
    assert PREFERENCE_KEYS == ("interests", "values", "prompted_avoid", "learned")


def test_split_state_puts_preferences_and_visited_in_prefs():
    prefs, conv = split_state(_state())
    assert prefs["interests"] == {"water": {"mean": 1.5, "n": 2.0, "status": "confirmed", "avoid": False, "evidence": None}}
    assert prefs["dismissed"] == [{"id": "a1", "reason": "visited"}]
    assert prefs["prompted_avoid"] == ["snow"]
    assert set(prefs) == {"interests", "values", "dismissed", "prompted_avoid", "learned"}
    # 会話側：嗜好の項目は持たず、visited 以外の dismissed と条件などを持つ
    assert "interests" not in conv and "prompted_avoid" not in conv
    assert conv["dismissed"] == [{"id": "a2", "reason": "not_interested"}, {"id": "a3", "reason": "too_hard"}]
    assert conv["conditions"]["party_size"]["value"] == 4
    assert conv["excluded_areas"] == ["yuza"]
    assert conv["weather_mode"] == "rain"


def test_split_then_merge_round_trips():
    s = _state()
    prefs, conv = split_state(s)
    merged = merge_state(conv, prefs)
    assert merged.interests == s.interests
    assert merged.prompted_avoid == ["snow"]
    assert {d.id: d.reason for d in merged.dismissed} == {"a1": "visited", "a2": "not_interested",
                                                         "a3": "too_hard"}
    assert merged.conditions.party_size.value == 4
    assert merged.excluded_areas == ["yuza"]


def test_merge_prefs_interests_win_over_snapshot():
    snapshot = PlanState(
        interests={"water": Interest(mean=0.5, n=1.0, status="inferred"),
                   "mountain": Interest(mean=1.0, n=1.0, status="inferred")},
        prompted_avoid=["food"],
    ).model_dump(mode="json")
    prefs = {"interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False}},
             "dismissed": [], "prompted_avoid": ["snow"]}
    merged = merge_state(snapshot, prefs)
    # 会話Aで変わった嗜好が丸ごと効く（snapshot の古い写しは使わない）
    assert set(merged.interests) == {"onsen"}
    assert merged.prompted_avoid == ["snow"]


def test_merge_e5_overlay_confirmed_preference_beats_stale_snapshot():
    """E5 相当：preferences の water（confirmed・mean 2）が snapshot の water（mean 0.5）を上書きする。"""
    snapshot = PlanState(interests={"water": Interest(mean=0.5, n=1.0, status="inferred")}).model_dump(mode="json")
    prefs = {"interests": {"water": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False}}}
    merged = merge_state(snapshot, prefs)
    assert merged.interests["water"].mean == 2.0
    assert merged.interests["water"].status == "confirmed"


def test_merge_dismissed_keeps_snapshot_non_visited_and_prefs_visited():
    snapshot = PlanState(dismissed=[Dismissed(id="a1", reason="not_interested"),
                                    Dismissed(id="a2", reason="visited"),  # 古い写し：prefs が正
                                    Dismissed(id="a3", reason="too_hard")]).model_dump(mode="json")
    prefs = {"dismissed": [{"id": "a3", "reason": "visited"}, {"id": "a4", "reason": "visited"}]}
    merged = merge_state(snapshot, prefs)
    assert {d.id: d.reason for d in merged.dismissed} == {"a1": "not_interested", "a3": "visited",
                                                         "a4": "visited"}
    assert len(merged.dismissed) == 3


def test_merge_without_prefs_uses_snapshot():
    snapshot = PlanState(interests={"water": Interest(mean=0.5, n=1.0, status="inferred")},
                         weather_mode="fair").model_dump(mode="json")
    merged = merge_state(snapshot, None)
    assert merged.interests["water"].mean == 0.5
    assert merged.weather_mode == "fair"


def test_merge_both_none_is_default():
    assert merge_state(None, None) == PlanState()


def test_merge_only_prefs():
    prefs = {"interests": {"water": {"mean": 2.0, "n": 1.0, "status": "inferred", "avoid": False}},
             "dismissed": [{"id": "a1", "reason": "visited"}], "prompted_avoid": []}
    merged = merge_state(None, prefs)
    assert merged.interests["water"].mean == 2.0
    assert [d.id for d in merged.dismissed] == ["a1"]
    assert merged.conditions == PlanState().conditions
