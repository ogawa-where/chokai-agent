"""Companions use the existing once-per-conversation question flow."""

from datetime import timedelta

import pytest

from app.schemas.plan import PlanAction
from app.usecases.i18n import t
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.answer_text import plan_answer_text
from tests.support.planning_fakes import NOW, fair, state

DAY = NOW.date() + timedelta(days=2)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_party_first_once_and_plan_is_pure(lang):
    st = state(DAY)
    before = st.model_dump_json()
    p = plan(st, NOW, fair(DAY), lang=lang)
    assert p.status == "ok" and p.slots
    assert p.question.key == "party"
    assert p.question.text == t("question.party", lang)
    assert [o.label for o in p.question.options] == [
        t(f"question.party_{k}", lang) for k in ("solo", "two", "group", "children")
    ]
    assert p.plan_state.asked == ["party"]
    assert st.model_dump_json() == before
    assert plan(p.plan_state, NOW, fair(DAY), lang=lang).question.key != "party"


@pytest.mark.parametrize("key,value", [("party_size", 1), ("youngest", "none"), ("youngest", "preschool")])
@pytest.mark.parametrize("status", ["confirmed", "inferred", "unknown"])
def test_party_not_asked_when_either_condition_is_not_default(key, value, status):
    st = state(DAY, **{key: value})
    getattr(st.conditions, key).status = status
    p = plan(st, NOW, fair(DAY))
    assert p.question is None or p.question.key != "party"


@pytest.mark.parametrize("index,size", [(0, 1), (1, 2), (2, 3)])
def test_adult_options_confirm_both_conditions(index, size):
    first = plan(state(DAY), NOW, fair(DAY))
    action = PlanAction.model_validate_json(first.question.options[index].action.model_dump_json())
    assert action.kind == "set_conditions"
    p = plan(first.plan_state, NOW, fair(DAY), action)
    c = p.plan_state.conditions
    assert (c.party_size.value, c.party_size.status) == (size, "confirmed")
    assert (c.youngest.value, c.youngest.status) == ("none", "confirmed")
    assert p.question.key == "has_car"


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_children_asks_age_next_without_guessing(lang):
    first = plan(state(DAY), NOW, fair(DAY), lang=lang)
    p = plan(first.plan_state, NOW, fair(DAY), first.question.options[3].action, lang=lang)
    assert p.plan_state.conditions.party_size == first.plan_state.conditions.party_size
    assert p.plan_state.conditions.party_size.status == "default"
    assert p.plan_state.conditions.youngest == first.plan_state.conditions.youngest
    assert p.question.key == "youngest"
    assert p.question.text == t("question.youngest", lang)
    assert p.plan_state.asked == ["party", "party_children", "youngest"]
    for option, age in zip(p.question.options, ["preschool", "elementary_low", "elementary_high", "junior_high_plus"]):
        answered = plan(p.plan_state, NOW, fair(DAY), option.action, lang=lang)
        assert answered.plan_state.conditions.youngest.value == age
        assert answered.plan_state.conditions.youngest.status == "confirmed"
        assert answered.question.key == "party_size"
        counted = plan(answered.plan_state, NOW, fair(DAY), answered.question.options[1].action, lang=lang)
        assert counted.question.key == "has_car"


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            # State, codes and action values are protocol data, not displayed text.
            if key not in {"plan_state", "code", "action"}:
                yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("effort", ["easy", "hard"])
def test_rendered_strings_have_no_inference_marker(lang, effort):
    st = state(DAY, youngest="preschool", effort=effort, wheelchair=True)
    for key in ("party_size", "youngest", "effort", "wheelchair"):
        getattr(st.conditions, key).status = "inferred"
    p = plan(st, NOW, fair(DAY), lang=lang)
    texts = [*_strings(p.model_dump(mode="json")), plan_answer_text(p, lang=lang)]
    assert not any(term in text.lower() for text in texts for term in ("推定", "inferred", "estimated"))
    for key in ("easy", "hard", "child", "accessibility"):
        assert not any(term in t(f"fit.{key}_inferred", lang).lower() for term in ("推定", "inferred", "estimated"))
