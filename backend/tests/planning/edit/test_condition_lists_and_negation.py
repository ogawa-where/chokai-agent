"""列挙・否定・維持理由。"""

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanPayload
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.write.change_notes import join_en, logistics_note
from app.usecases.planning.write.condition_text import SHEET_KEYS, condition_reply_text
from tests.support.planning_fakes import NOW, state


@pytest.mark.parametrize(
    "items,expected", [([], ""), (["A"], "A"), (["A", "B"], "A and B"), (["A", "B", "C"], "A, B and C")]
)
def test_join_en(items, expected):
    assert join_en(iter(items)) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("体力はしっかりじゃなくて普通で", "normal"),
        ("しっかりではなく普通", "normal"),
        ("しっかりじゃない、ふつう", "normal"),
        ("not active, normal", "normal"),
        ("not active but normal", "normal"),
        ("normal, not active", "normal"),
        ("normal rather than active", "normal"),
        ("normal instead of active", "normal"),
        ("no active, easy", "easy"),
        ("体力は普通でなくゆったり", "easy"),
        ("ゆったりじゃなくて", None),
        ("not active", None),
        ("体力はしっかりではない", None),
        ("普通ではなくしっかり", "hard"),
        ("not normal, active", "hard"),
        ("active, not normal", "hard"),
        ("体力はゆったりで", "easy"),
        ("normal instead of active, easy", "easy"),
        ("体力は普通、最後はしっかりで", "hard"),
    ],
)
@pytest.mark.parametrize("model_value", [False, True])
def test_effort_negation(text, expected, model_value):
    args = PlanDayArgs(effort={"value": "hard", "evidence": text}) if model_value else PlanDayArgs()
    before = state(NOW.date(), effort="normal")
    out = apply_args(args, before, text, NOW.date(), get_planning_data())
    assert out.state.conditions.effort.value == (expected or "normal")


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("key", sorted(SHEET_KEYS))
def test_kept_condition_check(key, lang):
    before = PlanPayload(status="ok", plan_state=state(NOW.date()))
    after = before.model_copy(deep=True)
    reply = condition_reply_text(after, before, lang, keys=[key])
    assert ("そのまま" if lang == "ja" else "kept") in reply
    labels = {
        "effort": ("体力", "activity level"),
        "party_size": ("定員や参加の条件", "capacity and participation rules"),
        "youngest": ("年齢の条件", "age rules"),
        "has_75plus": ("75歳以上", "older adults"),
        "wheelchair": ("車椅子", "wheelchair"),
        "pets": ("ペット", "pet rules"),
        "has_car": ("車の有無", "car setting"),
        "visit_date": ("営業・開催", "open or running"),
        "start_time": ("新しい時間", "new times"),
        "end_time": ("新しい時間", "new times"),
        "origin": ("出発地を変えても", "new start"),
        "destination": ("到着地を変えても", "new finish"),
        "return_trip": ("到着地を変えても", "new finish"),
        "destination_same": ("到着地を変えても", "new finish"),
        "interest": ("関心", "interests"),
    }
    assert labels[key][lang == "en"] in reply


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("count", [2, 3])
def test_logistics_time_list(lang, count):
    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import fair

    before = plan(state(NOW.date()), NOW, fair(NOW.date()))
    after = before.model_copy(deep=True)
    activity = next(s for s in after.slots if s.activity_id)
    after.slots = [
        activity.model_copy(update={"activity_id": aid, "start": f"{9 + i}:35"})
        for i, aid in enumerate(list(get_planning_data().activities)[:count])
    ]
    before.slots = [s.model_copy(update={"start": "8:00"}) for s in after.slots]
    note = logistics_note(before, after, [], get_planning_data(), lang)
    if lang == "en":
        assert " and " in note and ", and " not in note
        assert note.count(" at ") == count
    else:
        assert "、" in note and " and " not in note


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_kept_multiple_conditions(lang):
    from app.usecases.planning.write.condition_text import kept_condition_reason

    payload = PlanPayload(status="ok", plan_state=state(NOW.date(), effort="hard", party_size=3))
    reply = kept_condition_reason(payload, ["party_size", "effort", "pets"], lang)
    for phrase in (
        ["人数を3人にしても", "定員や参加の条件", "体力を「しっかり」にしても", "プランはそのままにしました"]
        if lang == "ja"
        else ["Even with 3 people", "capacity", "Active", "So I kept the plan"]
    ):
        assert phrase in reply
    assert ("ペット" if lang == "ja" else "pet access") not in reply


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_logistics_unchanged_reason(lang):
    payload = PlanPayload(status="ok", plan_state=state(NOW.date()))
    note = logistics_note(payload, payload, ["start_time"], get_planning_data(), lang)
    assert ("行程も時刻もそのままです" if lang == "ja" else "The itinerary and times stay the same") in note


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_typed_kept_reason_uses_updated_effort(lang):
    from app.usecases.planning.write.answer_text import kept_reason

    payload = PlanPayload(status="ok", plan_state=state(NOW.date(), effort="hard"))
    if lang == "ja":
        text = "体力の目安を「しっかり」にしました"
        payload.change_note = text + "（この日の地域の候補では、プランは変わりませんでした）"
    else:
        text = 'Activity level set to "Active"'
        payload.change_note = text + " (The plan did not change)"
    reply = kept_reason(text, payload, lang)
    assert (
        "歩きごたえのある組み合わせは見つかりませんでした" if lang == "ja" else "no more demanding combination"
    ) in reply
    assert ("しっかり" if lang == "ja" else "Active") in reply


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("count", [2, 3])
def test_diff_callers_share_list_join(lang, count):
    from types import SimpleNamespace

    from app.usecases.planning.run.engine import plan
    from app.usecases.planning.write.change_notes import diff_note, slot_diff_note
    from tests.support.planning_fakes import fair

    data = get_planning_data()
    activities = list(data.activities.values())[:count]
    items = [SimpleNamespace(act=a, begin=540 + i * 60, start=0, order=i) for i, a in enumerate(activities)]
    res = SimpleNamespace(plan=SimpleNamespace(items=items))
    note = slot_diff_note({}, res, data, lang)
    before = plan(state(NOW.date()), NOW, fair(NOW.date()), lang=lang)
    after = before.model_copy(deep=True)
    template = next(s for s in after.slots if s.activity_id)
    before.slots = []
    after.slots = [
        template.model_copy(update={"activity_id": a.id, "title": a.name(lang), "slot": "morning"}) for a in activities
    ]
    for result in (note, diff_note(before, after, lang)):
        names = ['"' + a.name(lang) + '"' for a in activities]
        expected = (
            (names[0] + " and " + names[1] if count == 2 else names[0] + ", " + names[1] + " and " + names[2])
            if lang == "en"
            else "、".join("「" + a.name(lang) + "」" for a in activities)
        )
        assert expected in result
        assert ", and " not in result


