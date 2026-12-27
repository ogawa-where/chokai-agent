"""画面の改善（期間の日付チップ・短い枠・外した体験を戻す）のテスト。"""
from __future__ import annotations

import asyncio
from datetime import date as Date
from datetime import timedelta

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanPayload
from app.usecases.planning.apply.preferences import ActionError
from app.usecases.planning.apply.restore import apply_restore, dismissed_items
from app.usecases.planning.core.dates import find_period, parse_date_text, period_chip_candidates, short_label
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.date_proposals import apply_period_chips
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.render import free_label
from tests.planning_fakes import NOW, fair, state

TODAY = Date(2026, 10, 12)  # 月曜
DAY = Date(2026, 10, 16)  # 午前に短い体験1件（サケの遡上）が入る日


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


# --- 期間（「1月中旬」「来月」「年末」）--------------------------------------


@pytest.mark.parametrize("text,label,start,end", [
    ("1月中旬に家族で雪遊び", "1月中旬", Date(2027, 1, 11), Date(2027, 1, 20)),
    ("11月上旬に紅葉を", "11月上旬", Date(2026, 11, 1), Date(2026, 11, 10)),
    ("来月あたり", "来月", Date(2026, 11, 1), Date(2026, 11, 30)),
    ("年末に温泉", "年末", Date(2026, 12, 26), Date(2026, 12, 31)),
    ("今月下旬", "今月下旬", Date(2026, 10, 21), Date(2026, 10, 31)),
    ("10月上旬", "10月上旬", Date(2027, 10, 1), Date(2027, 10, 10)),  # 過ぎた期間は来年
    ("今月", "今月", TODAY, Date(2026, 10, 31)),  # 今日をまたぐ期間は今日から
    ("来月の土曜に", "来月", Date(2026, 11, 1), Date(2026, 11, 30)),
    ("来年の3月", "来年の3月", Date(2027, 3, 1), Date(2027, 3, 31)),
    ("来週あたり", "来週", Date(2026, 10, 19), Date(2026, 10, 25)),
    ("お盆に", "お盆", Date(2027, 8, 13), Date(2027, 8, 16)),
    ("年末年始", "年末年始", Date(2026, 12, 28), Date(2027, 1, 4)),
])
def test_find_period(text, label, start, end):
    p = find_period(text, TODAY)
    assert p is not None
    assert (p.label, p.start, p.end) == (label, start, end)


@pytest.mark.parametrize("text", [
    "明日", "1月の第3土曜", "1月16日", "来週の土曜", "来週末", "そのうち", "", None, "上旬",
])
def test_no_period_for_single_days_or_nothing(text):
    assert find_period(text, TODAY) is None


def test_next_weekend_is_not_this_weekend():
    """「来週末」の中の「週末」を今週末として拾わない。週末は土日のどちらか聞く（2026-11-08）。"""
    from app.usecases.planning.core.dates import ambiguous_date_choices
    assert parse_date_text("来週末", TODAY) is None
    assert ambiguous_date_choices("来週末", TODAY) == [Date(2026, 10, 24), Date(2026, 10, 25)]
    assert ambiguous_date_choices("今週末", TODAY) == [Date(2026, 10, 17), Date(2026, 10, 18)]
    assert ambiguous_date_choices("週末", TODAY) == [Date(2026, 10, 17), Date(2026, 10, 18)]
    assert ambiguous_date_choices("週末の日曜", TODAY) == []


def test_period_chips_prefer_weekends_and_holidays():
    p = find_period("1月中旬", TODAY)
    chips = period_chip_candidates(p, TODAY)
    assert [lab for lab, _ in chips] == ["1/11（月・祝）", "1/16（土）", "1/17（日）"]
    p = find_period("11月上旬", TODAY)
    assert [lab for lab, _ in period_chip_candidates(p, TODAY)] == [
        "11/1（日）", "11/3（火・祝）", "11/7（土）", "11/8（日）"]  # 4つまで


def test_period_chips_fill_with_weekdays_when_few_weekends():
    p = find_period("来週", Date(2026, 10, 12))
    chips = period_chip_candidates(p, Date(2026, 10, 12))
    assert [d for _, d in chips] == [Date(2026, 10, 24), Date(2026, 10, 25)]
    # 平日だけの短い期間（来週の木曜から日曜を、日曜しか無い形にする）は早い日で埋める
    from app.usecases.planning.core.dates import Period
    short = Period("x", Date(2026, 10, 19), Date(2026, 10, 22))  # 月〜木
    assert [d for _, d in period_chip_candidates(short, TODAY)] == [
        Date(2026, 10, 19), Date(2026, 10, 20), Date(2026, 10, 21), Date(2026, 10, 22)]


