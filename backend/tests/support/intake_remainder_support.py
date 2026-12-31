"""test_intake_remainder.py と、それを読む試験が共有する部品。"""

from datetime import date, datetime

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.usecases.chat_turn.plan_narration import chat_plan_text
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import answer_pending_intake, run_plan_day
from tests.support.planning_fakes import fair

DATA = get_planning_data()


SETTINGS = Settings(question_writer=False)


NOW = datetime(2026, 10, 30, 8, tzinfo=JST)


DAY = date(2026, 10, 31)


class Talk:
    """通しと同じ入口（answer_pending_intake → 読めなければ plan_day）で1ターンずつ進める。"""

    def __init__(self, lang="ja", now=NOW, weather=None, offer=True):
        self.shown, self.lang, self.now, self.offer = None, lang, now, offer
        self.weather = weather or fair(DAY, now=now)
        self.bubbles, self.users = [], []

    async def say(self, text, args=None):
        turn = PlanTurn(
            plan_payload=self.shown,
            user_text=text,
            now=self.now,
            weather=self.weather,
            lang=self.lang,
            intake_questions=True,
            offer_options=self.offer,
            prev_assistant=self.bubbles[-1] if self.bubbles else "",
            recent_assistant=self.bubbles[-3:],
            prev_user=self.users[-1] if self.users else "",
        )
        out = await answer_pending_intake(turn, SETTINGS) if self.shown else None
        if out is None:
            out = await run_plan_day(args or PlanDayArgs(), turn, SETTINGS)
        self.shown = out
        self.bubbles.append(chat_plan_text(out, turn, SETTINGS))
        self.users.append(text)
        return out

    @property
    def c(self):
        return self.shown.plan_state.conditions

    @property
    def bubble(self):
        return self.bubbles[-1]

    @property
    def card(self):
        return self.shown.question.key if self.shown.question else self.shown.status
