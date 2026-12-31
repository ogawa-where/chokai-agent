"""プランの直しの試験の材料。本物の会話（大人2人・車・道の駅鳥海発の遊佐）で出たプランを表示中のプランにする"""

import json
from datetime import date, datetime
from pathlib import Path

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanPayload
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.planning_fakes import fair

D = get_planning_data()
NOW = datetime(2026, 12, 18, 10, tzinfo=JST)
DAY = date(2026, 12, 26)
RAW = json.loads((Path(__file__).parents[1] / "fixtures" / "shown_plan_base.json").read_text())


def base_plan(lang="ja") -> tuple[PlanPayload, object]:
    """丸池様 9:05 → 旧青山本邸 10:10 → 昼=遊楽里 11:30 → あぽん西浜 12:50（日没 16:24）。"""
    shown = PlanPayload.model_validate(RAW)
    shown.question = None
    return shown, fair(DAY, now=NOW)


def turn_of(shown, weather, text, lang="ja"):
    return PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text=text,
        now=NOW,
        weather=weather,
        lang=lang,
    )


async def chat_plan(text, shown=None, weather=None, lang="ja"):
    """LLM が何も読み取らなかったときの plan_day（実際の通しでも、頼みの読み取りは文からの規則が先に働く）。"""
    if shown is None:
        shown, weather = base_plan(lang)
    return await run_plan_day(PlanDayArgs(), turn_of(shown, weather, text, lang))
