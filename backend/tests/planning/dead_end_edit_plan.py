"""行き止まりの編集（時刻・追加）のテスト用の、雨の日の表示中のプランと、編集の呼び出し。"""

import pytest

from app.schemas.plan import Origin
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_plan_edit
from tests.support.edit_engine_inputs import NOW
from tests.support.planning_fakes import D, rain, state
from tests.support.scenario_days import DAY

LATER = "もっと遅くに出発したい。11時とか"


MORE = "帰る遅くなって良いので、もっといっぱい行きたいです。"


@pytest.fixture
def live():
    st = state(DAY, start_time=540, party_size=2, has_car=True)
    st.origin = Origin(kind="here", label="現在地", lat=39.386, lon=140.049)
    st.chosen_values = ["view", "local"]
    st.weather_mode = "fair"
    st.pinned = {"morning": "ACT-0907"}
    wx = rain(DAY, now=NOW)
    for rows in wx.forecasts.values():
        for row in rows:
            row.pop = 60
    shown = plan(st, NOW, wx, data=D)
    assert set(activities(shown)) == {"ACT-0907"}
    assert (activities(shown)["ACT-0907"].start, activities(shown)["ACT-0907"].end) == ("9:35", "15:35")
    return shown, wx


def edit(shown, wx, text, lang="ja"):
    return run_plan_edit([], PlanTurn(plan_payload=shown, now=NOW, weather=wx, user_text=text, lang=lang))
