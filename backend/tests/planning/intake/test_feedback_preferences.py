import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.schemas.plan import PlanPayload
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.planning_fakes import fair

INCIDENTS = json.loads((Path(__file__).parents[2] / "fixtures/preference_incidents.json").read_text())


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["v4"])
async def test_incident_add_keeps_existing_stops(name):
    shown = PlanPayload.model_validate(INCIDENTS[name])
    now = datetime(2026, 11, 10, 10, tzinfo=JST)
    t = PlanTurn(
        plan_payload=shown,
        user_text="Please add one more stop in the afternoon.",
        lang="en",
        now=now,
        weather=fair(shown.date, now=now),
    )
    p = await run_plan_day(PlanDayArgs(), t)
    assert set(activities(shown)) < set(activities(p)), p.change_note


@pytest.mark.parametrize(
    "text,expected",
    [
        ("人が多いところは少し苦手なので、もっと静かに過ごしたいです", ["quiet"]),
        ("I'm not very comfortable in crowded places, so I'd like a quieter day.", ["quiet"]),
        ("歩くのは少なめがいいです。景色をゆっくり眺めたい", ["less_walking", "scenery"]),
        ("I'd rather not walk much. I want to take my time enjoying the views.", ["less_walking", "scenery"]),
        ("せっかくなので地元のものをもっと味わいたいです", ["local_food"]),
        ("Since I'm here, I'd love to taste more of the local food.", ["local_food"]),
        ("子どもが飽きないか心配です", ["kids"]),
        ("I'm worried my kids might get bored.", ["kids"]),
        ("混んでいる所は避けたい", ["quiet"]),
        ("人混みは苦手です", ["quiet"]),
        ("somewhere less touristy", ["quiet"]),
        ("I prefer quiet places", ["quiet"]),
        ("あまり歩きたくない", ["less_walking"]),
        ("歩きは控えめがいい", ["less_walking"]),
        ("not too much walking", ["less_walking"]),
        ("Keep walking to a minimum", ["less_walking"]),
        ("郷土料理を食べたい", ["local_food"]),
        ("地元の料理が好き", ["local_food"]),
        ("I want to try local dishes", ["local_food"]),
        ("I prefer regional cuisine", ["local_food"]),
        ("子どもが楽しめるところがいい", ["kids"]),
        ("子供が退屈しないか心配", ["kids"]),
        ("I want to keep the children entertained", ["kids"]),
        ("I want places my kids enjoy", ["kids"]),
        ("静かな所はありますか？", []),
        ("Are there quieter places?", []),
        ("静かに過ごしたいわけではない", []),
        ("I don't want local food", []),
        ("「歩くのは少なめがいい」と言われました", []),
        ("Add a stop with views", []),
    ],
)
def test_rules(text, expected):
    from app.usecases.planning.run.preference_feedback import read_preferences

    assert read_preferences(text) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["v0", "s3"])
