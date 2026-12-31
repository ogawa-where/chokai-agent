"""プランの編集の試験の共通の材料（表示中のプランを組み、文を読んで直す）。"""

from datetime import date, datetime

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_plan_edit
from tests.support.planning_fakes import fair, state

D = get_planning_data()
NOW = datetime(2026, 10, 26, 10, tzinfo=JST)
DAY = date(2026, 10, 29)


def shown_plan(lang, include=None, day=DAY, start=540):
    weather = fair(day, now=NOW)
    st = state(day, party_size=2, start_time=start, has_car=True)
    st.day.include = include or {"ACT-1001": "afternoon"}
    return plan(st, NOW, weather, lang=lang), weather


def turn_for(shown, weather, text, lang):
    return PlanTurn(plan_payload=shown.model_copy(deep=True), user_text=text, lang=lang, now=NOW, weather=weather)


def run(text, lang, shown=None, weather=None):
    if shown is None:
        shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    ops = ops_from_text(text, turn)
    result = run_plan_edit(ops, turn)
    return ops, result, turn


def acts(p):
    return [s.activity_id for s in p.slots if s.activity_id]
