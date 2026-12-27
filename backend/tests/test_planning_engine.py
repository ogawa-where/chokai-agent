"""計画エンジン全体（docs/21 §3・§6・§7.2）: T4 固定・元に戻す、嗜好の更新、体力、検査器、POST /plan。"""
from __future__ import annotations

from datetime import date as Date
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from planning_fakes import NOW, fair, rain, state, unknown

from app.catalog.activity_store import get_planning_data
from app.main import create_app
from app.schemas.plan import PlanAction, PlanState
from app.usecases.planning.core.assemble import Assembled, Item
from app.usecases.planning.core.plan_context import Hit, PlanContext
from app.usecases.planning.core.verify import verify_plan
from app.usecases.planning.run import engine as engine_mod
from app.usecases.planning.run.engine import plan

D = get_planning_data()
OCT18 = Date(2026, 10, 18)
SEASONS = [Date(2026, 10, 18), Date(2026, 11, 21), Date(2027, 1, 16), Date(2027, 3, 20), Date(2027, 5, 15),
           Date(2027, 6, 19), Date(2027, 7, 24), Date(2027, 8, 21), Date(2027, 9, 18)]


def acts_of(p):
    return [s.activity_id for s in p.slots if s.activity_id]


def act(aid):
    return D.activities[aid]


# --- 日付 --------------------------------------------------------------------


def test_no_date_asks_only_the_date():
    p = plan(PlanState(), NOW, fair(OCT18))
    assert p.status == "need_date" and not p.slots
    assert [c.date for c in p.date_chips][:2] == [Date(2026, 10, 11), Date(2026, 10, 12)]
    p2 = plan(PlanState(), NOW, fair(OCT18), PlanAction(kind="chip", chip_id="date:2026-10-18"))
    assert p2.status == "ok" and p2.date == OCT18 and p2.weekday_ja == "日"


def test_set_condition_date_accepts_japanese_text():
    p = plan(PlanState(), NOW, fair(OCT18), PlanAction(kind="set_condition", key="visit_date", value="今度の日曜"))
    assert p.date == OCT18


def test_past_date_asks_again():
    p = plan(state(Date(2026, 10, 1)), NOW, fair(OCT18))
    assert p.status == "need_date"


# --- 体力（§6.2） --------------------------------------------------------------


def test_default_conditions_never_place_l4_or_l5():
    for day in SEASONS:
        for w in (fair(day), unknown()):
            p = plan(state(day), NOW, w)
            for aid in acts_of(p):
                assert act(aid).difficulty <= 2 and act(aid).fitness <= 3, (day, aid)


def test_hard_allows_l4():
    st = state(Date(2027, 8, 21), effort="hard")
    st.interests["mountain"] = st.interests.get("mountain") or __import__(
        "app.schemas.plan", fromlist=["Interest"]).Interest(mean=2.0, n=2.0, status="confirmed")
    p = plan(st, NOW, fair(Date(2027, 8, 21)))
    assert any(act(a).difficulty == 4 for a in acts_of(p)), acts_of(p)
    assert not any(act(a).difficulty >= 5 for a in acts_of(p))


# --- 枠の組み立て ----------------------------------------------------------------


def test_slots_cover_three_parts_with_times_and_maps():
    p = plan(state(OCT18), NOW, fair(OCT18))
    assert [s.slot for s in p.slots][0] == "morning"
    from test_planning_invariants import _Plan
    ctx = _ctx(OCT18)
    assert not verify_plan(_Plan(p,ctx),ctx)
    for s in p.slots:
        if s.kind == "activity":
            assert s.maps_url.startswith("https://www.google.com/maps/search/?api=1&query=")
            assert s.point and s.reason and s.verdict in ("ok", "check")
    assert "移動時間は道路の距離" in p.travel_note
    assert not any("移動時間は道路の距離" in n for n in p.notes)


