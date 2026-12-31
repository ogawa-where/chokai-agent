"""stream_chat_turn を通して返答とイベントを集める補助と、表示中のプランの見本。"""

from __future__ import annotations

from datetime import date

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload, PlanState, Slot, WeatherSummary
from app.usecases.chat_turn import stream_chat_turn

QUIET = Settings(osrm_enabled=False)


async def _run(text, plan_turn, settings=QUIET, **kwargs):
    return [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}], plan_turn=plan_turn, settings=settings, **kwargs
        )
    ]


async def answer(text, turn=None, **kwargs):
    events = [
        e
        async for e in stream_chat_turn(
            messages=[{"role": "user", "content": text}],
            plan_turn=turn,
            settings=Settings(answer_check_enabled=False),
            **kwargs,
        )
    ]
    return "".join(e["data"]["text"] for e in events if e["event"] == "token"), events


def shown_plan():
    data = get_planning_data()
    acts = [
        next(a for a in data.activities.values() if a.indoor_outdoor == "outdoor" and a.weather >= 2),
        next(a for a in data.activities.values() if a.indoor_outdoor == "indoor" and a.weather <= 1),
    ]
    return PlanPayload(
        status="ok",
        plan_state=PlanState(),
        date=date(2026, 11, 9),
        weather=WeatherSummary(available=True, text="くもり時々雨", pop=80),
        slots=[
            Slot(
                no=1,
                span=1,
                slot="morning",
                start="10:00",
                end="11:00",
                kind="activity",
                activity_id=a.id,
                title=a.name("ja"),
            )
            for a in acts
        ],
    )