async def test_add_never_replaces_morning_or_lunch(name):
    shown = PlanPayload.model_validate(INCIDENTS[name])
    now = datetime(2026, 11, 10, 10, tzinfo=JST)
    t = PlanTurn(
        plan_payload=shown,
        user_text="Please add one more stop in the afternoon.",
        lang="en",
        now=now,
        weather=fair(shown.date, now=now),
    )
    p = await run_plan_day(PlanDayArgs(), t)
    assert set(activities(shown)) <= set(activities(p))
    assert any(s.lunch for s in p.slots)
    if set(activities(shown)) == set(activities(p)):
        assert "9:00–17:00" in p.change_note


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lang,text,keys",
    [
        ("ja", "人が多いところは少し苦手なので、もっと静かに過ごしたいです", ["quiet"]),
        ("en", "I'm not very comfortable in crowded places, so I'd like a quieter day.", ["quiet"]),
        ("ja", "歩くのは少なめがいいです。景色をゆっくり眺めたい", ["less_walking", "scenery"]),
        ("en", "I'd rather not walk much. I want to take my time enjoying the views.", ["less_walking", "scenery"]),
        ("ja", "せっかくなので地元のものをもっと味わいたいです", ["local_food"]),
        ("en", "Since I'm here, I'd love to taste more of the local food.", ["local_food"]),
        ("ja", "子どもが飽きないか心配です", ["kids"]),
        ("en", "I'm worried my kids might get bored.", ["kids"]),
    ],
)
async def test_feedback_then_add(lang, text, keys):
    import re

    from app.usecases.planning.run.preference_feedback import LABELS
    from tests.planning.edit.test_edit_ops import turn

    t = turn(text=text, lang=lang)
    chosen = next(iter(activities(t.plan_payload)))
    t.plan_payload.plan_state.day.edit_protected = [chosen]
    p = await run_plan_day(PlanDayArgs(), t)
    assert p.plan_state.preferences == keys
    assert chosen in activities(p)
    assert LABELS[lang][keys[0]] in p.change_note
    assert p.change_note.startswith("Got it —" if lang == "en" else LABELS[lang][keys[0]])
    assert not re.search(r"[ぁ-ん一-龥]", p.change_note) if lang == "en" else True
    if set(keys) & {"quiet", "less_walking", "kids"}:
        assert p.plan_state.day.pace == "slow"
    if set(keys) & {"less_walking", "kids"}:
        assert p.plan_state.conditions.effort.value == "easy"
    for k, v in {"quiet": "rest", "scenery": "view", "local_food": "local"}.items():
        if k in keys:
            assert p.plan_state.values[v].mean > 0
    if "local_food" in keys:
        assert p.plan_state.interests["food"].mean > 0
    assert PlanPayload.model_validate_json(p.model_dump_json()).plan_state.preferences == keys
    next_turn = turn(
        p,
        text="Please add one more stop in the afternoon." if lang == "en" else "午後にもう一か所入れてください",
        lang=lang,
    )
    after = await run_plan_day(PlanDayArgs(), next_turn)
    assert after.plan_state.preferences == keys
    assert set(activities(p)) <= set(activities(after))


def test_empty_and_duplicate_preferences():
    from app.schemas.plan import PlanState

    assert "preferences" not in PlanState().model_dump()
    assert PlanState(preferences=["quiet", "quiet"]).preferences == ["quiet"]


@pytest.mark.asyncio
async def test_feedback_never_calls_llm(monkeypatch):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.dialogue import intent_router
    from tests.planning.edit.test_edit_ops import turn

    async def forbidden(*args, **kwargs):
        pytest.fail("rules must precede LLM")

    monkeypatch.setattr(intent_router, "classify_intent", forbidden)
    t = turn(text="I'd rather not walk much. I want to take my time enjoying the views.", lang="en")
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": t.user_text}], plan_turn=t, settings=Settings(intent_llm_enabled=True)
        )
    ]
    assert any(e["event"] == "plan" for e in events)
    assert t.latest.plan_state.preferences == ["less_walking", "scenery"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,text",
    [
        ("j4_before_feedback", "人が多いところは少し苦手なので、もっと静かに過ごしたいです"),
        ("v4_before_feedback", "I'm not very comfortable in crowded places, so I'd like a quieter day."),
        ("v0_before_feedback", "I'd rather not walk much. I want to take my time enjoying the views."),
        ("x0_before_feedback", "I'd rather not walk much. I want to take my time enjoying the views."),
        ("j0_before_feedback", "歩くのは少なめがいいです。景色をゆっくり眺めたい"),
    ],
)
async def test_actual_feedback_rebuild_and_add(name, text):
    shown = PlanPayload.model_validate(INCIDENTS[name])
    now = datetime(2026, 11, 10, 10, tzinfo=JST)
    lang = "ja" if name.startswith("j") else "en"
    t = PlanTurn(plan_payload=shown, user_text=text, lang=lang, now=now, weather=fair(shown.date, now=now))
    p = await run_plan_day(PlanDayArgs(), t)
    chosen = set(shown.plan_state.pinned.values()) | set(shown.plan_state.day.edit_protected or [])
    assert chosen <= set(activities(p))
    assert p.plan_state.preferences
    for s in p.slots:
        if s.lunch:
            assert s.start <= "12:30", [(x.title, x.start, x.end) for x in p.slots]
    t = PlanTurn(
        plan_payload=p,
        user_text="Please add one more stop in the afternoon.",
        lang="en",
        now=now,
        weather=fair(shown.date, now=now),
    )
    after = await run_plan_day(PlanDayArgs(), t)
    assert p.plan_state.preferences == after.plan_state.preferences
    assert set(activities(p)) < set(activities(after)), after.change_note
    assert all(s.start <= "12:30" for s in after.slots if s.lunch)


