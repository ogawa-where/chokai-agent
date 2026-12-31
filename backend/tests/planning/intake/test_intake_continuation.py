"""聞き取り・組めない日の継続。"""

from datetime import date, datetime

import pytest

from app.usecases.planning.core.dates import JST
from app.usecases.planning.run.run_plan_day import answer_pending_intake
from app.usecases.planning.write.answer_text import plan_answer_text
from tests.planning.intake.test_intake_remainder import DATA, Talk
from tests.support.planning_fakes import fair

NOW = datetime(2026, 10, 31, 8, tzinfo=JST)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lang,first,correction,word",
    [
        ("ja", "鳥海山のぼりたい", "いや、やっぱ海のほうがいいかも", "海のほうですね"),
        ("en", "I want to hike in the mountains", "Actually, the sea instead", "Sea"),
        ("ja", "鳥海山のぼりたい", "山じゃなくて海がいい", "海"),
        ("en", "I want to hike in the mountains", "The sea instead", "Sea"),
    ],
)
async def test_correction_replaces_interest(lang, first, correction, word):
    t = Talk(lang, now=NOW)
    await t.say(first)
    await t.say(correction)
    assert "mountain" not in t.shown.plan_state.interests
    assert "water" in t.shown.plan_state.interests
    assert word.lower() in t.bubble.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,text,word", [("ja", "ひるから", "12時から"), ("en", "from noon", "12:00")])
async def test_time_ack_before_next_question(lang, text, word):
    t = Talk(lang, now=NOW)
    for s in (
        ["ちょうかいさんあたりであそびたい", "あした", "ともだち3にん、くるまなし", "遊佐駅から"]
        if lang == "ja"
        else ["nature", "tomorrow", "4 people, no car", "from Yuza Station"]
    ):
        await t.say(s)
    await t.say(text)
    assert word in t.bubble


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lang,text,ack",
    [
        ("en", "nature, quiet places", "Nature and quiet places — got it."),
        ("ja", "自然、静かな場所", "自然と静かな場所ですね。"),
    ],
)
async def test_nature_quiet_is_users_words_and_nature_first(lang, text, ack):
    t = Talk(lang, now=NOW)
    await t.say("any good day trip here" if lang == "en" else "なんかいい感じのプランつくって")
    await t.say(text)
    assert ack in t.bubble
    assert "out of season" not in t.bubble
    a = DATA.activities[t.shown.question.options[0].activity_id]
    assert a.primary_tag in ("wetland_forest", "water")


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,text", [("ja", "わからん"), ("en", "up to you")])
async def test_unsure_does_not_invent_mountain_season(lang, text):
    t = Talk(lang, now=NOW)
    await t.say("なんかいい感じのプランつくって" if lang == "ja" else "any good day trip here")
    await t.say(text)
    assert "季節外" not in t.bubble and "out of season" not in t.bubble