def test_same_primary_tag_at_most_two():
    st = state(OCT18)
    from app.schemas.plan import Interest

    st.interests["water"] = Interest(mean=2.0, n=4.0, status="confirmed")
    for day in SEASONS:
        st.conditions.visit_date.value = day
        p = plan(st, NOW, fair(day))
        tags = [act(a).primary_tag for a in acts_of(p)]
        assert max((tags.count(t) for t in tags), default=0) <= 2


def test_rain_forecast_gives_rain_version_first_and_chip_switches():
    day = Date(2026, 10, 18)
    p = plan(state(day), NOW, rain(day))
    assert p.mode == "rain" and any(c.id == "fair_mode" for c in p.chips)
    for aid in acts_of(p):
        a = act(aid)
        assert a.weather <= 1 or (a.weather == 2 and a.difficulty <= 1)
    p2 = plan(p.plan_state, NOW, rain(day), PlanAction(kind="chip", chip_id="fair_mode"))
    assert p2.mode == "fair" and p2.change_note.startswith("晴れの前提で組み直しました")


def test_notices_are_verbatim_and_sorted():
    p = plan(state(Date(2027, 7, 24), effort="hard"), NOW, fair(Date(2027, 7, 24)))
    order = {"stop": 0, "caution": 1, "check": 2}
    for s in p.slots:
        assert [order[n.level] for n in s.notices] == sorted(order[n.level] for n in s.notices)
        for n in s.notices:
            r = D.rules.get(n.rule_id)
            if r and n.rule_id.startswith(("GATE-", "SAFE-", "CONS-", "PARK-", "BIZ-")) and n.rule_id not in (
                    "GATE-LEAD-2", "GATE-DAY-1"):
                assert n.what == r.what and n.do == r.do
        if len(s.notices) > 4:
            assert all(n.collapsed == (n.level == "check") for n in s.notices)


def test_tozan_links_for_climbing():
    st = state(Date(2027, 8, 21), effort="hard")
    from app.schemas.plan import Interest

    st.interests["mountain"] = Interest(mean=2.0, n=2.0, status="confirmed")
    p = plan(st, NOW, fair(Date(2027, 8, 21)))
    climbs = [s for s in p.slots if s.activity_id and act(s.activity_id).climbing_notification]
    assert climbs
    for s in climbs:
        assert s.tozan and s.tozan.required and any("登山届" in l.label for l in s.tozan.links)


# --- T4 固定と元に戻す（§6.6） -------------------------------------------------


def test_pin_survives_recompute_and_other_changes():
    w = fair(OCT18)
    p = plan(state(OCT18), NOW, w)
    morning = next(s for s in p.slots if s.slot == "morning")
    p2 = plan(p.plan_state, NOW, w, PlanAction(kind="pin", slot="morning"))
    assert p2.plan_state.pinned == {"morning": morning.activity_id}
    assert next(s for s in p2.slots if s.slot == "morning").pinned
    for chip in ("more:faith_history", "easier", "no_car"):
        p3 = plan(p2.plan_state, NOW, w, PlanAction(kind="chip", chip_id=chip))
        if p3.plan_state.pinned:
            assert any(s.activity_id == morning.activity_id and s.pinned and s.slot == "morning" for s in p3.slots), chip
    p4 = plan(p2.plan_state, NOW, w, PlanAction(kind="unpin", slot="morning"))
    assert p4.plan_state.pinned == {}


def test_undo_by_resending_previous_state_gives_same_plan():
    w = fair(OCT18)
    st = state(OCT18)
    # Keep this itinerary restoration test independent of optional questions.
    st.asked = ["party", "youngest", "has_car", "effort", "interest"]
    p1 = plan(st, NOW, w)
    first = acts_of(p1)[0]
    p2 = plan(p1.plan_state, NOW, w, PlanAction(kind="remove", activity_id=first, reason="not_interested"))
    assert first not in acts_of(p2)
    back = plan(p1.plan_state, NOW, w)  # クライアントが1つ前の状態を送り直す
    assert back.model_dump_json(exclude={"change_note"}) == p1.model_dump_json(exclude={"change_note"})


