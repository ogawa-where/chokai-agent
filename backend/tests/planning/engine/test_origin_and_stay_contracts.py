"""Pure contracts, with persistence tested through MemoryRepos."""

import asyncio
import re
from datetime import date, datetime, timedelta

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import LatLon, Origin, PlanAction, PlanState
from app.usecases.planning.apply.stay import parse_stay
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.origin import device_origin, resolve_place
from app.usecases.planning.core.travel import origin_minutes, round5
from app.usecases.planning.core.verify import assemble_day, verify_plan
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.intake_cards import first_premise, premise_line
from tests.support.planning_fakes import fair, state

D = get_planning_data()
NOW = datetime(2026, 10, 26, 12, 1, tzinfo=JST)
DAY = NOW.date()
JA = re.compile(r"[ぁ-ヺ一-龯]")


def initial(day=DAY):
    st = state(day)
    st.intake = True
    st.asked = ["voi", "values", "experience"]
    return st


def call(st, action=None, now=NOW, lang="ja"):
    return plan(st, now, fair(st.conditions.visit_date.value or DAY), action, D, lang)


def chip(cid):
    return PlanAction(kind="chip", chip_id=cid)


@pytest.mark.parametrize(
    "text,choice,start",
    [
        ("3時間くらい", "180", None),
        ("2時間", "120", None),
        ("1時間半", "90", None),
        ("半日", "240", None),
        ("午前だけ", "am", None),
        ("午前中", "am", None),
        ("午後だけ", "pm", None),
        ("午後から", "pm", None),
        ("日の入りまで", "full", None),
        ("夕方まで", "full", None),
        ("一日", "full", None),
        ("1日中", "full", None),
        ("3 hours", "180", None),
        ("half a day", "240", None),
        ("morning only", "am", None),
        ("afternoon", "pm", None),
        ("until sunset", "full", None),
        ("all day", "full", None),
        ("until evening", "full", None),
        ("9時から3時間", "180", 540),
        ("３時間くらい", "180", None),
        ("1.5 hours", "90", None),
    ],
)
def test_parse(text, choice, start):
    parsed = parse_stay(text)
    assert parsed.chip_id == "stay:" + choice and parsed.start == start


@pytest.mark.parametrize(
    "text",
    ["3人で", "8時から", "明日3時間", "象潟で3時間", "3時間ですか？", "0時間", "25時から3時間", "3 hours tomorrow"],
)
def test_parse_negative(text):
    assert parse_stay(text) is None


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("day", [DAY, DAY + timedelta(days=1)])
def test_stay_question(day, lang):
    p = call(initial(day), lang=lang)
    assert p.status == "need_question" and p.question.key == "stay"
    expected = ["180", "240", "full", "custom"] if day == DAY else ["full", "from600", "am", "pm", "custom"]
    assert [o.action.chip_id for o in p.question.options] == ["stay:" + v for v in expected]
    assert ("12時10分" in p.question.text if lang == "ja" else "12:10" in p.question.text) if day == DAY else True
    if lang == "en":
        assert not JA.search(p.question.text + "".join(o.label for o in p.question.options))


def test_answer_time_and_ack_cap_custom():
    p = call(initial())
    later = NOW.replace(hour=13, minute=21)
    p = call(p.plan_state, chip("stay:180"), now=later)
    assert p.plan_state.conditions.start_time.value == 810
    assert p.plan_state.conditions.end_time.value == 990
    assert p.question.key == "origin" and "13時半から3時間" in p.question.text
    capped = call(initial(), chip("stay:240"), now=NOW.replace(hour=14))
    assert "日の入り（" in capped.question.text and capped.plan_state.conditions.end_time.value < 1020
    custom = call(initial(), chip("stay:custom"))
    assert custom.status == "need_time" and custom.time_chips
    flow_a = initial()
    flow_a.asked.remove("voi")
    assert call(flow_a).status == "need_time"


