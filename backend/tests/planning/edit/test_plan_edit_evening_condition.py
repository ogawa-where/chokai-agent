"""帰りを遅くする条件（extend_evening）だけを受け取り、行程が変わらなかったときの返答を守るテスト。
返答が、受け取った条件（帰りの時刻）と「行程はそのまま」の両方を言うこと（日本語・英語）、その条件が次の「もっと」に使われることを確かめる。
こちらは期待値の表を持たず、返答の文面と状態を直接調べる。"""

import pytest

from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.run import plan_edit as pe
from tests.planning.edit_branch_harness import a, d, op, turn

EVENING_OPS = [
    [op("extend_evening")],
    [op("more"), op("extend_evening")],
    [op("fewer")],
    [op("set_lunch")],
    [op("add", kind="sea")],
]


@pytest.mark.parametrize(
    "ops, text", [([op("extend_evening")], ""), *((ops, "遅くなってもいい") for ops in EVENING_OPS)]
)
def test_evening_condition_without_plan_change_is_stated(d, ops, text):
    """行程が同じで夕方まで可だけが変わる直しは、applied のまま、受け取った条件と「行程はそのまま」を両方言い、次の「もっと」に使える。"""
    t = turn(d, text=text)
    result = pe.run_plan_edit(ops, t)
    same = [(s.activity_id, s.start, s.end) for s in result.slots] == [(s.activity_id, s.start, s.end) for s in d.slots]
    evening = result.plan_state.day.evening_until
    assert same and result.edit_result["changed"] and evening
    assert result.edit_result["status"] == "applied"
    assert f"帰りを{evening // 60}:{evening % 60:02}までにしました。" in result.change_note
    assert "そのままです" in result.change_note
    assert t.edit.text == result.change_note


def test_evening_condition_without_plan_change_in_english(d):
    t = turn(d, lang="en")
    result = pe.run_plan_edit([op("extend_evening")], t)
    assert result.edit_result["status"] == "applied"
    assert result.change_note.startswith("Set return to 21:30. The itinerary and times stay the same.")


def test_evening_condition_is_used_by_the_next_more(a):
    first = pe.run_plan_edit([op("extend_evening")], turn(a, text="遅くなってもいい"))
    assert first.plan_state.day.evening_until == 1290
    after = pe.run_plan_edit([op("more")], turn(first, text="もっと"))
    plain = pe.run_plan_edit([op("more")], turn(a, text="もっと"))
    assert len(activities(after)) > len(activities(plain))
