"""Returning users confirm persisted values through plain engine calls."""

import pytest

from app.schemas.plan import VALUE_IDS, Interest, PlanState
from app.usecases.planning.apply.preferences import observe_value
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import D, fair
from tests.support.values_flow_chat import DAY, NOW


def returning():
    return PlanState(
        intake=True,
        asked=["voi"],
        values={
            "view": Interest(mean=2, n=3, status="confirmed"),
            "rest": Interest(mean=2, n=2, status="confirmed"),
        },
    )


def ask(st, lang="ja"):
    return plan(st, NOW, fair(DAY), data=D, lang=lang)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_returning_values_are_unselected(lang):
    st = returning()
    before = st.model_dump()
    p = ask(st, lang)
    assert st.model_dump() == before
    q = p.question
    assert q.key == "values"
    assert "values_confirm" not in p.plan_state.asked
    assert [o.value_id for o in q.options[:-1]] == list(VALUE_IDS)
    assert q.options[-1].action.value == "omakase"
    assert p.plan_state.chosen_values == []
    assert p.plan_state.values == st.values
    assert "前回" not in q.text and "Last time" not in q.text
    cards = plan(p.plan_state, NOW, fair(DAY), q.options[0].action, data=D, lang=lang)
    assert cards.plan_state.chosen_values == ["view"]