@pytest.mark.parametrize(
    "text,expected",
    [
        ("体力はしっかりじゃなくて普通で", "normal"),
        ("しっかりではなく普通", "normal"),
        ("しっかりじゃない、ふつう", "normal"),
        ("体力はゆったりじゃなくて", None),
        ("体力はしっかりめじゃなくて", None),
        ("体力は普通で、楽しい場所がいい", "normal"),
        ("楽しい場所で、体力は普通", "normal"),
        ("体力は無理なく普通", "normal"),
        ("普通の観光がしたい", None),
        ("not active, normal", "normal"),
        ("not active but normal", "normal"),
        ("normal, not too active", "normal"),
        ("I am not sure, a normal day", None),
        ("Change the activity level to Active", "hard"),
        ("体力をしっかりに", "hard"),
    ],
)
def test_named_effort_negation_review(text, expected):
    from app.usecases.planning.read.preference_mentions import named_effort

    assert named_effort(text) == expected


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_logistics_note_says_when_lunch_drops(lang):
    """時間を縮めてお昼の枠だけが消えたとき、「行程も時刻もそのまま」と言わない。"""
    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import fair

    before = plan(state(NOW.date()), NOW, fair(NOW.date()))
    activity = next(s for s in before.slots if s.activity_id)
    lunch = activity.model_copy(update={"activity_id": None, "kind": "lunch", "lunch": "dummy", "title": "お昼の店"})
    before.slots = [activity, lunch]
    after = before.model_copy(deep=True)
    after.slots = [activity]
    note = logistics_note(before, after, ["end_time"], get_planning_data(), lang)
    assert ("そのまま" if lang == "ja" else "stay the same") not in note
    assert ("お昼のお昼の店は" if lang == "ja" else "お昼の店 (lunch) no longer fits") in note
