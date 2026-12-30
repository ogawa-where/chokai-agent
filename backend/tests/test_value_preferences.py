"""The second learned axis: observations, persistence, and score-only effects."""

from dataclasses import replace
from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import PlanAction, PlanState
from app.usecases.planning.apply.preferences import (
    ActionError,
    apply_action,
    apply_value_words,
    observe_value,
)
from app.usecases.planning.core import gates, scoring
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.state_merge import merge_state, split_state
from tests.planning_fakes import NOW, state

DAY = date(2026, 10, 18)


@pytest.fixture
def data():
    data = get_planning_data()
    tags = {a.id: {"rest": 2} if a.primary_tag == "onsen" else {"move": 2} for a in data.activities.values()}
    return replace(data, value_tags=tags)


def action(data, **kwargs):
    return apply_action(
        state(DAY), PlanAction(**kwargs), today=NOW.date(), data=data, current_area=None, current_slots={}
    ).state


def test_observe_formula_status_history():
    st = PlanState()
    observe_value(st, "rest", 2, 2, source="question")
    observe_value(st, "rest", -1, 1, "inferred", "pin")
    assert st.values["rest"].mean == 1
    assert st.values["rest"].n == 3
    assert st.values["rest"].status == "confirmed"
    assert st.history[-1].change == "v=-1 w=1 inferred"
    assert st.history[-1].reason == "pin"
    for _ in range(45):
        observe_value(st, "view", 100, 1)
    assert len(st.history) == 40 and st.values["view"].mean == 2
    assert st.history[-1].seq == 47


@pytest.mark.parametrize("value", ["", "rest,move,view", "unknown", "rest,rest"])
def test_invalid_choices(data, value):
    with pytest.raises(ActionError):
        action(data, kind="set_condition", key="values", value=value)


def test_choices_text_and_roundtrip(data):
    st = action(data, kind="set_condition", key="values", value="view,rest")
    assert st.chosen_values == ["view", "rest"]
    assert st.values["rest"].n == 2 and "values" in st.asked
    prefs, conv = split_state(st)
    assert "values" in prefs and "chosen_values" not in prefs
    assert "values" not in conv and conv["chosen_values"] == ["view", "rest"]
    assert merge_state(conv, prefs) == st
    apply_value_words(st, ["rest"], ["move"])
    assert st.values["rest"].n == 3 and st.values["move"].mean == -1
    for kind, value in [("set_condition", "omakase"), ("skip_question", None)]:
        st = action(data, kind=kind, key="values", **({"value": value} if value else {}))
        assert st.values == {} and st.chosen_values == [] and "values" in st.asked


@pytest.mark.parametrize(
    "kind,reason,expected",
    [
        ("pin", None, (2, 0.5, "inferred")),
        ("focus", None, (2, 0.5, "inferred")),
        ("remove", "not_interested", (-1, 1, "confirmed")),
        ("remove", "visited", None),
        ("remove", None, None),
    ],
)
def test_activity_signals(data, kind, reason, expected):
    aid = next(a.id for a in data.activities.values() if a.primary_tag == "onsen")
    kw = dict(kind=kind, activity_id=aid)
    if kind == "pin":
        kw["slot"] = "afternoon"
    if kind == "focus":
        kw = dict(kind="set_condition", key="focus", value=aid)
    if reason:
        kw["reason"] = reason
    st = action(data, **kw)
    if expected:
        i = st.values["rest"]
        assert (i.mean, i.n, i.status) == expected
    else:
        assert not st.values


def test_too_hard_only_observes_move(data):
    st = action(data, kind="remove", activity_id=next(iter(data.activities)), reason="too_hard")
    assert set(st.values) == {"move"} and st.values["move"].mean == -1


