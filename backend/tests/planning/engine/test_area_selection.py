from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanState
from app.usecases.planning.apply.preferences import ActionError, apply_action
from app.usecases.planning.read.area_mentions import area_mentions
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import NOW, fair, state

D = get_planning_data()
DAY = date(2026, 10, 18)


def apply(st, values):
    return apply_action(
        st,
        PlanAction(kind="set_conditions", items=[{"key": "areas", "value": values}]),
        today=DAY,
        data=D,
        current_area=None,
        current_slots={},
    ).state


def test_area_condition_roundtrip_and_validation():
    assert "areas" not in PlanState().model_dump()["conditions"]
    st = apply(PlanState(), ["yuza", "nikaho_north", "yuza"])
    assert st.conditions.areas.value == ["yuza", "nikaho_north"]
    assert st.conditions.areas.status == "confirmed"
    assert "areas" not in apply(st, []).model_dump()["conditions"]
    with pytest.raises(ActionError):
        apply(st, ["invalid"])


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("cleared", [False, True])
def test_unspecified_areas_are_omitted_from_payload(lang, cleared):
    st = state(DAY)
    if cleared:
        st = apply(apply(st, ["yuza"]), [])
    p = plan(st, NOW, fair(DAY), data=D, lang=lang)
    dumped = p.model_dump()
    assert "areas" not in dumped
    assert "areas" not in dumped["plan_state"]["conditions"]
    assert not any(d.key == "areas" for d in p.decisions)


@pytest.mark.parametrize(
    "text,ids",
    [
        ("にかほと遊佐で", ["kisakata_nakajimadai", "nikaho_north", "yuza"]),
        ("象潟あたり", ["kisakata_nakajimadai"]),
        ("遊佐エリアだけ", ["yuza"]),
        ("Nikaho and Yuza", ["kisakata_nakajimadai", "nikaho_north", "yuza"]),
    ],
)
def test_multiple_area_mentions(text, ids):
    assert set(area_mentions(text, D)) == set(ids)


@pytest.mark.parametrize("ids", [["yuza"], ["nikaho_north", "yuza"]])
def test_plan_stays_in_selected_areas(ids):
    st = apply(state(DAY), ids)
    p = plan(st, NOW, fair(DAY), data=D)
    assert p.status == "ok"
    acts = [s for s in p.slots if s.kind == "activity"]
    assert acts
    assert all(D.site_of(D.activities[s.activity_id]).area in ids for s in acts)
    if not any(s.slot == "afternoon" for s in acts):
        assert any(d.key == "areas" for d in p.decisions)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_selected_area_reports_unfilled_afternoon(lang):
    st = apply(state(DAY), ["honjo_yurihara"])
    p = plan(st, NOW, fair(DAY), data=D, lang=lang)
    assert p.status == "ok"
    assert not any(s.slot == "afternoon" and s.kind == "activity" for s in p.slots)
    note = next(d.text for d in p.decisions if d.key == "areas")
    assert ("午後は空き" if lang == "ja" else "afternoon left open") in note


@pytest.mark.parametrize(
    "text,ids",
    [
        ("にかほで半日", ["kisakata_nakajimadai", "nikaho_north"]),
        ("にかほ市で半日", ["kisakata_nakajimadai", "nikaho_north"]),
        ("由利本荘市で半日", ["honjo_yurihara", "yashima_haraigawa"]),
        ("由利本荘で半日", ["honjo_yurihara", "yashima_haraigawa"]),
        ("酒田市で半日", ["sakata_yunodai"]),
        ("酒田で半日", ["sakata_yunodai"]),
        ("遊佐町で半日", ["yuza"]),
        ("酒田市と飛島", ["sakata_yunodai", "tobishima"]),
        ("にかほから遊佐町へ", ["yuza"]),
        ("にかほ市以外で", []),
        ("仁賀保と金浦で", ["nikaho_north"]),
        ("鉾立で半日", ["hokodate_blueline"]),
    ],
)
def test_municipality_area_selection(text, ids):
    assert set(area_mentions(text, D)) == set(ids)


@pytest.mark.parametrize(
    "text,ids",
    [
        ("にかほで半日", ["kisakata_nakajimadai", "nikaho_north"]),
        ("由利本荘市で半日", ["honjo_yurihara", "yashima_haraigawa"]),
        ("酒田市で半日", ["sakata_yunodai"]),
        ("遊佐町で半日", ["yuza"]),
    ],
)
def test_municipality_applies_all_local_areas(text, ids):
    from app.usecases.planning.apply.apply_args import apply_args
    from app.usecases.planning.core.turn_args import PlanDayArgs

    applied = apply_args(PlanDayArgs(), state(DAY), text, DAY, D)
    assert set(applied.state.conditions.areas.value) == set(ids)
    p = plan(applied.state, NOW, fair(DAY), data=D)
    assert p.status == "ok"
    assert all(D.site_of(D.activities[s.activity_id]).area in ids for s in p.slots if s.kind == "activity")
