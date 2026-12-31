"""test_planning_edit_engine.py と、それを読む試験が共有する部品。"""

from datetime import date, datetime

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Origin
from app.usecases.planning.apply.preferences import observe
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import fair, state

D = get_planning_data()


DAY = date(2026, 10, 29)


NOW = datetime(2026, 10, 26, 10, tzinfo=JST)


NATURE = ["water", "wetland_forest", "mountain"]


def setup(start=780):
    st = state(DAY, party_size=3, start_time=start, has_car=True)
    observe(st, "onsen", 2.0, 1.0)
    o = next(o for o in D.origins if o.id == "ORG-0006")
    st.origin = Origin(kind="station", ref=o.id, label=o.label, lat=o.lat, lon=o.lon)
    return st


def run(st, lang="ja"):
    return plan(st, NOW, fair(DAY, now=NOW), lang=lang)


def context(st):
    return PlanContext.build(D, st, NOW, fair(DAY, now=NOW))