def test_short_label():
    assert short_label(Date(2027, 1, 16)) == "1/16（土）"
    assert short_label(Date(2026, 11, 3)) == "11/3（火・祝）"


def test_vague_month_message_gives_period_date_chips():
    turn = PlanTurn(user_text="1月中旬に家族で雪遊びをしたい", now=NOW, weather=fair(DAY))
    p = asyncio.run(run_plan_day(PlanDayArgs(date_text="1月中旬"), turn))
    assert p.status == "need_date"
    assert [c.label for c in p.date_chips] == ["1/11（月・祝）", "1/16（土）", "1/17（日）"]
    assert all(c.id == f"date:{c.date.isoformat()}" for c in p.date_chips)
    assert p.notes and p.notes[0] == "1月中旬のどの日に行きますか？ 下のカレンダーで選ぶか、「11日」のように教えてください"  # 例は期間の中の候補


def test_message_without_period_keeps_default_date_chips():
    turn = PlanTurn(user_text="子どもと日帰りで行きたい", now=NOW, weather=fair(DAY))
    p = asyncio.run(run_plan_day(PlanDayArgs(), turn))
    assert p.status == "need_date"
    assert any(c.label.startswith("明日") for c in p.date_chips)


def test_period_chips_skip_today_when_today_is_over():
    payload = PlanPayload(status="day_over", plan_state=state(None), notes=["x"])
    apply_period_chips(payload, "今月中に", None, TODAY)
    assert payload.date_chips and all(c.date > TODAY for c in payload.date_chips)
    assert payload.notes == ["x"]  # 定型の注記は替えない


def test_period_chip_is_accepted_by_plan(data):
    turn = PlanTurn(user_text="1月中旬に家族で雪遊び", now=NOW, weather=fair(DAY))
    p = asyncio.run(run_plan_day(PlanDayArgs(), turn))
    chip = p.date_chips[1]
    q = plan(p.plan_state, NOW, fair(chip.date), PlanAction(kind="chip", chip_id=chip.id), data=data)
    assert q.status == "ok" and q.date == chip.date


# --- 短い枠 ----------------------------------------------------------------------


@pytest.mark.parametrize("minutes,label", [(120, "約2時間"), (150, "約2時間半"), (105, "約2時間"),
                                           (60, "約1時間"), (40, "約30分"), (20, "約30分")])
def test_free_label(minutes, label):
    assert free_label(minutes) == label


def test_short_single_item_slot_gets_free_note(data):
    from dataclasses import replace
    short=replace(data.activities["ACT-0214"], dmax=30, band=1)
    p = plan(state(DAY, effort="normal"), NOW, fair(DAY), data=replace(data,activities={short.id:short}))
    marked = [s for s in p.slots if s.free_minutes]
    assert marked, "午前に短い体験1件の日（2026-10-16）で印が出ない"
    s = marked[0]
    assert s.slot in ("morning", "afternoon")
    assert s.kind == "free" and s.free_note is None
    assert s.free_minutes >= 60


def test_free_note_only_on_single_short_items(data):
    """Free time is a timed row, rather than a note on a short activity."""
    from app.usecases.planning.core.dates import parse_hm
    for i in range(0,60,4):
        d=TODAY+timedelta(days=i)
        for eff in ("easy","normal","hard"):
            p=plan(state(d,effort=eff),NOW,fair(d),data=data)
            for s in p.slots:
                assert s.free_note is None
                if s.free_minutes:
                    assert s.kind=="free" and s.activity_id is None and s.slot!="lunch"
                    assert s.free_minutes==parse_hm(s.end)-parse_hm(s.start)>=60


# --- 外した体験を戻す ------------------------------------------------------------


def test_restore_puts_a_dismissed_item_back(data):
    st = state(DAY)
    p0 = plan(st, NOW, fair(DAY), data=data)
    aid = next(s.activity_id for s in p0.slots if s.activity_id)
    title = data.activities[aid].title
    p1 = plan(p0.plan_state, NOW, fair(DAY), PlanAction(kind="remove", activity_id=aid, reason="visited"),
              data=data)
    assert aid not in {s.activity_id for s in p1.slots}
    items = dismissed_items(p1.plan_state, data)
    assert [(x.activity_id, x.title, x.reason_label) for x in items] == [(aid, title, "行ったことがある")]

    p2 = plan(p1.plan_state, NOW, fair(DAY), PlanAction(kind="restore", activity_id=aid), data=data)
    assert all(d.id != aid for d in p2.plan_state.dismissed)
    assert p2.change_note and p2.change_note.startswith(f"「{title}」を候補に戻しました")
    assert aid in {s.activity_id for s in p2.slots}  # 同じ条件なら元のプランに戻る
    assert p2.plan_state.history[-1].kind == "restore"