def test_past_and_repick_and_rounding():
    st = state(DAY, start_time=540)
    p = call(st)
    assert p.question.key == "start_past" and "9時はもう過ぎています" in p.question.text
    again = call(p.plan_state)
    assert not again.question or again.question.key != "start_past"
    now = call(p.plan_state, chip("time:now"))
    assert now.departure is None
    assert min(s.start for s in now.slots) >= "12:10"
    repick = call(p.plan_state, chip("time:repick"))
    assert repick.status == "need_time"
    close = call(state(DAY, start_time=720))
    assert not close.question or close.question.key != "start_past"


def test_origin_question_device_unavailable_and_resolution():
    p = call(initial(), chip("stay:180"))
    assert p.question.key == "origin"
    p = call(p.plan_state, chip("origin:here_unavailable"))
    assert "現在地が分かりません" in p.question.text
    assert all(o.action.chip_id != "origin:here" for o in p.question.options)
    for text in ["道の駅象潟", "象潟", "にかほ市", "Michi-no-Eki Kisakata"]:
        assert resolve_place(text, D)
    assert resolve_place("unknown place", D) is None
    st = initial()
    device_origin(st, LatLon(lat=39.12345, lon=139.98765), "ja")
    assert st.origin.lat == 39.12 and st.origin.status == "device"
    old = st.origin.model_copy()
    device_origin(st, LatLon(lat=40, lon=140), "ja")
    assert st.origin == old
    p = call(st, chip("stay:180"))
    assert p.question.key == "party"
    assert "現在地から" in premise_line(p.plan_state, D)


@pytest.mark.parametrize("return_trip", [True, False])
def test_origin_schedule_and_travel_note(return_trip):
    st = state(DAY + timedelta(days=1), start_time=540)
    st.origin = resolve_place("道の駅象潟", D)
    st.origin.return_trip = return_trip
    p = call(st)
    assert p.status == "ok" and p.departure.time == "9:00"  # 行程の時刻と同じ書き方（9:45 と並ぶ）
    located = [s for s in p.slots if s.activity_id or (s.lunch and s.lunch.spot_id)]
    first = located[0]
    site = (
        D.activities[first.activity_id].first_site if first.activity_id else D.lunch_spots[first.lunch.spot_id].site_id
    )
    m = round5(origin_minutes(D, st.origin, site)[0])
    h, minute = map(int, first.start.split(":"))
    assert h * 60 + minute >= 540 + m and first.travel_minutes == m
    assert bool(p.return_leg) == return_trip
    ctx, res = assemble_day(st, NOW, fair(st.conditions.visit_date.value), D)
    assert verify_plan(res.plan, ctx) == []
    if return_trip:
        h, m = map(int, p.return_leg.time.split(":"))
        assert h * 60 + m <= ctx.end
    assert p.travel_note and "\n" not in p.travel_note
    assert not any("移動時間" in n or "線と移動" in n for n in p.notes)


def test_pure_and_privacy():
    st = initial()
    before = st.model_copy(deep=True)
    assert call(st) == call(st) and st == before
    assert Origin(kind="place", label="test", lat=39.12345, lon=140.12345).lat == 39.12
    assert Origin(kind="station", label="test", lat=39.12345, lon=140.12345).lat == 39.12345
    st.origin = None
    device_origin(st, LatLon(lat=0, lon=0), "ja")
    assert st.origin is None


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_shortcuts_and_reply_language(lang):
    from app.core.settings import Settings
    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.planning.run.pending_answers import pending_intake_action
    from app.usecases.planning.run.run_plan_day import answer_pending_intake
    from app.usecases.planning.write.answer_text import plan_answer_text

    async def run():
        p = call(initial(), lang=lang)
        turn = PlanTurn(
            plan_payload=p,
            user_text="3 hours" if lang == "en" else "3時間くらい",
            now=NOW,
            weather=fair(DAY),
            lang=lang,
        )
        p = await answer_pending_intake(turn, Settings())
        assert p.question.key == "origin" and p.plan_state.conditions.start_time.value == 730
        assert pending_intake_action(p, "明日、象潟", lang, DAY) is None
        turn = PlanTurn(
            plan_payload=p,
            user_text="Michi-no-Eki Kisakata" if lang == "en" else "道の駅象潟",
            now=NOW,
            weather=fair(DAY),
            lang=lang,
        )
        p = await answer_pending_intake(turn, Settings())
        assert p.plan_state.origin.ref == "ORG-0001" and p.question.key == "party"
        if lang == "en":
            assert not JA.search(p.question.text)
        st = state(DAY + timedelta(days=1), start_time=540)
        st.origin = p.plan_state.origin
        done = call(st, lang=lang)
        text = plan_answer_text(done, lang=lang)
        assert done.travel_note not in text

    asyncio.run(run())