@pytest.mark.parametrize(
    "chip,positive,negative,text",
    [
        ("easier", "rest", "move", "もっとゆっくりしたい"),
        ("harder", "move", "rest", "しっかり歩きたい"),
    ],
)
def test_refine_and_pace(data, chip, positive, negative, text):
    from app.usecases.planning.apply.apply_args import apply_args
    from app.usecases.planning.core.turn_args import PlanDayArgs

    st = action(data, kind="chip", chip_id=chip)
    pace = apply_args(PlanDayArgs(), state(DAY), text, NOW.date(), data).state
    for s in (st, pace):
        assert s.values[positive].mean == 2 and s.values[negative].mean == -1
        assert all(h.reason == "refine" for h in s.history if h.kind == "value")
    assert not action(data, kind="set_condition", key="effort", value="easy").values


@pytest.mark.parametrize("day", [date(2026, 1, 15), DAY, date(2026, 7, 15)])
def test_scores_without_values_identical(data, day):
    ctx = PlanContext.build(data, state(day), NOW, None)
    assert len(data.activities) + len(data.skipped) == 76
    for act in data.activities.values():
        factors = scoring.base_score(act, ctx)
        expected = 0.40 * factors["interest"] + 0.27 * factors["season"] + 0.20 * factors["effort"] + 0.13 * 0.4
        assert factors["experience"] is None
        assert scoring.weighted(factors, 0.4) == expected


def test_rest_score_and_gates(data):
    st = state(DAY)
    before = PlanContext.build(data, st, NOW, None)
    observe_value(st, "rest", 2, 2)
    after = PlanContext.build(data, st, NOW, None)
    for act in data.activities.values():
        assert gates.evaluate(act, before, False) == gates.evaluate(act, after, False)
        if act.primary_tag == "onsen":
            assert scoring.experience_fit(act, after) == 1
            assert scoring.weighted(scoring.base_score(act, after), 0) > scoring.weighted(
                scoring.base_score(act, before), 0
            )


@pytest.mark.asyncio
async def test_onboarding_save_events(data, monkeypatch):
    from app.catalog import activity_store
    from app.usecases import accounts, conversations, saved_plans, snapshot_store, user_preferences

    monkeypatch.setattr(user_preferences, "get_planning_data", lambda: data)
    monkeypatch.setattr(activity_store, "get_planning_data", lambda: data)
    monkeypatch.setattr(saved_plans, "get_planning_data", lambda: data)
    repos = MemoryRepos()
    user = await repos.create_user("test-values", "Values", "ja")
    await user_preferences.set_onboarding_interests(repos, user.id, ["onsen"])
    st = merge_state(None, await repos.get_preferences(user.id))
    assert st.values["rest"].n == 0.5 and not st.history
    conv = await repos.create_conversation(user.id, "test")
    from app.usecases.planning.run.engine import plan

    payload = plan(state(DAY), NOW, None, data=data)
    aid = next(a.id for a in data.activities.values() if a.primary_tag == "onsen")
    next(s for s in payload.slots if s.kind == "activity").activity_id = aid
    observe_value(payload.plan_state, "rest", 2, 2, source="question")
    snap = await snapshot_store.save_snapshot(repos, user.id, conv.id, payload, "chat", None, None)
    await saved_plans.save(repos, user, conv.id, snap.id, NOW)
    saved_state = merge_state(None, await repos.get_preferences(user.id))
    count = sum(s.kind == "activity" and data.value_tags[s.activity_id].get("rest") == 2 for s in payload.slots)
    assert saved_state.values["rest"].n == 2 + 0.25 * count
    events = [e for e in await repos.list_events(user.id) if e.kind == "value_observed"]
    assert events[0].conversation_id is None
    assert events[0].data == {"value": "rest", "v": 2, "w": 0.5, "status": "inferred", "source": "onboarding"}
    question = next(e for e in events if e.data["source"] == "question")
    assert question.data == {
        "value": "rest",
        "v": 2,
        "w": 2,
        "status": "confirmed",
        "source": "question",
        "snapshot_id": snap.id,
    }
    assert any(e.data["source"] == "save" for e in events)
    await snapshot_store.save_snapshot(repos, user.id, conv.id, payload, "chat", None, None)
    assert (
        sum(e.kind == "value_observed" and e.data["source"] == "question" for e in await repos.list_events(user.id))
        == 1
    )
    # The repeated snapshot persists its state; save/unsave must not add another observation.
    previous = await repos.get_preferences(user.id)
    duplicate = await saved_plans.save(repos, user, conv.id, snap.id, NOW)
    assert duplicate.duplicate and await repos.get_preferences(user.id) == previous
    await saved_plans.delete(repos, user, duplicate.row.id, NOW)
    assert await repos.get_preferences(user.id) == previous


