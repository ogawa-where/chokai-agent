"""Returning users confirm persisted values through plain engine calls."""

from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import VALUE_IDS, Interest, PlanState
from app.usecases.planning.apply.preferences import observe_value
from app.usecases.planning.core.dates import JST
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import fair

D = get_planning_data()
DAY = date(2026, 10, 27)
NOW = datetime(2026, 10, 26, 8, tzinfo=JST)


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