from tests.planning.engine.test_chat_plan import _sse
from tests.support.chat_fakes import ScriptedChatModel, store


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("model_calls_plan", [False, True])
def test_chat_no_plan_dialogue(monkeypatch, store, lang, model_calls_plan):
    """/chat + MemoryRepos: real sequence, including a factual detour and both model routes."""
    import asyncio

    from fastapi.testclient import TestClient

    from app.core.settings import Settings, get_settings
    from app.core.startup import set_repos
    from app.crud.repos_memory import MemoryRepos
    from app.main import create_app
    from app.routers import chat as router
    from app.schemas.plan import PlanAction, PlanPayload
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.planning.run.engine import plan

    repos = MemoryRepos()
    set_repos(repos)
    box = {}
    settings = Settings(
        question_writer=False,
        answer_check_enabled=False,
        caveats_enabled=False,
        intake_questions=True,
        intake_voi=True,
        intake_agent_questions=True,
        experience_options=True,
    )
    original = answer_pending_intake

    async def pending(turn, settings):
        # Exercise the actual plan_day tool route as well as the shortcut route.
        if turn.user_text in ("しっかり歩けます", "active"):
            return None
        if model_calls_plan and turn.plan_payload and turn.plan_payload.status == "no_plan":
            return None
        return await original(turn, settings)

    monkeypatch.setattr("app.usecases.chat_turn.dialogue_replies.answer_pending_intake", pending)

    def real_stream(messages, **kwargs):
        pt = kwargs["plan_turn"]
        pt.now = NOW
        pt.weather = fair(date(2026, 11, 2), now=NOW)
        return stream_chat_turn(messages, llm=box["llm"], store=store, **kwargs)

    monkeypatch.setattr(router, "stream_chat_turn", real_stream)

    async def no_title(*args, **kwargs):
        pass

    monkeypatch.setattr(router, "retitle", no_title)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        client = TestClient(app)
        assert (
            client.post("/auth/register", json={"display_name": "test"}, headers={"Accept-Language": lang}).status_code
            == 201
        )
        cid = None

        def say(text, factual=False):
            nonlocal cid
            box["llm"] = ScriptedChatModel(
                script=(
                    [{"content": "Bears live in this area." if lang == "en" else "クマが生息する地域です。"}]
                    if factual
                    else [{"tool_calls": [{"name": "plan_day", "args": {}, "id": "p"}]}, {"content": "old reply"}]
                )
            )
            if text in ("しっかり歩けます", "active"):
                import json

                box["llm"] = ScriptedChatModel(
                    script=[{"content": json.dumps({"like": [{"value": "move", "evidence": text}], "dislike": []})}]
                )
            r = client.post("/chat", json={"message": text, **({"conversation_id": cid} if cid else {})})
            assert r.status_code == 200, r.text
            cid = int(r.headers["x-conversation-id"])
            events = _sse(r.text)
            assert not any(k == "error" for k, d in events), events
            answer = ""
            payload = None
            for k, d in events:
                if k == "token":
                    answer += d["text"]
                if k == "answer_replace":
                    answer = d["text"]
                if k == "plan":
                    payload = PlanPayload.model_validate(d)
            return answer, payload

        opening = (
            ["ひとりで早朝から歩きたい", "しっかり歩けます", "明後日", "6時に鉾立から", "現在地", "道の駅おおうち"]
            if lang == "ja"
            else [
                "I want to hike alone early in the morning",
                "active",
                "the day after tomorrow",
                "from Hokodate",
                "current location",
                "from Michi-no-Eki Ouchi",
            ]
        )
        for text in opening:
            answer, payload = say(text)
        assert payload and payload.status == "ok", (answer, payload)
        assert payload.area.id != "hokodate_blueline"
        assert not payload.plan_state.excluded_areas
        box["follow"] = True
        answer, _ = say("クマ出る？" if lang == "ja" else "Are there bears?", factual=True)
        assert answer
        follow = (
            ["もっとがっつり歩きたい", "昼は弁当持ってく", "帰りに温泉よりたい", "やっぱ温泉なしで"]
            if lang == "ja"
            else ["I want more hiking", "bring my lunch", "add a hot spring on the way back", "actually no hot springs"]
        )
        replies = []
        for text in follow:
            answer, payload = say(text)
            assert payload and payload.status == "ok", (text, answer, payload)
            assert payload.area.id != "hokodate_blueline"
            assert not payload.plan_state.excluded_areas
            if "弁当" in text or "lunch" in text:
                assert payload.plan_state.day.lunch_packed or payload.plan_state.day.lunch_skip
            if text in ("帰りに温泉よりたい", "add a hot spring on the way back"):
                assert answer.strip()  # 表示後の追加は編集案。関心を新たに登録する必要はない。
            replies.append(answer)
        assert len(set(replies)) == 4
        assert payload.plan_state.day.lunch_packed or payload.plan_state.day.lunch_skip
        assert not any(DATA.activities[s.activity_id].primary_tag == "onsen" for s in payload.slots if s.activity_id)
        # The proposed chip must really recover under the very same conditions.
        assert payload.status == "ok"
        saved = asyncio.run(repos.list_messages(cid))
        assert saved[-1].content == replies[-1]
    finally:
        set_repos(None)


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize(
    "weather_kind,car,youngest", [("fair", True, "preschool"), ("fair", False, "none"), ("rain", True, "none")]
)
def test_sparse_plan_explains_and_offers_free_time(lang, weather_kind, car, youngest):
    from app.usecases.planning.core.origin import stated_origin
    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import rain, state

    st = state(date(2026, 11, 1), start_time=540, end_time=1000, has_car=car, youngest=youngest, effort="easy")
    if not car:
        st.conditions.has_75plus.value = True
    st.intake = True
    st.asked = ["intake_done"]
    st.day.keep_only = ["ACT-0214"]
    st.origin = stated_origin("道の駅象潟から", DATA, "ja")
    w = (rain if weather_kind == "rain" else fair)(date(2026, 11, 1), now=NOW)
    out = plan(st, NOW, w, lang=lang)
    assert out.status == "ok"
    assert sum(bool(s.activity_id) for s in out.slots) == 1
    text = plan_answer_text(out, lang=lang)
    assert "1件です" in text if lang == "ja" else "one experience" in text or "Rain limits" in text
    assert (out.addon_offer and out.addon_offer.sentence in text) or (
        "空いています" in text if lang == "ja" else "is free" in text
    )


@pytest.mark.asyncio
async def test_english_date_omakase_uses_prose():
    t = Talk("en", now=NOW)
    for text in ["any good day trip here", "up to you", "up to you", "by car", "any day"]:
        await t.say(text)
    assert "I'll use today, Oct 31." in t.bubble
    assert "Today 10/31" not in t.bubble


