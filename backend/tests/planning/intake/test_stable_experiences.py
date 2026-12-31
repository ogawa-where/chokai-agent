"""移動・時刻の変更では体験を増やさない。"""

import json
from pathlib import Path

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanState
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.condition_text import condition_request_text
from tests.support.planning_fakes import NOW, fair, rain


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_545_stable(lang):
    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    before = plan(st, NOW, rain(st.conditions.visit_date.value), lang=lang)
    action = PlanAction(
        kind="set_conditions", items=[{"key": "origin", "value": "ORG-0006"}, {"key": "return_trip", "value": False}]
    )
    after = plan(before.plan_state, NOW, rain(before.date), action, lang=lang)
    assert before.status == after.status == "ok"
    assert {s.activity_id for s in before.slots if s.activity_id} == {
        s.activity_id for s in after.slots if s.activity_id
    }
    assert ("出発地を" if lang == "ja" else "start") in after.change_note
    assert "替えました" not in after.change_note
    assert after.plan_state.day.keep_only is None


@pytest.mark.parametrize("lang,expected", [("ja", "出発地を「道の駅おおうち"), ("en", "Rebuild starting from")])
def test_request(lang, expected):
    st = PlanState()
    action = PlanAction(
        kind="set_conditions", items=[{"key": "origin", "value": "ORG-0006"}, {"key": "return_trip", "value": False}]
    )
    text = condition_request_text(action.items, st, get_planning_data(), lang)
    assert text.startswith(expected)
    assert ("到着地は決めずに" if lang == "ja" else "with no set finish point") in text


from datetime import date

from app.usecases.planning.write.change_notes import classified_diff, logistics_only
from tests.support.planning_fakes import state


@pytest.mark.parametrize("key", ["origin", "destination", "start_time", "end_time"])
def test_logistics_only(key):
    from app.usecases.planning.core.origin import resolve_place

    before = state(date(2026, 10, 30))
    after = before.model_copy(deep=True)
    if key in ("origin", "destination"):
        setattr(after, key, resolve_place("ORG-0006", get_planning_data()))
    else:
        getattr(after.conditions, key).value = 600
    after.asked.append("start_time")
    assert logistics_only(before, after)
    after.conditions.party_size.value = 3
    assert not logistics_only(before, after)


@pytest.mark.parametrize(
    "old,new,word",
    [
        ({"morning": ["A"]}, {"morning": ["A", "B"]}, "入れました"),
        ({"morning": ["A", "B"]}, {"morning": ["A"]}, "外しました"),
        ({"morning": ["A"]}, {"morning": ["B"]}, "替えました"),
        ({"morning": ["A"]}, {"afternoon": ["A"]}, "調整しました"),
    ],
)
def test_diff_classification(old, new, word):
    assert word in classified_diff(old, new)


@pytest.mark.parametrize(
    "kind,key,value",
    [
        ("set_condition", "start_time", 540),
        ("set_conditions", "end_time", 1000),
    ],
)
def test_logistics_window_does_not_add(kind, key, value):
    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    w = rain(st.conditions.visit_date.value)
    before = plan(st, NOW, w)
    action = (
        PlanAction(kind=kind, key=key, value=value)
        if kind == "set_condition"
        else PlanAction(kind=kind, items=[{"key": key, "value": value}])
    )
    after = plan(before.plan_state, NOW, w, action)
    assert {s.activity_id for s in before.slots if s.activity_id} == {
        s.activity_id for s in after.slots if s.activity_id
    }


def test_545_blank_rebuild_adds_but_stable_does_not():
    from app.usecases.planning.apply.preferences import apply_action

    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    w = rain(st.conditions.visit_date.value)
    before = plan(st, NOW, w)
    action = PlanAction(
        kind="set_conditions",
        items=[
            {"key": "origin", "value": "ORG-0006"},
            {"key": "return_trip", "value": False},
            {"key": "start_time", "value": 540},
        ],
    )
    blank = apply_action(
        before.plan_state,
        action,
        today=NOW.date(),
        data=get_planning_data(),
        current_area=before.area.id,
        current_slots={},
    ).state
    rebuilt = plan(blank, NOW, w)
    assert len([s for s in rebuilt.slots if s.activity_id]) > len([s for s in before.slots if s.activity_id])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,text,value", [("start_text", "出発を9時にして", "9時"), ("end_text", "終わりを17時にして", "17時")]
)
async def test_chat_time_only_preserves_stops(field, text, value):
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day

    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    w = rain(st.conditions.visit_date.value)
    before = plan(st, NOW, w)
    turn = PlanTurn(plan_payload=before, user_text=text, now=NOW, weather=w, lang="ja")
    after = await run_plan_day(PlanDayArgs(**{field: value}), turn)
    assert {s.activity_id for s in before.slots if s.activity_id} == {
        s.activity_id for s in after.slots if s.activity_id
    }
    assert "替えました" not in after.change_note
    assert after.plan_state.day.keep_only is None