@pytest.mark.asyncio
@pytest.mark.parametrize("confidence,expected", [(0.7, ["quiet"]), (0.69, [])])
async def test_llm_preference_threshold(monkeypatch, confidence, expected):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.dialogue import intent_router
    from app.usecases.dialogue.intent_router import Intent
    from tests.planning.edit.test_edit_ops import turn
    from tests.support.chat_fakes import ScriptedChatModel

    async def classify(*args, **kwargs):
        return Intent(intent="feedback", preference="quiet", confidence=confidence)

    monkeypatch.setattr(intent_router, "classify_intent", classify)
    t = turn(text="I prefer somewhere away from the bustle", lang="en")
    model = ScriptedChatModel(script=[{"content": "Understood."}])
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": t.user_text}],
            plan_turn=t,
            llm=model,
            settings=Settings(intent_llm_enabled=True, force_first_tool_call=False),
        )
    ]
    if expected:
        assert t.latest.plan_state.preferences == expected
        assert any(e["event"] == "intent_disagreement" and e["data"].get("adopted") == "llm" for e in events)
    else:
        assert not t.latest or not t.latest.plan_state.preferences


def test_snapshot_split_merge_keeps_preferences():
    from app.schemas.plan import PlanState
    from app.usecases.records.state_merge import merge_state, split_state

    state = PlanState(preferences=["quiet", "less_walking"])
    prefs, conv = split_state(state)
    assert merge_state(conv, prefs).preferences == state.preferences


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["ja", "en"])
async def test_same_itinerary_is_honest(lang):
    from tests.planning.edit.test_edit_ops import turn

    t = turn(text="somewhere less touristy", lang=lang)
    p = await run_plan_day(PlanDayArgs(), t)
    t = turn(p, text="somewhere less touristy", lang=lang)
    again = await run_plan_day(PlanDayArgs(), t)
    assert [(s.activity_id, s.start, s.end) for s in again.slots] == [(s.activity_id, s.start, s.end) for s in p.slots]
    assert ("already reflects" if lang == "en" else "すでに") in again.change_note


@pytest.mark.asyncio
async def test_stream_add_after_rejected_rebuild_has_fresh_reply():
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.chat_fakes import ScriptedChatModel

    shown = PlanPayload.model_validate(INCIDENTS["v4"])
    now = datetime(2026, 11, 10, 10, tzinfo=JST)
    t = PlanTurn(
        plan_payload=shown,
        user_text="Please add one more stop in the afternoon.",
        lang="en",
        now=now,
        weather=fair(shown.date, now=now),
    )
    model = ScriptedChatModel(script=[])
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": t.user_text}],
            plan_turn=t,
            llm=model,
            settings=Settings(intent_llm_enabled=False),
        )
    ]
    assert set(activities(shown)) < set(activities(t.latest))
    assert any(e["event"] == "plan" for e in events)
    assert "chosen stop" not in t.latest.change_note


def test_preference_factors_use_existing_penalties():
    from dataclasses import replace

    from app.schemas.plan import PlanState
    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.core.scoring import penalty
    from tests.planning.edit.test_planning_edit_engine import DAY, NOW, D

    st = PlanState()
    st.conditions.visit_date.value = DAY
    act = next(iter(D.activities.values()))
    crowd = replace(act, raw={**act.raw, "crowding": [{"level": "C4_peak", "period": "お盆"}]})
    ctx = PlanContext.build(D, st, NOW, fair(DAY, now=NOW))
    base = penalty(crowd, ctx, [], False)
    st.preferences = ["quiet"]
    ctx = PlanContext.build(D, st, NOW, fair(DAY, now=NOW))
    assert penalty(crowd, ctx, [], False) < base
    st.preferences = ["kids"]
    ctx = PlanContext.build(D, st, NOW, fair(DAY, now=NOW))
    short = replace(act, difficulty=1, dmax=30)
    long = replace(act, difficulty=2, dmax=120)
    assert penalty(short, ctx, [], False) > penalty(long, ctx, [], False)


@pytest.mark.asyncio
async def test_local_food_selects_local_lunch():
    from tests.planning.edit.test_edit_ops import turn
    from tests.planning.edit.test_planning_edit_engine import D

    t = turn(text="郷土料理を食べたい", lang="ja")
    p = await run_plan_day(PlanDayArgs(), t)
    lunches = [s for s in p.slots if s.lunch and s.lunch.spot_id]
    assert lunches
    from app.usecases.planning.core.lunch import local_food

    assert set(activities(t.plan_payload)) == set(activities(p))
    if not all(local_food(D.lunch_spots[s.lunch.spot_id]) for s in lunches):
        assert "地元の料理を確認できた昼食先は見つかりませんでした" in p.change_note