@pytest.mark.parametrize("lang,text", [("ja", "なんかいい感じのプラン"), ("en", "any good day trip here")])
def test_vague_interest_evidence_is_not_quoted(lang, text):
    from tests.planning.edit.test_edit_ops import turn

    shown = turn(lang=lang).plan_payload.model_copy(deep=True)
    # A model can infer an interest using an entire vague opening as its evidence.
    for slot in shown.slots:
        if slot.reason and slot.reason.code in ("interest", "interest_inferred"):
            slot.reason.clauses = [f"You mentioned “{text}”" if lang == "en" else f"『{text}』とのこと"]
    answer = plan_answer_text(shown, lang=lang)
    assert text not in answer


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_e3_rain_three_hours_explains_single_experience(lang):
    from app.usecases.planning.core.origin import stated_origin
    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import rain, state

    st = state(NOW.date(), start_time=540, end_time=720, has_car=True)
    st.intake = True
    st.asked = ["intake_done"]
    st.origin = stated_origin("道の駅おおうちから", DATA, "ja")
    out = plan(st, NOW, rain(NOW.date(), now=NOW), lang=lang)
    assert out.status == "ok"
    assert sum(bool(s.activity_id) for s in out.slots) == 1
    text = plan_answer_text(out, lang=lang)
    assert ("雨の日に入れられる体験" if lang == "ja" else "Rain limits") in text
    assert ("空いています" if lang == "ja" else "is free") in text


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("enabled", [False, True])
async def test_condition_lead_survives_question_writer(lang, enabled):
    from app.core.settings import Settings
    from app.usecases.dialogue.question_writer import finalize_question
    from tests.chat.test_question_writer import Fake, candidate, payload

    c = candidate(lang)
    c.text = (
        "11月1日は雨の予報です。屋内を優先しますか？"
        if lang == "ja"
        else "Rain is forecast for Nov 1. Shall I prioritize indoors?"
    )
    out = payload(c)
    lead = "12時からですね。" if lang == "ja" else "From 12:00 — got it."
    out.question.lead = lead

    async def replan(st):
        raise AssertionError("no rebuild")

    out, _ = await finalize_question(
        out,
        settings=Settings(question_writer=enabled),
        lang=lang,
        replan=replan,
        llm=Fake({"id": c.id, "question": c.text}),
    )
    assert out.question.text.startswith(lead)
    assert out.question.text.endswith(c.text)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lang,text", [("ja", "3人、山じゃなくて海がいい"), ("en", "3 people, actually the sea instead")]
)
async def test_correction_keeps_independent_conditions(lang, text):
    t = Talk(lang, now=NOW)
    await t.say("鳥海山のぼりたい" if lang == "ja" else "I want to hike in the mountains")
    await t.say(text)
    assert t.c.party_size.value == 3 and t.c.party_size.status == "confirmed"
    assert "mountain" not in t.shown.plan_state.interests
    assert "water" in t.shown.plan_state.interests
    assert "3" in t.bubble


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("evidence", [None, "any good day trip here", "鳥海山あたりで", "Mt. Chokai"])
def test_inferred_mountain_without_climbing_words_has_no_season_warning(lang, evidence):
    from app.schemas.plan import Interest
    from app.usecases.planning.write.experience import decide
    from tests.support.planning_fakes import state

    st = state(date(2026, 11, 1))
    st.interests["mountain"] = Interest(mean=2, n=1, status="inferred", evidence=evidence)
    out = decide(st, NOW, None, DATA, lang, area=None, place_label=None)
    assert "mountain" not in out.season_out
    assert not out.question or ("季節外" not in out.question.text and "out of season" not in out.question.text)


@pytest.mark.parametrize(
    "evidence", ["鳥海山に行きたい", "鳥海山へ", "鳥海山に登りたい", "go to Mt. Chokai", "I want to climb Chokai"]
)
def test_going_to_chokai_reads_as_mountain_intent_for_season_warning(evidence):
    from app.schemas.plan import Interest
    from app.usecases.planning.write.experience import decide
    from tests.support.planning_fakes import state

    NOW24 = datetime(2026, 10, 24, 20, tzinfo=JST)
    st = state(date(2026, 10, 25))
    st.interests["mountain"] = Interest(mean=2, n=1, status="inferred", evidence=evidence)
    lang = "en" if evidence.isascii() else "ja"
    out = decide(st, NOW24, None, DATA, lang, area=None, place_label=None)
    assert "mountain" in out.season_out
    plain = state(date(2026, 10, 25))
    plain.interests["mountain"] = Interest(
        mean=2, n=1, status="inferred", evidence="鳥海山あたりで" if lang == "ja" else "Mt. Chokai"
    )
    assert "mountain" not in decide(plain, NOW24, None, DATA, lang, area=None, place_label=None).season_out