@pytest.mark.parametrize("op,value", [("set_start", "9時"), ("set_end", "17時")])
def test_edit_time_only_preserves_stops(op, value):
    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.planning.read.edit_request import PlanEditOp
    from app.usecases.planning.run.plan_edit import run_plan_edit

    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    w = rain(st.conditions.visit_date.value)
    before = plan(st, NOW, w)
    after = run_plan_edit([PlanEditOp(op=op, time=value)], PlanTurn(plan_payload=before, now=NOW, weather=w, lang="ja"))
    assert {s.activity_id for s in before.slots if s.activity_id} == {
        s.activity_id for s in after.slots if s.activity_id
    }
    assert "替えました" not in after.change_note


def test_return_permission_does_not_add():
    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.planning.run.plan_edit import run_plan_edit

    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    w = rain(st.conditions.visit_date.value)
    before = plan(st, NOW, w)
    after = run_plan_edit(
        [], PlanTurn(plan_payload=before, user_text="帰りが遅くなってもいい", now=NOW, weather=w, lang="ja")
    )
    assert {s.activity_id for s in before.slots if s.activity_id} == {
        s.activity_id for s in after.slots if s.activity_id
    }
    assert after.addon_offer
    assert after.question is None


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize(
    "mode,word", [("add", "入れました"), ("remove", "外しました"), ("replace", "替えました"), ("time", "時刻")]
)
def test_diff_entry_points(lang, mode, word):
    from types import SimpleNamespace

    from app.usecases.planning.core.assemble import Item
    from app.usecases.planning.core.verify import assemble_day
    from app.usecases.planning.write.change_notes import diff_note, slot_diff_note

    st = state(date(2026, 10, 30))
    before = plan(st, NOW, fair(st.conditions.visit_date.value), lang=lang)
    after = before.model_copy(deep=True)
    rows = [s for s in before.slots if s.activity_id]
    extra_id = next(a for a in get_planning_data().activities if a not in {s.activity_id for s in rows})
    extra = rows[0].model_copy(
        update={"activity_id": extra_id, "title": get_planning_data().activities[extra_id].name(lang)}
    )
    if mode == "add":
        after.slots.append(extra)
    elif mode == "remove":
        after.slots.remove(next(s for s in after.slots if s.activity_id))
    elif mode == "replace":
        after.slots[after.slots.index(next(s for s in after.slots if s.activity_id))] = extra
    else:
        next(s for s in after.slots if s.activity_id).start = "10:01"
    result = diff_note(before, after, lang)
    expected = (
        word if lang == "ja" else {"add": "Added", "remove": "Removed", "replace": "Replaced", "time": "times"}[mode]
    )
    assert expected in result
    if mode != "time":
        old = {s.slot + "#" + str(i): s.activity_id for i, s in enumerate(before.slots) if s.activity_id}
        items = [
            Item(
                {"morning": 0, "lunch": 1, "afternoon": 2}[s.slot], 1, act=get_planning_data().activities[s.activity_id]
            )
            for s in after.slots
            if s.activity_id
        ]
        note = slot_diff_note(old, SimpleNamespace(plan=SimpleNamespace(items=items)), get_planning_data(), lang)
        assert expected in note


def test_shorter_window_explains_removed_stop():
    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    w = rain(st.conditions.visit_date.value)
    before = plan(st, NOW, w)
    after = plan(before.plan_state, NOW, w, PlanAction(kind="set_condition", key="end_time", value=720))
    old = {s.activity_id for s in before.slots if s.activity_id}
    new = {s.activity_id for s in after.slots if s.activity_id}
    assert len(old - new) == 1 and new < old
    assert "入らないので外しました" in after.change_note
    assert "替えました" not in after.change_note


def test_day_shape_keep_only_is_transient_in_dump():
    from app.schemas.plan import DayShape

    assert "keep_only" not in DayShape().model_dump()
    assert DayShape(keep_only=["ACT-0106"]).model_dump()["keep_only"] == ["ACT-0106"]


def test_shorter_window_keeps_fitting_part_of_previous_include():
    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    w = rain(st.conditions.visit_date.value)
    before = plan(st, NOW, w)
    old = {s.activity_id for s in before.slots if s.activity_id}
    before.plan_state.day.include = dict.fromkeys(
        (s.activity_id for s in before.slots if s.activity_id), "any"
    )  # 枠の並び順（set だと seed で入れ物の順が変わる）
    after = plan(before.plan_state, NOW, w, PlanAction(kind="set_condition", key="end_time", value=720))
    assert after.status == "ok"
    new = {s.activity_id for s in after.slots if s.activity_id}
    assert len(old - new) == 1 and new < old
    assert "入らないので外しました" in after.change_note