@pytest.mark.parametrize(
    "text",
    [
        "I don't need a quieter day",
        "静かな所ではなく賑やかな所が好き",
        "Someone said 'I prefer quiet places'.",
        "静かな場所が好きではありません",
        "景色を眺めたくない",
        "I wouldn't like local food",
    ],
)
def test_negative_or_quoted_feedback(text):
    from app.usecases.planning.run.preference_feedback import read_preferences

    assert read_preferences(text) == []


@pytest.mark.asyncio
async def test_preferences_survive_repository_save_and_reload():
    from datetime import timezone

    from app.crud.repos_memory import MemoryRepos
    from app.usecases.accounts import accounts
    from app.usecases.records import conversations, snapshot_store, turn_prep
    from tests.planning.edit.test_edit_ops import turn

    repos = MemoryRepos()
    now = datetime.now(UTC)
    user, _ = await accounts.register(repos, "Preference regression", "en", now)
    conv = await conversations.create_conversation(repos, user)
    t = turn(text="I'd rather not walk much. I want to take my time enjoying the views.", lang="en")
    payload = await run_plan_day(PlanDayArgs(), t)
    await snapshot_store.save_snapshot(repos, user.id, conv.id, payload, "chat", None, None)
    restored, snapshot = await snapshot_store.current_state(repos, user.id, conv.id)
    assert restored.preferences == ["less_walking", "scenery"]
    assert PlanPayload.model_validate(snapshot.payload).plan_state.preferences == restored.preferences


@pytest.mark.asyncio
async def test_preference_adoption_event_is_saved(monkeypatch):
    from datetime import timezone

    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.routers import chat
    from app.usecases.accounts import accounts
    from app.usecases.records import conversations, snapshot_store, turn_prep

    detail = {"keys": ["quiet"], "source": "rule"}

    async def stream(*args, **kwargs):
        yield {"event": "preference_adopted", "data": detail}
        yield {"event": "token", "data": {"text": "Got it."}}
        yield {"event": "done", "data": dict(finish_reason="stop", citations=[], tool_calls=0, context_chars_used=0)}

    monkeypatch.setattr(chat, "stream_chat_turn", stream)
    repos = MemoryRepos()
    now = datetime.now(UTC)
    user, _ = await accounts.register(repos, "Event regression", "en", now)
    prep = await turn_prep.prepare_turn(repos, user, None, "somewhere less touristy", now)
    chunks = [c async for c in chat._sse_stream(repos, prep, Settings())]
    assert all("preference_adopted" not in c for c in chunks)
    assert [e.data for e in await repos.list_events(user.id) if e.kind == "preference_adopted"] == [detail]


def test_reviews_are_not_scenery_feedback():
    from app.usecases.planning.run.preference_feedback import read_preferences

    assert read_preferences("I like reading reviews") == []


LIVE = json.loads((Path(__file__).parents[2] / "fixtures/preference_live.json").read_text())


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["en1", "ja2"])
async def test_live_quiet_add_walking(name):
    log = LIVE[name]
    lang = "ja" if name == "ja2" else "en"
    shown = PlanPayload.model_validate(log[4]["plan"])
    now = datetime(2026, 11, 10, 10, tzinfo=JST)
    for index in (5, 6, 7):
        before = shown
        turn = PlanTurn(
            plan_payload=shown, user_text=log[index]["user"], lang=lang, now=now, weather=fair(shown.date, now=now)
        )
        shown = await run_plan_day(PlanDayArgs(), turn)
        if index == 5:
            assert len(activities(shown)) == 2
            assert ("slowed the pace" if lang == "en" else "立ち寄りを絞って") in shown.change_note
            assert ("Back at 14:25." if lang == "en" else "帰着は14:25です。") in shown.change_note
            assert "(back at" not in shown.change_note and "（帰着" not in shown.change_note
            assert "ACT-0901" not in activities(shown)
            assert "ACT-1002" in activities(shown)
            assert ("materials report crowding" if lang == "en" else "混雑の資料") not in shown.change_note
        if index == 7:
            assert "ACT-0901" not in activities(shown)
            from tests.planning.edit.test_planning_edit_engine import D

            for aid in activities(before):
                a = D.activities[aid]
                from app.usecases.planning.run.preference_feedback import walk_reason

                if walk_reason(a) is None:
                    assert aid in activities(shown)
            if set(activities(before)) - set(activities(shown)):
                assert ("walk of about 2 hours" if lang == "en" else "約2時間歩く体験") in shown.change_note
                assert "walking difficulty or duration" not in shown.change_note


