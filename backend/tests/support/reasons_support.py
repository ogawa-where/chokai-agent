"""test_reasons.py と、それを読む試験が共有する部品。"""

from dataclasses import replace
from datetime import date

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.core.assemble import Item
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.write.render_reason import reason_for
from tests.support.planning_fakes import NOW, fair, state

D = get_planning_data()


DAY = date(2026, 10, 18)


def render(lang="ja", *, cond=None, interests=None, start=2, pinned=False, mode="fair", **changes):
    st = state(DAY, **(cond or {}))
    st.interests = interests or {}
    # この会話で言った語句（理由文が引いてよいのは、ここにある語句だけ）
    st.said = [i.evidence for i in st.interests.values() if i.evidence]
    ctx = PlanContext.build(D, st, NOW, fair(DAY))
    base = replace(
        D.activities["ACT-0214"],
        primary_tag="water",
        secondary_tag=None,
        season_tags=(),
        indoor_outdoor="indoor",
        difficulty=2,
        weather=3,
        band=1,
        access_modes=(),
        raw={},
    )
    a = replace(base, **changes)
    return reason_for(Item(act=a, start=start, span=1, pinned=pinned), ctx, mode, lang=lang)
