"""聞き返しの文を問いの書き手（question_writer）で仕上げる。
"""
from __future__ import annotations

from datetime import datetime

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.planning.dates import JST
from app.usecases.planning.engine import build_plan, plan
from app.usecases.planning.turn_args import PlanTurn
from app.usecases.question_writer import write_question


async def finalize_turn_question(payload: PlanPayload, turn: PlanTurn, settings: Settings | None) -> PlanPayload:
    now = turn.now or datetime.now(JST)
    async def replan(state):
        if turn.weather is not None:
            return plan(state, now, turn.weather, data=get_planning_data(settings), lang=turn.lang)
        return await build_plan(state, now=now, settings=settings, lang=turn.lang)
    return await write_question(payload, settings, turn.lang, replan)
