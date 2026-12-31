"""複数条件の原子的な更新と関心の中立化。"""

import pytest
from pydantic import ValidationError

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Interest, PlanAction
from app.usecases.planning.apply.preferences import ActionError, apply_action
from tests.support.planning_fakes import NOW, state


def apply(st, action, lang="ja"):
    return apply_action(
        st, action, today=NOW.date(), data=get_planning_data(), current_area=None, current_slots={}, lang=lang
    )


def test_batch_applies_in_order_without_mutating_input():
    st = state(NOW.date())
    original = st.model_dump()
    action = PlanAction(
        kind="set_conditions", items=[{"key": "party_size", "value": 4}, {"key": "youngest", "value": "preschool"}]
    )
    result = apply(st, action)
    assert result.state.conditions.party_size.value == 4
    assert result.state.conditions.youngest.value == "preschool"
    assert result.change_note == "人数を4人にしました・同行者を「未就学の子ども」にしました"
    assert st.model_dump() == original
    assert action.storage_fields() == action.model_dump(mode="json", include={"kind", "items"})


def test_batch_failure_keeps_original_state():
    st = state(NOW.date())
    original = st.model_dump()
    with pytest.raises(ActionError):
        apply(
            st,
            PlanAction(
                kind="set_conditions", items=[{"key": "party_size", "value": 4}, {"key": "invalid", "value": True}]
            ),
        )
    assert st.model_dump() == original


@pytest.mark.parametrize(
    "items",
    [
        None,
        [],
        [{"key": "pets", "value": True}] * 9,
        [{"key": "x" * 41, "value": True}],
        [{"key": "interest", "value": "x" * 201}],
        [{"key": "pets", "value": None}],
        [{"key": "party_size", "value": float("inf")}],
        [{"key": "pets", "value": []}],
    ],
)
def test_invalid_batch_schema(items):
    with pytest.raises(ValidationError):
        PlanAction(kind="set_conditions", items=items)


@pytest.mark.parametrize("avoid", [False, True])
@pytest.mark.parametrize("lang", ["ja", "en"])
def test_interest_neutral_preserves_avoid_and_evidence(avoid, lang):
    st = state(NOW.date())
    st.interests["onsen"] = Interest(mean=2, n=3, status="inferred", avoid=avoid)
    result = apply(st, PlanAction(kind="set_condition", key="interest", value="onsen:neutral"), lang)
    assert result.state.interests["onsen"] == Interest(mean=0, n=3, status="confirmed", avoid=avoid)
    assert result.change_note == (
        "温泉・ひと休みの関心を元に戻しました" if lang == "ja" else "Reset the interest in hot springs & rest"
    )


def test_batch_interest_add_and_reset_have_one_note():
    result = apply(
        state(NOW.date()),
        PlanAction(
            kind="set_conditions",
            items=[{"key": "interest", "value": "onsen"}, {"key": "interest", "value": "onsen:neutral"}],
        ),
    )
    assert result.state.interests["onsen"].mean == 0
    assert result.change_note == "温泉・ひと休みを多めにしました・温泉・ひと休みの関心を元に戻しました"


def test_eight_items_are_accepted_and_single_interest_keeps_existing_behavior():
    st = state(NOW.date())
    batch = apply(st, PlanAction(kind="set_conditions", items=[{"key": "pets", "value": True}] * 8))
    assert batch.state.conditions.pets.value is True
    st.interests["onsen"] = Interest(mean=-1, n=1, avoid=True)
    result = apply(st, PlanAction(kind="set_condition", key="interest", value="onsen"))
    assert result.state.interests["onsen"] == Interest(mean=0.5, n=2, status="confirmed", avoid=True)
    assert result.change_note is None


def test_neutral_creates_confirmed_interest_and_rejects_unknown_tag():
    st = state(NOW.date())
    result = apply(st, PlanAction(kind="set_condition", key="interest", value="onsen:neutral"))
    assert result.state.interests["onsen"] == Interest(mean=0, n=0, status="confirmed")
    with pytest.raises(ActionError):
        apply(st, PlanAction(kind="set_condition", key="interest", value="unknown:neutral"))