def test_weather_update_is_reported_in_change_note():
    p1 = plan(state(OCT18), NOW, fair(OCT18))
    p2 = plan(p1.plan_state, NOW, rain(OCT18), PlanAction(kind="recompute"))
    assert p2.change_note and "天気の情報が更新されました" in p2.change_note


def test_pinned_activity_that_becomes_invalid_is_dropped_with_note():
    st = state(OCT18)
    st.pinned = {"morning": "ACT-0101"}  # 山頂日帰りは置けない
    p = plan(st, NOW, fair(OCT18))
    assert "ACT-0101" not in acts_of(p) and p.plan_state.pinned == {}
    assert any("固定を外しました" in n for n in p.notes)


# --- 嗜好の更新（§6.3・§6.4） ---------------------------------------------------


def test_preference_update_formula_example():
    """チップで湿原（+2, w=W_CHIP=1。E3 で決めた）→「興味がない」を2回 → (2×1 −1 −1)/3 = 0。"""
    from app.usecases.planning.apply.preferences import W_CHIP

    assert W_CHIP == 1.0
    w = fair(OCT18)
    p = plan(state(OCT18), NOW, w, PlanAction(kind="chip", chip_id="more:wetland_forest"))
    i = p.plan_state.interests["wetland_forest"]
    assert (i.mean, i.n, i.status) == (2.0, 1.0, "confirmed")
    st = p.plan_state
    st = plan(st, NOW, w, PlanAction(kind="remove", activity_id="ACT-0205", reason="not_interested")).plan_state
    assert st.interests["wetland_forest"].mean == pytest.approx(0.5)  # 1回で「好み」（LIKED_MIN 1.0）から外れる
    st = plan(st, NOW, w, PlanAction(kind="remove", activity_id="ACT-0407", reason="not_interested")).plan_state
    i = st.interests["wetland_forest"]
    assert i.mean == pytest.approx(0.0) and i.n == pytest.approx(3.0)
    assert {d.id for d in st.dismissed} == {"ACT-0205", "ACT-0407"}


def test_too_hard_lowers_effort_and_visited_changes_nothing():
    w = fair(OCT18)
    p = plan(state(OCT18), NOW, w, PlanAction(kind="remove", activity_id="ACT-0214", reason="too_hard"))
    assert p.plan_state.conditions.effort.value == "easy"
    assert p.change_note.startswith("『きつそう』を受けて")
    p2 = plan(state(OCT18), NOW, w, PlanAction(kind="remove", activity_id="ACT-0214", reason="visited"))
    assert p2.plan_state.interests == {} and p2.plan_state.conditions.effort.value == "normal"


def test_two_unexplained_removes_with_same_tag_ask_once():
    w = fair(OCT18)
    st = state(OCT18)
    p = plan(st, NOW, w, PlanAction(kind="remove", activity_id="ACT-0214", reason="none"))
    assert not any(c.id.startswith("avoid:") for c in p.chips)
    p = plan(p.plan_state, NOW, w, PlanAction(kind="remove", activity_id="ACT-0106", reason="none"))
    assert p.chips[0].id == "avoid:water" and p.chips[0].label == "滝・湧水・海を控えますか？"
    p = plan(p.plan_state, NOW, w, PlanAction(kind="remove", activity_id="ACT-0213", reason="none"))
    assert not any(c.id == "avoid:water" for c in p.chips)  # 1回だけ


def test_avoid_removes_tag_from_slots():
    w = fair(OCT18)
    p = plan(state(OCT18), NOW, w, PlanAction(kind="chip", chip_id="avoid:water"))
    assert all(act(a).primary_tag != "water" for a in acts_of(p))
    assert p.plan_state.interests["water"].avoid


def test_reason_does_not_credit_preference_for_season():
    """季節で選んだものを嗜好のおかげにしない（§8.3）。"""
    p = plan(state(OCT18), NOW, fair(OCT18))
    assert all(s.reason.code != "interest" for s in p.slots if s.reason)


