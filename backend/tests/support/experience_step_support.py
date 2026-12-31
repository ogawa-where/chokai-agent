"""test_experience_step.py と、それを読む試験が共有する部品。"""

from datetime import date, datetime

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Interest, PlanState
from app.usecases.planning.apply.preferences import push_history
from app.usecases.planning.core.dates import JST
from app.usecases.planning.write.experience import decide
from tests.support.planning_fakes import state

D = get_planning_data()


NOW = datetime(2026, 10, 24, 20, tzinfo=JST)


DAY = date(2026, 10, 25)


def liked(*tags):
    st = state(DAY)
    st.interests = {t: Interest(mean=2, n=1, status="confirmed") for t in tags}
    return st


def decision(st=None, area=None, lang="ja"):
    return decide(st or state(DAY), NOW, None, D, lang, area=area, place_label=None)


def run_sync_payload():
    from app.schemas.plan import PlanPayload

    st = PlanState()
    d = decision()
    push_history(st, "experience", "ask", None, ",".join(d.option_ids))
    st.asked = ["experience", "interest"]
    return PlanPayload(status="need_experience", question=d.question, plan_state=st), st
