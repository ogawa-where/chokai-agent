"""test_values_flow.py と、それを読む試験が共有する部品。"""

import asyncio
from datetime import date, datetime

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.planning_fakes import fair

D = get_planning_data()


DAY = date(2026, 10, 27)


NOW = datetime(2026, 10, 26, 8, tzinfo=JST)


def chat(text="鳥海山に行きたい", shown=None, lang="ja", args=None, **kwargs):
    turn = PlanTurn(
        user_text=text,
        plan_payload=shown,
        now=NOW,
        weather=fair(DAY),
        intake_questions=True,
        offer_options=True,
        lang=lang,
        **kwargs,
    )
    return asyncio.run(run_plan_day(args or PlanDayArgs(), turn))