@pytest.mark.asyncio
@pytest.mark.parametrize("confidence", [0.7, 0.69, None])
async def test_interest_no_change_uses_intent_fallback(monkeypatch, confidence):
    from app.usecases.dialogue import intent_router

    calls = []

    async def classify(*args, **kwargs):
        calls.append(args)
        return (
            intent_router.Intent(intent="feedback", preference="local_food", confidence=confidence)
            if confidence is not None
            else None
        )

    monkeypatch.setattr(intent_router, "classify_intent", classify)
    shown = PlanPayload.model_validate(LIVE["en3"][4]["plan"])
    now = datetime(2026, 11, 10, 10, tzinfo=JST)
    turn = PlanTurn(
        plan_payload=shown,
        user_text="We love sampling the everyday dishes of this region.",
        lang="en",
        now=now,
        weather=fair(shown.date, now=now),
    )
    result = await run_plan_day(
        PlanDayArgs(
            interest_changes=[{"tag": "food", "direction": "like", "strength": "strong", "evidence": turn.user_text}]
        ),
        turn,
    )
    assert calls
    assert ("local_food" in result.plan_state.preferences) == (confidence == 0.7)
    if confidence != 0.7:
        assert [(s.activity_id, s.start, s.end) for s in result.slots] == [
            (s.activity_id, s.start, s.end) for s in shown.slots
        ]


def test_live_local_food_wording():
    from app.usecases.planning.run.preference_feedback import read_preferences

    assert read_preferences(LIVE["en3"][5]["user"]) == ["local_food"]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["en1", "ja2"])
async def test_recorded_added_stop_conflict_is_explained(name):
    log = LIVE[name]
    shown = PlanPayload.model_validate(log[6]["plan"])
    now = datetime(2026, 11, 10, 10, tzinfo=JST)
    lang = "ja" if name == "ja2" else "en"
    turn = PlanTurn(plan_payload=shown, user_text=log[7]["user"], lang=lang, now=now, weather=fair(shown.date, now=now))
    result = await run_plan_day(PlanDayArgs(), turn)
    assert "ACT-0901" not in activities(result)
    assert "ACT-0604" in activities(result)
    assert ("walk of about 2 hours" if lang == "en" else "約2時間歩く体験") in result.change_note


def test_walking_criterion_is_on_foot_only():
    from app.usecases.planning.run.preference_feedback import duration_text, kids_conflict, walk_reason
    from tests.planning.edit.test_planning_edit_engine import D

    assert walk_reason(D.activities["ACT-0311"]) is None  # 牡蠣の体験: farm_food・120分
    assert walk_reason(D.activities["ACT-0604"]) is None  # レンタサイクル: cycling_drive
    assert walk_reason(D.activities["ACT-0901"]) == "duration"  # nature_observation・L1・F2・120分
    assert walk_reason(D.activities["ACT-0141"]) == "demanding"  # hiking_mountaineering・L4
    assert kids_conflict(D.activities["ACT-0311"])  # 子どもは古い基準のまま
    assert not kids_conflict(D.activities["ACT-0604"])
    assert [duration_text(m, True) for m in (60, 120, 90)] == ["1 hour", "2 hours", "90 minutes"]
    assert [duration_text(m, False) for m in (120, 90)] == ["2時間", "90分"]


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["en", "ja"])
async def test_chosen_oyster_experience_is_not_a_walking_conflict(lang):
    shown = PlanPayload.model_validate(LIVE["en1"][6]["plan"])
    assert "ACT-0311" in activities(shown)
    now = datetime(2026, 11, 10, 10, tzinfo=JST)
    turn = PlanTurn(plan_payload=shown, user_text="x", lang=lang, now=now, weather=fair(shown.date, now=now))
    from app.usecases.planning.run.preference_feedback import rebuild_preferences
    from tests.planning.edit.test_planning_edit_engine import D

    result = rebuild_preferences(turn, ["less_walking"], D)
    assert "ACT-0311" in activities(result)
    assert "ACT-0604" in activities(result) and "ACT-0901" not in activities(result)
    note = result.change_note
    assert ("walk of about 2 hours" if lang == "en" else "約2時間歩く体験") in note
    assert "because you chose it" not in note and "あなたが選んだ" not in note