def test_other_area_chip():
    w = fair(OCT18)
    p = plan(state(OCT18), NOW, w)
    assert any(c.id == "other_area" for c in p.chips)
    p2 = plan(p.plan_state, NOW, w, PlanAction(kind="chip", chip_id="other_area"))
    assert p2.area.id != p.area.id and p.area.id in p2.plan_state.excluded_areas


def test_invalid_action_raises():
    from app.usecases.planning.apply.preferences import ActionError

    with pytest.raises(ActionError):
        plan(state(OCT18), NOW, fair(OCT18), PlanAction(kind="chip", chip_id="nope"))


# --- 検査器そのものの確かめ（違反を入れたら必ず見つける） ------------------------------


def _ctx(day, **cond):
    return PlanContext.build(D, state(day, **cond), NOW, fair(day))


def _plan_with(aid, start, span, ctx, hits=None, mode="fair"):
    from app.usecases.planning.core.gates import required_minutes
    activity=act(aid); begin=ctx.bounds[start]; end=begin+required_minutes(activity)
    items=[Item(start=start,span=span,act=activity,hits=hits or [],begin=begin,end=end)]
    if ctx.start<720 and ctx.end>=810:
        packed=activity.band in (3,4) and begin<=720 and end>=780
        items.append(Item(start=1,span=1,kind="lunch",begin=720,end=780,packed=packed))
    return Assembled(area="x",mode=mode,items=items,total=0,free_slots=0)


def test_verify_detects_forbidden_items():
    ctx = _ctx(Date(2027, 8, 21))
    assert any("体力" in v for v in verify_plan(_plan_with("ACT-0104", 0, 3, ctx), ctx))
    ctx = _ctx(OCT18)
    assert any("14時入山" in v for v in verify_plan(_plan_with("ACT-0205", 2, 1, ctx), ctx))
    assert any("必須の注意" in v for v in verify_plan(_plan_with("ACT-0205", 0, 1, ctx), ctx))
    ctx = _ctx(Date(2027, 1, 16))
    assert any("冬期閉鎖" in v for v in verify_plan(_plan_with("ACT-0904", 0, 1, ctx), ctx))
    ctx = _ctx(Date(2026, 10, 18), has_car=False)
    assert any("車なし" in v for v in verify_plan(_plan_with("ACT-0214", 0, 1, ctx), ctx))
    ctx = _ctx(Date(2026, 10, 18))
    assert any("雨の日版" in v for v in verify_plan(_plan_with("ACT-0301", 0, 1, ctx, mode="rain"), ctx))


def test_verify_accepts_a_correct_item():
    ctx = _ctx(OCT18)
    hits = [Hit(D.rules[r]) for r in act("ACT-0214").rule_ids if D.rules[r].evaluator is None]
    assert verify_plan(_plan_with("ACT-0214", 0, 1, ctx, hits=hits), ctx) == []


# --- POST /plan -------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch):
    """ログイン済みのクライアント（/plan はログイン必須：設計書 field-experiment-design §4.3）。気象と現在時刻は固定。"""
    import app.routers.plan as plan_router
    from app.core.startup import set_repos
    from app.crud.repos_memory import MemoryRepos

    async def fake_fetch(*a, **k):
        return fair(OCT18)

    monkeypatch.setattr(engine_mod, "fetch_weather_context", fake_fetch)
    monkeypatch.setattr(plan_router, "utcnow", lambda: NOW)
    repos = MemoryRepos()
    set_repos(repos)
    c = TestClient(create_app())
    assert c.post("/auth/register", json={"display_name": "t"}).status_code == 201
    c.repos = repos
    yield c
    set_repos(None)


def _conversation(client, st: PlanState | None = None) -> int:
    """会話を作り、st があれば最初の snapshot（会話側の state）として置く。"""
    import asyncio

    from app.usecases.state_merge import split_state

    conv_id = client.post("/conversations").json()["conversation"]["id"]
    if st is not None:
        asyncio.run(client.repos.add_snapshot(conv_id, {}, split_state(st)[1], None, "chat", None))
    return conv_id


