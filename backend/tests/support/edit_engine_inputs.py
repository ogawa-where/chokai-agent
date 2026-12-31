"""プランの編集エンジンへ渡す入力の組み立て（出発時刻ごとの状態・行程・PlanTurn）。"""

from datetime import date, datetime

from app.schemas.plan import Origin
from app.usecases.planning.apply.preferences import observe
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import D, fair, state

DAY = date(2026, 10, 29)


NOW = datetime(2026, 10, 26, 10, tzinfo=JST)


NATURE = ["water", "wetland_forest", "mountain"]


def setup(start=780):
    st = state(DAY, party_size=3, start_time=start, has_car=True)
    observe(st, "onsen", 2.0, 1.0)
    o = next(o for o in D.origins if o.id == "ORG-0006")
    st.origin = Origin(kind="station", ref=o.id, label=o.label, lat=o.lat, lon=o.lon)
    return st


def run(st, lang="ja"):
    return plan(st, NOW, fair(DAY, now=NOW), lang=lang)


def context(st):
    return PlanContext.build(D, st, NOW, fair(DAY, now=NOW))


def turn(shown=None, text="", lang="ja", previous=""):
    return PlanTurn(
        plan_payload=shown or run(setup(540)),
        user_text=text,
        lang=lang,
        now=NOW,
        weather=fair(DAY, now=NOW),
        prev_assistant=previous,
    )


def turn_in_text_language(shown=None, text=""):
    return turn(shown, text, lang="en" if text.isascii() else "ja")
