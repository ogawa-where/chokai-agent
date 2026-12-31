"""test_question_writer.py と、それを読む試験が共有する部品。"""

import asyncio
import json
from types import SimpleNamespace

from app.schemas.plan import PlanAction, PlanPayload, PlanState, Question, QuestionCandidate, QuestionOption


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
