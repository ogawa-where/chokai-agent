"""長い日の補充と、選んで足す寄り道（ネットワークなし）。"""

import asyncio
from dataclasses import replace
from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction
from app.usecases.planning.core.assemble import (
    FILL_TRAVEL_CAP,
    PACE_TABLE,
    Evaluator,
    extensions,
    preference_key,
    spare_minutes,
    travel_leg,
)
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.origin import resolve_place
from app.usecases.planning.core.verify import assemble_day, verify_payload, verify_plan
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.answer_text import plan_answer_text
from tests.support.planning_fakes import state

D = get_planning_data()
NOW = datetime(2026, 10, 26, 20, tzinfo=JST)


def initial(values=(), focus="ACT-0106", end=None):
    st = state(date(2026, 10, 27), start_time=540)
    st.origin = resolve_place("道の駅おおうち", D)
    st.focus = focus
    st.chosen_values = list(values)
    if end:
        st.conditions.end_time.value, st.conditions.end_time.status = end, "confirmed"
    return st


def call(st, action=None, lang="ja"):
    return plan(st, NOW, None, action, D, lang)


def rows(p):
    return [(s.activity_id, s.start, s.end) for s in p.slots if s.activity_id]


def test_ouchi_mototaki_full_day_reproducer():
    # 変更前：元滝9:45–10:45、眺海の湯11:10–12:40、昼12:40–13:40、帰着14:15。
    st = initial()
    before = st.model_copy(deep=True)
    p = call(st)
    assert p.departure.label == "道の駅おおうち" and st.origin.ref == "ORG-0006"
    assert p.return_leg.time == "16:30"
    assert rows(p) == [("ACT-0106", "9:45", "10:45"), ("ACT-0216", "12:55", "15:55")]
    assert p.addon_offer is None and p.slots[-1].kind != "free"
    assert st == before and call(st) == p
    ctx, res = assemble_day(p.plan_state, NOW, None, D)
    assert not verify_plan(res.plan, ctx) and not verify_payload(p, ctx)


def test_second_area_only_after_lunch_keeps_main_area_and_pins():
    st = initial(focus="ACT-0903")
    p = call(st)
    ctx, res = assemble_day(p.plan_state, NOW, None, D)
    acts = [it for it in res.plan.items if it.act]
    main = D.site_of(D.activities["ACT-0903"]).area
    assert res.plan.area == main
    assert len({D.site_of(it.act).area for it in acts}) == 2
    lunch = next(it for it in res.plan.items if it.kind == "lunch")
    previous = acts[0]
    for it in acts[1:]:
        if D.site_of(it.act).area != main:
            assert it.begin >= lunch.end
        if D.site_of(it.act).area != D.site_of(previous.act).area:
            assert travel_leg(ctx, previous.act.first_site, it.act.first_site)[0] <= FILL_TRAVEL_CAP
        previous = it
    assert len(acts) <= PACE_TABLE["normal"][0]
    assert not verify_plan(res.plan, ctx)


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("has_car", [True, False])
def test_slow_offer_tap_preserves_rows_and_verifies(lang, has_car):
    st = initial(["rest", "view"])
    st.conditions.has_car.value = has_car
    p = call(st, lang=lang)
    offer = p.addon_offer
    assert offer and offer.spare_minutes >= 90
    assert len(rows(p)) == 2
    assert plan_answer_text(p, lang=lang).count(offer.sentence) == 1
    if not has_car:
        assert "車で" not in offer.sentence and "by car" not in offer.sentence
    added = call(p.plan_state, offer.action, lang)
    assert rows(added)[:-1] == rows(p)
    assert rows(added)[-1][0] == offer.activity_id
    ctx, res = assemble_day(added.plan_state, NOW, None, D)
    assert not verify_plan(res.plan, ctx) and not verify_payload(added, ctx)
    assert call(p.plan_state, offer.action, lang) == added


def test_offer_disappears_if_no_real_candidate_and_short_days():
    st = initial(["rest", "view"])
    p = call(st)
    assert p.addon_offer
    # 受け取ったあとに条件が変わり、候補が入らなくなっても元の体験は残す。
    st = p.plan_state.model_copy(deep=True)
    st.conditions.end_time.value, st.conditions.end_time.status = 870, "confirmed"
    result = call(st, p.addon_offer.action)
    assert result.status == "ok" and result.plan_state.day.addon is None
    assert "寄り道" in result.change_note
    assert call(initial(["rest", "view"], end=840)).addon_offer is None
    ctx, res = assemble_day(p.plan_state, NOW, None, D)
    used = {it.act.id for it in res.plan.items if it.act}
    from app.schemas.plan import Dismissed

    st = p.plan_state.model_copy(deep=True)
    st.dismissed = [Dismissed(id=aid) for aid in D.activities if aid not in used]
    assert call(st).addon_offer is None


