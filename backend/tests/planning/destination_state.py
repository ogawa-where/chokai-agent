"""目的地のテスト用の、出発地つきの状態。"""

from datetime import date, datetime

from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.origin import resolve_place
from tests.support.planning_fakes import D, state

DAY = date(2026, 11, 5)


NOW = datetime(2026, 10, 27, 9, tzinfo=JST)


def ready():
    st = state(DAY, start_time=540)
    st.origin = resolve_place("ORG-0001", D)
    return st
