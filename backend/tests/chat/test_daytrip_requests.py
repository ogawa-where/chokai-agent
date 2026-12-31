"""条件なしの企画依頼も日帰りの聞き取りへ。"""

import pytest

from app.usecases.dialogue.plan_day_routing import pending_plan_allowed, plan_intent
from app.usecases.dialogue.reply_guards import drop_scope_intake
from app.usecases.dialogue.small_talk_reply import small_talk_kind
from app.usecases.planning.read.request_kind import wants_plan_first
from tests.support.pending_question_routing_support import _graph_tools, card

REQUESTS = [
    "旅行を企画してください．",
    "企画してください",
    "計画して",
    "旅行の企画をお願いします",
    "プランをお願いします",
    "旅行計画",
    "旅行の相談",
    "旅行のプラン",
    "観光したい",
    "観光して",
    "観光の相談",
    "案内して",
    "遊びたい",
    "回りたい",
    "めぐりたい",
    "Plan my trip",
    "Plan a trip",
    "Can you organize a trip?",
    "Put together a day out",
    "Put together an outing",
    "Sightseeing",
    "An excursion",
    "An outing",
    "What can I do?",
    "Things to do",
    "鳥海国定公園です",
    "鳥海山です",
    "Chokai Quasi-National Park",
    "Mount Chokai",
]


@pytest.mark.parametrize("text", REQUESTS)
def test_request_without_conditions(text):
    assert plan_intent(text)
    assert wants_plan_first(text)
    assert small_talk_kind(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "旅行が好き",
        "旅行の思い出",
        "観光の思い出",
        "Photography's my thing too",
        "I love traveling",
        "へえ",
        "ありがとう",
        "鳥海山とは？",
        "鳥海山の高さは？",
        "I love sightseeing",
        "I like outings",
        "My last excursion was fun",
        "I love trips",
    ],
)
def test_reflection_and_fact_are_not_requests(text):
    assert not plan_intent(text)
    assert not wants_plan_first(text)


@pytest.mark.asyncio
@pytest.mark.parametrize("text", REQUESTS)
async def test_first_turn_forces_plan(text):
    model, _ = await _graph_tools(text, None)
    assert model.seen_tool_choice[0] == {"type": "function", "function": {"name": "plan_day"}}


@pytest.mark.parametrize("text", ["What can I do?", "Can you organize a trip?", "観光してもらえますか"])
def test_pending_request(text):
    assert pending_plan_allowed(card("visit_date"), text)


@pytest.mark.parametrize(
    "text,lang",
    [
        ("日帰りですか、宿泊ですか？", "ja"),
        ("何泊ですか？", "ja"),
        ("どこへの旅行ですか？ 別の地域ですか？", "ja"),
        ("Where would you like to travel? Overnight or a day trip?", "en"),
    ],
)
def test_scope_intake_fallback(text, lang):
    result = drop_scope_intake(text, lang)
    assert result
    assert "宿泊" not in result and "何泊" not in result and "どこへ" not in result
    assert "overnight" not in result.lower() and "where" not in result.lower()


def test_scope_intake_keeps_other_sentences():
    assert drop_scope_intake("こんにちは。宿泊ですか？") == "こんにちは。"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "日帰りですか、それとも宿泊しますか？"),
        ("en", "Where would you like to travel? Overnight or a day trip?"),
    ],
)
async def test_scope_guard_replaces_saved_answer(lang, text):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.chat_fakes import ScriptedChatModel

    model = ScriptedChatModel(script=[{"tool_calls": [{"name": "scope_note", "args": {}}]}, {"content": text}])
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": "相談があります" if lang == "ja" else "I need some advice"}],
            llm=model,
            settings=Settings(answer_check_enabled=False, caveats_enabled=False),
        )
    ]
    replacements = [e["data"]["text"] for e in events if e["event"] == "answer_replace"]
    assert replacements[-1] == drop_scope_intake(text, lang)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang", [("明日、宿泊、一人、自然観察", "ja"), ("Tomorrow, overnight, alone, nature observation.", "en")]
)
async def test_overnight_uses_existing_hint(text, lang):
    from app.usecases.i18n import t as tr
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from tests.support.planning_fakes import NOW, fair

    turn = PlanTurn(user_text=text, now=NOW, weather=fair(NOW.date()), lang=lang)
    payload = await run_plan_day(PlanDayArgs(), turn)
    assert tr("answer.day_trip_only", lang) in payload.notes
    assert payload.status in ("ok", "no_plan", "need_time", "need_experience")