def test_post_plan_returns_plan_json(client, monkeypatch):
    from app.core.settings import get_settings
    monkeypatch.setattr(get_settings(), "intake_questions", False)
    conv_id = _conversation(client, state(OCT18))
    res = client.post("/plan", json={"conversation_id": conv_id})
    assert res.status_code == 200
    assert res.json()["reply_highlights"] == []
    plan_json = res.json()["plan"]
    assert plan_json["status"] == "ok" and len(plan_json["slots"]) >= 2
    assert plan_json["weather"]["source"] == "気象庁"
    # 状態はサーバが会話の最新 snapshot から読む（送り直さない）
    body = {"conversation_id": conv_id, "action": {"kind": "chip", "chip_id": "no_car"}}
    res = client.post("/plan", json=body)
    assert res.status_code == 200 and res.json()["plan"]["plan_state"]["conditions"]["has_car"]["value"] is False


def test_post_plan_reply_highlights_match_saved_message(client, monkeypatch):
    import asyncio

    from app.core.settings import get_settings
    from app.schemas.plan import Theme

    monkeypatch.setattr(get_settings(), "intake_questions", False)

    async def themed_plan(st, action=None, **kwargs):
        payload = plan(st, NOW, fair(OCT18), action, data=D)
        payload.theme = Theme(kind="narrative", text="鳥海山の自然を楽しむ一日です。")
        return payload

    from app.usecases import conversations, plan_action
    monkeypatch.setattr(plan_action, "build_plan", themed_plan)
    conv_id = _conversation(client, state(OCT18))
    res = client.post("/plan", json={"conversation_id": conv_id, "answer": "お願いします"})
    assert res.status_code == 200
    body = res.json()
    assert body["plan"]["status"] == "ok" and body["plan"]["theme"]
    rows = asyncio.run(client.repos.list_messages(conv_id))
    reply = next(m for m in reversed(rows) if m.meta.get("kind") == "plan_reply")
    assert body["reply_message"] == reply.content
    assert body["reply_highlights"] == reply.meta["highlights"]
    assert body["reply_highlights"]
    assert any(h["text"] in body["plan"]["theme"]["text"] for h in body["reply_highlights"])


def test_post_plan_rejects_bad_action(client):
    conv_id = _conversation(client)
    res = client.post("/plan", json={"conversation_id": conv_id, "action": {"kind": "chip", "chip_id": "zzz"}})
    assert res.status_code == 422
    res = client.post("/plan", json={"conversation_id": conv_id, "action": {"kind": "fly"}})
    assert res.status_code == 422


def test_plan_is_fast():
    import time

    st = state(OCT18)
    t0 = time.perf_counter()
    for d in range(10):
        day = OCT18 + timedelta(days=d * 17)
        st.conditions.visit_date.value = day
        plan(st, NOW, fair(day))
    assert (time.perf_counter() - t0) / 10 < 0.05  # 1回 50ms 未満（D1b: 1枠に2件を足しても）


def test_preference_outranks_item_count():
    """好みの一致を合計点より先に比べる（湿原が好き → 件数の多い遊佐でなく象潟・中島台）。"""
    from app.schemas.plan import Interest

    d = Date(2026, 10, 18)
    st = state(d)
    st.interests["wetland_forest"] = Interest(mean=2.0, n=2.0, status="confirmed", avoid=False)
    p = plan(st, NOW, fair(d))
    assert p.area.id == "kisakata_nakajimadai"
    assert any(s.interest_label == "湿原・森・花" for s in p.slots if s.kind == "activity")


def test_mountain_lover_gets_harder_chip():
    from app.schemas.plan import Interest

    d = Date(2026, 10, 25)
    st = state(d)
    st.interests["mountain"] = Interest(mean=2.0, n=1.0, status="inferred", avoid=False)
    p = plan(st, NOW, fair(d))
    assert "harder" in [c.id for c in p.chips]
    p2 = plan(p.plan_state, NOW, fair(d), PlanAction(kind="chip", chip_id="harder"))
    assert p2.plan_state.conditions.effort.value == "hard"