@pytest.mark.parametrize("kind", ["set_condition", "set_conditions"])
@pytest.mark.parametrize(
    "key,value",
    [
        ("origin", "ORG-0006"),
        ("destination", "ORG-0006"),
        ("destination_same", True),
        ("return_trip", False),
        ("start_time", 540),
        ("end_time", 1000),
    ],
)
def test_all_logistics_actions_restrict_candidates(kind, key, value):
    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    w = rain(st.conditions.visit_date.value)
    before = plan(st, NOW, w)
    action = (
        PlanAction(kind=kind, key=key, value=value)
        if kind == "set_condition"
        else PlanAction(kind=kind, items=[{"key": key, "value": value}])
    )
    after = plan(before.plan_state, NOW, w, action)
    assert before.status == after.status == "ok"
    assert {s.activity_id for s in before.slots if s.activity_id} == {
        s.activity_id for s in after.slots if s.activity_id
    }
    assert "替えました" not in after.change_note
    assert "keep_only" not in after.plan_state.day.model_dump()


@pytest.mark.parametrize("kind", ["set_condition", "set_conditions"])
@pytest.mark.parametrize("key", ["return_trip", "destination_same"])
def test_finish_back_at_start_matches_requested_label(kind, key):
    from app.usecases.planning.core.origin import resolve_place

    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    st.destination = resolve_place("ORG-0006", get_planning_data())
    st.origin.return_trip = False
    w = rain(st.conditions.visit_date.value)
    before = plan(st, NOW, w)
    action = (
        PlanAction(kind=kind, key=key, value=True)
        if kind == "set_condition"
        else PlanAction(kind=kind, items=[{"key": key, "value": True}])
    )
    after = plan(before.plan_state, NOW, w, action)
    assert after.plan_state.destination is None
    assert after.plan_state.origin.return_trip is True
    assert after.return_leg.label == after.departure.label


# 早期返却・到着地・時間短縮の回帰を防ぐ。
def _shown_545():
    st = PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )
    st.conditions.start_time.value = 560
    w = rain(st.conditions.visit_date.value)
    return plan(st, NOW, w), w


@pytest.mark.asyncio
async def test_start_past_clears_keep_only():
    from datetime import datetime

    from app.usecases.planning.core.dates import JST
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day

    before, w = _shown_545()
    now = datetime.combine(before.date, datetime.min.time(), JST).replace(hour=10, minute=30)
    after = await run_plan_day(
        PlanDayArgs(start_text="9時"),
        PlanTurn(plan_payload=before, user_text="出発を9時にして", now=now, weather=w, lang="ja"),
    )
    assert after.status == "ok" and after.slots  # プランが出ているあいだは、聞き返しでプランを消さない
    assert after.question.key == "start_past"
    assert after.plan_state.day.keep_only is None
    assert "keep_only" not in after.plan_state.day.model_dump()


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["帰りは象潟駅まで", "帰りは道の駅鳥海まで"])
async def test_chat_destination_preserves_stops(text, monkeypatch):
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day

    before, w = _shown_545()
    from app.schemas.plan import AddonOffer

    offer = AddonOffer(
        activity_id="ACT-1002",
        sentence="寄り道",
        action=PlanAction(kind="set_condition", key="addon", value="ACT-1002"),
        spare_minutes=90,
    )

    # エンジンが返した提案を専用分岐が消さないことも確かめる。
    def with_offer(*args, **kwargs):
        payload = plan(*args, **kwargs)
        payload.addon_offer = offer
        return payload

    for module in ("run.shown_plan_stages", "run.plan_build_stages"):
        monkeypatch.setattr(f"app.usecases.planning.{module}.plan", with_offer)
    after = await run_plan_day(
        PlanDayArgs(), PlanTurn(plan_payload=before, user_text=text, now=NOW, weather=w, lang="ja")
    )
    assert after.status == "ok"
    assert {s.activity_id for s in after.slots if s.activity_id} == {
        s.activity_id for s in before.slots if s.activity_id
    }
    assert "到着地を" in after.change_note
    assert "行程" in after.change_note or "行き先" in after.change_note
    assert after.addon_offer == offer
    assert after.plan_state.day.keep_only is None


@pytest.mark.parametrize("end", [780, 810, 840, 900])
@pytest.mark.parametrize("pinned", [False, True])
def test_shortened_include_keeps_fitting_subset(end, pinned):
    before, w = _shown_545()
    old = {s.activity_id for s in before.slots if s.activity_id}
    before.plan_state.day.include = dict.fromkeys(
        (s.activity_id for s in before.slots if s.activity_id), "any"
    )  # 枠の並び順（set だと seed で入れ物の順が変わる）
    if pinned:
        before.plan_state.pinned = {s.slot: s.activity_id for s in before.slots if s.activity_id}
    after = plan(before.plan_state, NOW, w, PlanAction(kind="set_condition", key="end_time", value=end))
    assert after.status == "ok"
    new = {s.activity_id for s in after.slots if s.activity_id}
    assert new and new < old
    assert "入らないので外しました" in after.change_note
    assert set(after.plan_state.pinned.values()) <= new
