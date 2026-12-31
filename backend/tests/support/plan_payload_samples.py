"""プランと質問カードの見本と、質問文を書く LLM の代役。"""

import asyncio
import json
from types import SimpleNamespace

from app.schemas.plan import PlanAction, PlanPayload, PlanState, Question, QuestionCandidate, QuestionOption


def shown(en=False):
    return PlanPayload.model_validate(
        dict(
            status="ok",
            plan_state=dict(
                chosen_values=["learn"],
                conditions=dict(party_size=dict(value=3), start_time=dict(value=540), end_time=dict(value=1020)),
            ),
            slots=[
                dict(
                    slot="morning",
                    no=1,
                    span=1,
                    start="09:00",
                    end="10:00",
                    kind="activity",
                    title="Salmon viewing" if en else "サケの遡上・採捕見学",
                    activity_id="salmon",
                    value_tags=dict(learn=2),
                    experience="Watch salmon." if en else "サケを見学します。",
                    reason=dict(
                        code="season", text="At its seasonal peak." if en else "今が見ごろなので（サケの遡上）"
                    ),
                ),
                dict(
                    slot="afternoon",
                    no=2,
                    span=1,
                    start="13:00",
                    end="14:00",
                    kind="activity",
                    title="旧青山本邸の見学",
                    activity_id="house",
                ),
            ],
            decisions=[dict(key="placed", text="昼食は12:00に置きました。")],
        )
    )


def plans():
    a = {
        "slots": [
            {
                "no": 1,
                "slot": "afternoon",
                "kind": "activity",
                "activity_id": "a",
                "title": "元滝伏流水",
                "start": "13:00",
            }
        ],
        "departure": {"time": "09:00"},
    }
    b = {
        "slots": [
            {"no": 1, "slot": "afternoon", "kind": "activity", "activity_id": "b", "title": "丸池様", "start": "14:00"}
        ],
        "departure": {"time": "13:00"},
    }
    return [{"proposal_no": i + 1, "payload": p} for i, p in enumerate([a, b])]


def candidate(lang="ja", **updates):
    c = QuestionCandidate(
        id="rain",
        key="rain",
        why="雨の予報です" if lang == "ja" else "rain is forecast",
        topic="屋内中心にするか" if lang == "ja" else "whether to stay indoors",
        facts=["雨" if lang == "ja" else "rain"],
        text="雨の予報なので、屋内中心にしますか？"
        if lang == "ja"
        else "Rain is forecast, so would you prefer indoors?",
        options=[
            QuestionOption(label=x, action=PlanAction(kind="set_condition", key="weather_mode", value=v))
            for x, v in [("屋内", "rain"), ("外", "fair")]
        ],
    )
    return c.model_copy(update=updates)


def payload(*candidates):
    cs = list(candidates) or [candidate()]
    c = cs[0]
    return PlanPayload(
        status="need_question",
        plan_state=PlanState(intake=True),
        question_candidates=cs,
        question=Question(key=c.key, text=c.text, options=c.options, candidate_id=c.id, lead=""),
    )


class Fake:
    def __init__(self, obj=None, raw=None, delay=0):
        self.raw = raw if raw is not None else json.dumps(obj, ensure_ascii=False)
        self.delay = delay

    async def ainvoke(self, messages):
        await asyncio.sleep(self.delay)
        return SimpleNamespace(content=self.raw)