def test_optional_loaders(tmp_path, caplog):
    import json
    import shutil

    from app.catalog.activity_store import DataIntegrityError, load_planning_data
    from app.core.settings import get_settings

    dest = tmp_path / "data"
    shutil.copytree(get_settings().knowledge_data_dir, dest)
    for name in ("experience_tags.json", "narratives.json"):
        (dest / name).unlink(missing_ok=True)
    missing = load_planning_data(dest)
    assert not missing.value_tags and not missing.narratives
    assert "experience_tags.json" in caplog.text
    aid = next(iter(missing.activities))
    row = {"values": {"rest": 2}, "why": {"rest": "quote"}, "lines": {"ja": "ひと息。"}}
    tags = {"dimensions": {"rest": {"ja": "のんびり"}}, "activities": {aid: row}}
    (dest / "experience_tags.json").write_text(json.dumps(tags))
    (dest / "narratives.json").write_text(json.dumps({"narratives": {"NAR-test": {"phrases": {aid: {"ja": "句"}}}}}))
    loaded = load_planning_data(dest)
    assert loaded.value_tags[aid]["rest"] == 2 and loaded.value_tags[aid]["view"] == 0
    assert loaded.value_why[aid] == row["why"] and loaded.experience_lines[aid] == row["lines"]
    assert loaded.value_labels == tags["dimensions"] and "NAR-test" in loaded.narratives
    for bad in (-1, 3, 1.5, True):
        row["values"]["rest"] = bad
        (dest / "experience_tags.json").write_text(json.dumps(tags))
        with pytest.raises(DataIntegrityError):
            load_planning_data(dest)
    row["values"]["rest"] = 2
    tags["activities"]["ACT-nonexistent"] = row
    (dest / "experience_tags.json").write_text(json.dumps(tags))
    with pytest.raises(DataIntegrityError):
        load_planning_data(dest)


def test_matching_value_cannot_unblock_activity(data):
    before = PlanContext.build(data, state(DAY), NOW, None)
    blocked = next(a for a in data.activities.values() if gates.evaluate(a, before, False).block)
    tagged = replace(data, value_tags={blocked.id: {"rest": 2}})
    st = state(DAY)
    observe_value(st, "rest", 2, 2)
    after = PlanContext.build(tagged, st, NOW, None)
    assert scoring.experience_fit(blocked, after) == 1
    assert gates.evaluate(blocked, after, False).block == gates.evaluate(blocked, before, False).block


@pytest.mark.asyncio
async def test_onboarding_threshold_is_data_derived(data, monkeypatch):
    from app.usecases import accounts, user_preferences

    activities = [a for a in data.activities.values() if a.primary_tag == "onsen"][:2]
    assert len(activities) == 2
    subset = replace(
        data, activities={a.id: a for a in activities}, value_tags={activities[0].id: {"view": 2, "learn": 1}}
    )
    monkeypatch.setattr(user_preferences, "get_planning_data", lambda: subset)
    repos = MemoryRepos()
    user = await repos.create_user("half-values", "Half", "ja")
    await user_preferences.set_onboarding_interests(repos, user.id, ["onsen", "mountain"])
    st = merge_state(None, await repos.get_preferences(user.id))
    assert set(st.values) == {"view"}  # Exactly half counts; tag=1 and empty categories do not.
    assert st.values["view"].status == "inferred" and st.values["view"].n == 0.5