def test_extension_constraints_and_preference_acceptance():
    p = call(initial(focus="ACT-0903"))
    ctx, res = assemble_day(p.plan_state, NOW, None, D)
    base = replace(res.plan, items=[it for it in res.plan.items if not it.act or it.act.id == "ACT-0903"])
    for candidate, _, _ in extensions(base, ctx, Evaluator(ctx)):
        assert candidate.items[-1].begin >= 720
        assert preference_key(candidate, ctx) <= preference_key(base, ctx)
    blocked = replace(ctx, dismissed=frozenset(D.activities))
    assert extensions(base, blocked, Evaluator(blocked)) == []


def test_addon_snapshot_events_once_and_roundtrip():
    import asyncio

    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records.snapshot_store import save_snapshot

    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("fill_user", "User", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        p = call(initial(["rest", "view"]))
        await save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        event = next(e for e in repos._events if e.kind == "addon_offered")
        assert event.data == {"activity_id": p.addon_offer.activity_id, "spare_minutes": p.addon_offer.spare_minutes}
        added = call(p.plan_state, p.addon_offer.action)
        saved = await save_snapshot(repos, user.id, conv.id, added, "plan", p.addon_offer.action, None)
        from app.schemas.plan import PlanPayload

        assert PlanPayload.model_validate(saved.payload).plan_state.day.addon == p.addon_offer.activity_id
        await save_snapshot(repos, user.id, conv.id, call(added.plan_state), "plan", PlanAction(kind="recompute"), None)
        events = [e for e in repos._events if e.kind == "addon_added"]
        assert len(events) == 1 and events[0].data == {"activity_id": p.addon_offer.activity_id}

    asyncio.run(run())


def test_broken_previous_slots_only_warn_when_saving_addon_events(caplog):
    """前の snapshot の slots が壊れていても、回数・追加のイベントの組み立ての例外は warning で捕まえて保存は成功する。"""
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records.snapshot_store import save_snapshot

    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("fill_user_b", "User", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        p = call(initial(["rest", "view"]))
        first = await save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        repos._snapshots[first.id].payload.update(status="need_date", slots=[None])
        added = call(p.plan_state, p.addon_offer.action)
        with caplog.at_level("WARNING"):
            saved = await save_snapshot(repos, user.id, conv.id, added, "plan", p.addon_offer.action, None)
        assert saved.id != first.id
        assert any("activity count event write failed" in r.message for r in caplog.records)
        assert [e.kind for e in repos._events if e.kind == "addon_added"] == []

    asyncio.run(run())


def test_no_return_spare_ignores_free_rows_and_can_offer():
    st = initial(["rest"])
    st.origin.return_trip = False
    p = call(st)
    ctx, res = assemble_day(p.plan_state, NOW, None, D)
    last = max(it.end for it in res.plan.items if it.act or it.kind == "lunch")
    assert spare_minutes(res.plan, ctx) == ctx.end - last
    if p.addon_offer:
        assert "戻れます" not in p.addon_offer.sentence
        added = call(p.plan_state, p.addon_offer.action)
        assert rows(added)[:-1] == rows(p)
        assert not added.return_leg


def test_focus_is_respected_in_intake_probe():
    st = initial(["learn"], focus="ACT-0903")
    st.conditions.visit_date.value = date(2027, 2, 15)
    ctx, res = assemble_day(st, NOW, None, D)
    assert "ACT-0903" in {it.act.id for it in res.plan.items if it.act}
    shown = call(st)
    assert [(it.act.id, it.begin, it.end) for it in res.plan.items if it.act] == [
        (
            s.activity_id,
            int(s.start.split(":")[0]) * 60 + int(s.start.split(":")[1]),
            int(s.end.split(":")[0]) * 60 + int(s.end.split(":")[1]),
        )
        for s in shown.slots
        if s.activity_id
    ]


def test_offer_only_matches_chosen_values():
    # 選んだ価値（タグ1以上）に合わない寄り道は勧めない。のんびりだけの人に、価値の合わない体験を出さない
    p = call(initial(["rest"]))
    if p.addon_offer:
        assert D.value_tags[p.addon_offer.activity_id].get("rest", 0) >= 1
    p = call(initial(["rest", "view"]))
    assert p.addon_offer and max(D.value_tags[p.addon_offer.activity_id].get(v, 0) for v in ("rest", "view")) >= 1


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_addon_change_note_says_added_not_replaced(lang):
    p = call(initial(["rest", "view"]), lang=lang)
    added = call(p.plan_state, p.addon_offer.action, lang)
    name = D.activities[p.addon_offer.activity_id].name(lang)
    assert added.change_note.startswith("帰りに" if lang == "ja" else "Added") and name in added.change_note
    assert added.return_leg.time in added.change_note and "替えました" not in added.change_note
    # 日本語の返答は前の文に続ける（余計な空白・改行を入れない）
    if lang == "ja":
        assert "。" + p.addon_offer.sentence in plan_answer_text(p, lang=lang)