def test_snapshot_events_and_post_answer(monkeypatch):
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import conversations, plan_action, snapshot_store

    async def build(st, action=None, **kwargs):
        return call(st, action, now=kwargs.get("now", NOW), lang=kwargs.get("lang", "ja"))

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("stay_user", "User", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        shown = call(initial())
        await snapshot_store.save_snapshot(repos, user.id, conv.id, shown, "chat", None, None)
        result = await plan_action.apply_plan_action(repos, user, conv.id, None, NOW, Settings(), answer="3時間くらい")
        assert result.payload.question.key == "origin"
        event = next(e for e in repos._events if e.kind == "stay_length_set")
        assert event.data == {"choice": "text", "start": 730, "end": 910, "capped": False}
        result = await plan_action.apply_plan_action(
            repos,
            user,
            conv.id,
            PlanAction(kind="set_condition", key="origin", value="here:39.12345,139.98765"),
            NOW,
            Settings(),
        )
        event = next(e for e in repos._events if e.kind == "origin_set")
        assert event.data["lat"] == 39.12 and event.data["lon"] == 139.99 and event.data["via"] == "tap"
        p = call(state(DAY, start_time=540))
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        event = next(e for e in repos._events if e.kind == "start_time_past_asked")
        assert event.data == {"stated": 540, "now": 730}

    asyncio.run(run())


def test_uncombined_decision_and_no_car_note():
    from app.schemas.plan import Interest

    st = state(DAY + timedelta(days=1), start_time=540)
    st.interests = {
        tag: Interest(mean=2, n=1, status="confirmed") for tag in ("mountain", "water", "faith_history", "food")
    }
    p = call(st)
    assert any(d.key == "uncombined" for d in p.decisions)
    assert not any("一緒に組める" in n for n in p.notes)
    assert any(c.id.startswith("focus:") for c in p.chips)
    st.conditions.has_car.value = False
    p = call(st)
    if p.status == "ok":
        assert p.travel_note.count("車なし") == 1
        assert not any("車なし" in n for n in p.notes)


def test_explicit_origin_in_a_longer_utterance_and_precomputed_leg():
    from dataclasses import replace

    from app.usecases.planning.core.origin import stated_origin

    assert stated_origin("明日、道の駅象潟から出発して滝へ行く", D).ref == "ORG-0001"
    assert stated_origin("Start from Michi-no-Eki Kisakata tomorrow", D, "en").ref == "ORG-0001"
    origin = resolve_place("道の駅おおうち", D)
    site = next(iter(D.sites))
    assert origin_minutes(replace(D, travel={(origin.ref, site): 37}), origin, site) == (37, False)
    assert origin_minutes(replace(D, travel={}), origin, site)[1]
    origin = resolve_place(site, D)
    assert origin_minutes(D, origin, site) == (0, False)


def test_final_reply_ack_and_custom_after_a_stay_answer():
    from app.usecases.planning.write.answer_text import plan_answer_text

    st = initial()
    st.asked += ["party", "has_car", "effort", "interest", "origin"]
    st.origin = resolve_place("道の駅象潟", D)
    p = call(st, chip("stay:240"), now=NOW.replace(hour=14))
    assert p.status == "ok"
    assert plan_answer_text(p).count("日の入り（") == 1
    custom = call(p.plan_state, chip("stay:custom"))
    assert custom.status == "need_time"
    late = call(initial(), chip("stay:240"), now=NOW.replace(hour=16, minute=11))
    assert late.status == "day_over" and "日の入り（" in plan_answer_text(late)


def test_device_event_and_premise_are_durable(monkeypatch):
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import conversations, plan_action, snapshot_store

    async def build(st, action=None, **kwargs):
        return call(st, action)

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("device36", "User", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        st = initial()
        st.asked += ["party", "has_car", "effort", "interest"]
        await snapshot_store.save_snapshot(repos, user.id, conv.id, call(st), "chat", None, None)
        result = await plan_action.apply_plan_action(
            repos, user, conv.id, chip("stay:180"), NOW, Settings(), here=LatLon(lat=39.12345, lon=139.98765)
        )
        assert result.payload.status == "ok"
        assert "現在地から出発" in result.reply_message
        assert "premise:origin" in result.snapshot.state["asked"]
        event = next(e for e in repos._events if e.kind == "origin_set")
        assert event.data["via"] == "device" and event.data["lat"] == 39.12
        assert any(e.kind == "premise_shown" and "origin" in e.data["keys"] for e in repos._events)

    asyncio.run(run())


def test_waiting_before_first_activity_starts_after_origin_travel():
    from app.usecases.planning.core.assemble import Item, finish
    from app.usecases.planning.core.plan_context import PlanContext

    st = state(DAY + timedelta(days=1), start_time=540)
    st.origin = resolve_place("道の駅象潟", D)
    ctx = PlanContext.build(D, st, NOW, None)
    act = (
        next(a for a in D.activities.values() if a.first_site == st.origin.ref)
        if st.origin.ref in D.sites
        else next(iter(D.activities.values()))
    )
    minutes = round5(origin_minutes(D, st.origin, act.first_site)[0])
    begin = 540 + minutes + 90
    rows = finish([Item(0, 1, act=act, begin=begin, end=begin + 30)], ctx)
    wait = rows[0]
    assert wait.kind == "free" and wait.begin == 540 + minutes and wait.end == begin
    assert wait.end - wait.begin == 90


@pytest.mark.parametrize("lang,want", [("ja", "道の駅おおうちから"), ("en", "Roadside Station Ouchi Poporokko")])
def test_origin_answer_is_acknowledged(lang, want):
    # 出発地を答えたあとの返答が「では、そのまま進めます。」だった
    p = call(initial(), chip("stay:180"), lang=lang)
    p = call(p.plan_state, chip("origin:ORG-0006"), lang=lang)
    assert p.question.key == "party"
    assert want in p.question.text and "そのまま進めます" not in p.question.text
    if lang == "en":
        assert not JA.search(p.question.text)


def test_time_now_rounding_matches_question_and_trailing_free_hidden_with_return():
    st = initial()
    st.origin = Origin(kind="station", ref="ORG-0006", label="道の駅おおうち", lat=39.4430244, lon=140.0894962)
    st.asked += ["stay", "start_time", "origin", "party", "has_car", "effort", "interest"]
    st.conditions.start_time.value, st.conditions.start_time.status = 760, "confirmed"
    st.prompted_time = True
    p = call(st)
    assert p.status == "ok" and p.return_leg
    assert p.slots[-1].kind != "free"  # 帰る日は最後の自由時間を出さない（帰着の時刻と食い違う）


def test_current_location_next_to_a_station_uses_its_road_table():
    here = Origin(kind="here", label="現在地", lat=39.44, lon=140.09)
    station = Origin(kind="station", ref="ORG-0006", label="道の駅おおうち", lat=39.4430244, lon=140.0894962)
    for site in ("SITE-0001", "SITE-0047"):
        m_here, _ = origin_minutes(D, here, site)
        m_station, _ = origin_minutes(D, station, site)
        assert abs(m_here - m_station) <= 5


def test_stated_end_time_is_not_replaced_by_the_stay_question():
    # 「明後日、15時までに帰りたい」に「一日」の札が答えられ、終わり 15:00 が日の入りに置き換わった
    st = initial(DAY + timedelta(days=2))
    st.conditions.end_time.value, st.conditions.end_time.status = 900, "confirmed"
    p = call(st)
    assert p.status == "need_time"
    assert p.plan_state.conditions.end_time.value == 900


def test_date_change_after_stay_asks_time_again():
    # プランのあと「やっぱり明日」で、前の日の滞在の時刻のまま組んでいた
    p = call(initial(), chip("stay:180"))
    p = call(p.plan_state, chip("origin:ORG-0006"))
    st = p.plan_state
    st.asked += ["party", "has_car", "effort", "interest", "intake_done"]
    p = call(st, PlanAction(kind="set_condition", key="visit_date", value=(DAY + timedelta(days=1)).isoformat()))
    assert p.status == "need_time"
    assert p.plan_state.conditions.start_time.status == "default"


@pytest.mark.parametrize("hour", range(9, 16))
@pytest.mark.parametrize("template", ["{}時から", "{}時から日の入りまで", "{}時から夕方まで", "from {}"])
def test_from_hour(hour, template):
    assert parse_stay(template.format(hour)).chip_id == f"stay:from{hour * 60}"


def test_today_parsing_is_unchanged():
    assert parse_stay("10時から", today=True) is None
    assert parse_stay("from 10 am", today=True) is None
    assert parse_stay("10時から夕方まで", today=True).end == 1020
    assert parse_stay("9時から3時間").chip_id == "stay:180"


@pytest.mark.parametrize(
    "lang,label,ack",
    [("ja", "10時から（日の入りまで）", "10時からですね。"), ("en", "From 10 am (to sunset)", "From 10 am, then.")],
)
def test_from600_question_and_answer(lang, label, ack):
    st = initial(DAY + timedelta(days=1))
    p = call(st, lang=lang)
    assert len(p.question.options) == 5
    assert [o.label for o in p.question.options] == (
        ["一日（9時〜日の入り）", label, "午前だけ（9時〜13時）", "午後だけ（13時〜日の入り）", "時間で決める"]
        if lang == "ja"
        else [
            "All day (9 am to sunset)",
            label,
            "Morning only (9 am to 1 pm)",
            "Afternoon only (1 pm to sunset)",
            "Choose times",
        ]
    )
    p = call(p.plan_state, chip("stay:from600"), lang=lang)
    assert p.plan_state.conditions.start_time.value == 600
    assert p.plan_state.conditions.end_time.value is None
    assert ack in p.question.text
    assert p.plan_state.history[-1].target == "from600"


@pytest.mark.parametrize("minutes", [540, 555, 900])
def test_generic_from(minutes):
    p = call(initial(DAY + timedelta(days=1)), chip(f"stay:from{minutes}"))
    assert p.plan_state.conditions.start_time.value == minutes


@pytest.mark.parametrize("choice", ["from480", "from901", "fromx"])
def test_invalid_from(choice):
    from app.usecases.planning.apply.preferences import ActionError
    from app.usecases.planning.apply.stay import apply_stay

    with pytest.raises(ActionError):
        apply_stay(initial(), choice, NOW, D, None, "ja")


@pytest.mark.parametrize("text", ["from 10 am", "１０時から", "10時からお願いします"])
def test_from600_variants(text):
    assert parse_stay(text).chip_id == "stay:from600"


@pytest.mark.parametrize("typed", [False, True])
def test_from600_event_and_export(monkeypatch, typed):
    import json
    from types import SimpleNamespace

    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import conversations, plan_action, snapshot_store
    from app.usecases.records.experiment_export import event_rows

    async def build(st, action=None, **kwargs):
        return call(st, action)

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("from37", "User", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        shown = call(initial(DAY + timedelta(days=1)))
        await snapshot_store.save_snapshot(repos, user.id, conv.id, shown, "chat", None, None)
        result = await plan_action.apply_plan_action(
            repos,
            user,
            conv.id,
            None if typed else chip("stay:from600"),
            NOW,
            Settings(),
            answer="10時から" if typed else None,
        )
        assert result.payload.plan_state.conditions.start_time.value == 600
        event = next(e for e in repos._events if e.kind == "stay_length_set")
        assert event.data == {"choice": "from600", "start": 600, "end": None, "capped": False}
        rows = event_rows(SimpleNamespace(user=user, events=[event], snapshots=[]))
        assert json.loads(rows[0]["detail"]) == event.data

    asyncio.run(run())