def test_restore_of_unknown_item_is_an_error(data):
    with pytest.raises(ActionError):
        apply_restore(state(DAY), PlanAction(kind="restore", activity_id="nope"), today=TODAY, data=data)
    with pytest.raises(ActionError):
        apply_restore(state(DAY), PlanAction(kind="restore"), today=TODAY, data=data)


def test_dismissed_items_are_newest_first(data):
    st = state(DAY)
    ids = list(data.activities)[:2]
    from app.schemas.plan import Dismissed
    st.dismissed = [Dismissed(id=ids[0], reason="too_hard"), Dismissed(id=ids[1]), Dismissed(id="gone")]
    items = dismissed_items(st, data)
    assert [x.activity_id for x in items] == [ids[1], ids[0]]
    assert [x.reason_label for x in items] == ["理由なし", "きつそう"]


def test_plan_api_returns_dismissed_items_and_accepts_restore(data, monkeypatch):
    """/plan は {conversation_id, action}（設計書 field-experiment-design §4.3）。状態は会話の最新 snapshot から読む。"""
    from app.core.settings import get_settings
    monkeypatch.setattr(get_settings(), "intake_questions", False)
    from fastapi.testclient import TestClient

    import app.routers.plan as plan_router
    import app.usecases.planning.run.engine as engine
    from app.core.startup import get_repos, set_repos
    from app.crud.repos_memory import MemoryRepos
    from app.main import create_app
    from app.usecases.state_merge import split_state

    async def no_weather(settings=None):
        return fair(DAY)

    monkeypatch.setattr(engine, "fetch_weather_context", no_weather)
    monkeypatch.setattr(plan_router, "utcnow", lambda: NOW)  # 実時刻に依らない（DAY が過去にならない）
    set_repos(MemoryRepos())
    try:
        client = TestClient(create_app())  # lifespan は走らせない
        assert client.post("/auth/register", json={"display_name": "t"}).status_code == 201
        conv_id = client.post("/conversations").json()["conversation"]["id"]
        st = state(DAY)
        asyncio.run(get_repos().add_snapshot(conv_id, {}, split_state(st)[1], None, "chat", None))
        r0 = client.post("/plan", json={"conversation_id": conv_id}).json()["plan"]
        aid = next(s["activity_id"] for s in r0["slots"] if s["activity_id"])
        r1 = client.post("/plan", json={"conversation_id": conv_id,
                                        "action": {"kind": "remove", "activity_id": aid, "reason": "none"}}).json()["plan"]
        assert [x["activity_id"] for x in r1["dismissed_items"]] == [aid]
        r2 = client.post("/plan", json={"conversation_id": conv_id,
                                        "action": {"kind": "restore", "activity_id": aid}}).json()["plan"]
        assert r2["dismissed_items"] == []
        bad = client.post("/plan", json={"conversation_id": conv_id,
                                         "action": {"kind": "restore", "activity_id": aid}})
        assert bad.status_code == 422
    finally:
        set_repos(None)


# --- 日付変更で固定を外す（設計書 field-experiment-design §5.3）-------------------------------


def test_date_change_clears_pins_and_drops_the_activity():
    day, other = Date(2026, 10, 18), Date(2027, 1, 20)
    p = plan(state(day), NOW, fair(day))
    morning = next(s for s in p.slots if s.slot == "morning").activity_id
    p = plan(p.plan_state, NOW, fair(day), PlanAction(kind="pin", slot="morning"))
    assert p.plan_state.pinned == {"morning": morning}
    q = plan(p.plan_state, NOW, fair(other),
             PlanAction(kind="set_condition", key="visit_date", value=other.isoformat()))
    assert q.plan_state.pinned == {}
    assert morning not in [s.activity_id for s in q.slots]
    assert q.change_note.startswith("日付を1月20日（水）にしました。固定を外しました")  # 続けて、入れ替わった体験の理由
    assert "外しました" in q.change_note.removeprefix("日付を1月20日（水）にしました。固定を外しました")


def test_date_change_clears_pin_that_would_still_hold():
    day, other = Date(2026, 10, 18), Date(2027, 1, 20)
    p = plan(state(day), NOW, fair(day))
    p = plan(p.plan_state, NOW, fair(day), PlanAction(kind="pin", slot="afternoon"))
    assert p.plan_state.pinned
    q = plan(p.plan_state, NOW, fair(other),
             PlanAction(kind="set_condition", key="visit_date", value=other.isoformat()))
    assert q.plan_state.pinned == {}
