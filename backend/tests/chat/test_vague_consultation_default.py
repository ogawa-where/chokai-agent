"""曖昧な相談はアプリの文脈で日帰りの聞き取りへ。"""

import pytest

from app.usecases.dialogue.plan_day_routing import bare_affirmative, default_plan_request, plan_intent
from app.usecases.dialogue.reply_guards import drop_scope_intake
from app.usecases.dialogue.small_talk_reply import small_talk_kind
from tests.support.pending_question_routing_support import _graph_tools

REQUESTS = [
    "企画を立てたい",
    "計画を立てたい",
    "プランがほしい",
    "企画",
    "プラン",
    "旅行",
    "観光",
    "ドライブ",
    "何かしたい",
    "ハイキングをしたい",
    "スケジュールを決めたい",
    "plan",
    "planning",
    "I want to make a plan",
    "Build a plan",
    "Put together a plan",
    "Help me plan",
    "itinerary",
    "trip",
    "I want to go somewhere",
    "a day out",
    "what should I do",
    "ideas?",
]


@pytest.mark.parametrize("text", REQUESTS)
def test_vague_intent(text):
    assert plan_intent(text)


@pytest.mark.asyncio
@pytest.mark.parametrize("text", REQUESTS + ["相談があります", "ちょっと相談", "Help me"])
async def test_vague_first_turn_forces_plan(text):
    model, _ = await _graph_tools(text, None)
    assert model.seen_tool_choice[0] == {"type": "function", "function": {"name": "plan_day"}}


@pytest.mark.parametrize(
    "text",
    [
        "旅行が好き",
        "旅行は楽しかった",
        "企画の仕事です",
        "企画の仕事をしています",
        "ありがとう",
        "へえ",
        "鳥海山とは",
        "鳥海山について",
        "東京のおすすめ",
        "Tell me about Chokai",
        "こんにちは",
        "はい",
        "今日は寒いね",
    ],
)
def test_default_boundaries(text):
    assert not plan_intent(text)
    assert not default_plan_request(text)


@pytest.mark.parametrize("text", ["ありがとう", "へえ"])
def test_small_talk_preserved(text):
    assert small_talk_kind(text)


@pytest.mark.parametrize("text", ["はい", "お願いします。", "そうです", "それで", "yes", "please!", "sure"])
def test_bare_affirmative(text):
    assert bare_affirmative(text)


@pytest.mark.parametrize("text", ["ありがとう", "へえ", "はい、ありがとう", "yes but why?", "sure, thanks", "いいえ"])
def test_not_bare_affirmative(text):
    assert not bare_affirmative(text)


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["はい", "お願いします", "そうです", "それで", "yes", "please", "sure"])
async def test_affirmative_after_scope_or_search_enters_intake(text):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.chat_fakes import ScriptedChatModel

    model = ScriptedChatModel(script=[{"tool_calls": [{"name": "plan_day", "args": {}}]}])
    events = [
        e
        async for e in stream_chat_turn(
            [
                {"role": "user", "content": "企画を立てたい"},
                {
                    "role": "assistant",
                    "content": "鳥海国定公園での日帰り旅行のプランを組んでほしい、というご依頼でしょうか？",
                },
                {"role": "user", "content": text},
            ],
            llm=model,
            settings=Settings(answer_check_enabled=False, caveats_enabled=False),
        )
    ]
    assert model.seen_tool_choice[0] == {"type": "function", "function": {"name": "plan_day"}}
    assert any(e["event"] == "plan" for e in events)


@pytest.mark.parametrize(
    "text,lang",
    [
        ("何の企画か分かりません。どういったご依頼でしょうか？", "ja"),
        ("鳥海国定公園での日帰りプランの相談でしょうか？", "ja"),
        ("What kind of plan do you mean?", "en"),
        ("Do you mean a day trip in Chokai Quasi-National Park?", "en"),
    ],
)
def test_scope_guard(text, lang):
    assert drop_scope_intake(text, lang) == (
        "What would you like to do in Chokai Quasi-National Park?"
        if lang == "en"
        else "鳥海国定公園で、どんなことをしたいですか？"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["企画を立てたい", "プラン", "何かしたい", "I want to make a plan", "ideas?"])
async def test_first_request_emits_question(text):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.chat_fakes import ScriptedChatModel

    model = ScriptedChatModel(script=[{"tool_calls": [{"name": "plan_day", "args": {}}]}])
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}],
            llm=model,
            settings=Settings(answer_check_enabled=False, caveats_enabled=False),
        )
    ]
    plans = [e["data"] for e in events if e["event"] == "plan"]
    assert plans and plans[-1]["status"] == "need_date"
    assert plans[-1]["date_chips"]
    answers = "".join(e["data"].get("text", "") for e in events if e["event"] in ("answer", "answer_replace"))
    assert "何の企画" not in answers and "ご依頼でしょうか" not in answers


@pytest.mark.parametrize(
    "text",
    [
        "おすすめでお願いしたい",
        "おすすめで組んで",
        "おすすめでお願い",
        "おすすめで",
        "お任せで",
        "おまかせ",
        "任せます",
        "任せる",
        "適当に",
        "いい感じに",
        "whatever you recommend",
        "surprise me",
        "up to you",
        "your pick",
        "Just recommend something",
    ],
)
@pytest.mark.parametrize("suffix", ["", "．", "。", "！", "…"])
def test_addendum_recommendations(text, suffix):
    from app.usecases.planning.read.request_kind import bare_recommendation

    assert bare_recommendation(text + suffix)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [
        "まず1点だけ伺います。",
        "「おすすめで組む」というご依頼ですね。では、まず1点だけ伺います。",
        "お聞きします。",
        "教えてください",
        "聞かせてください。",
        "確認させてください。",
        "Let me ask one thing.",
        "Tell me",
        "I'll ask one thing.",
    ],
)
async def test_dead_end_emits_question(reply):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.chat_fakes import ScriptedChatModel

    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": "希望？？"}],
            llm=ScriptedChatModel(script=[{"content": reply}]),
            settings=Settings(answer_check_enabled=False, caveats_enabled=False),
        )
    ]
    plans = [e["data"] for e in events if e["event"] == "plan"]
    assert plans and plans[-1]["status"].startswith("need_")
    replaced = [e["data"]["text"] for e in events if e["event"] == "answer_replace"]
    assert replaced[-1] == plans[-1]["question"]["text"]


@pytest.mark.parametrize(
    "reply",
    [
        "いつ行きますか？ 教えてください。",
        "日帰り、それとも宿泊か教えてください。",
        "選んでください。\n1. 今日\n2. 明日\n教えてください。",
        "安全のため現在地を教えてください。",
        "This is dangerous. Tell me your location.",
        "楽しいですね。",
        "Tell me: today or tomorrow",
    ],
)
def test_dead_end_boundaries(reply):
    from app.usecases.chat_turn.answer_repair import empty_intake_promise

    assert not empty_intake_promise(reply)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "user,reply", [("ありがとう", "希望を伺います。"), ("道に迷った", "危険なので現在地を教えてください。")]
)
async def test_dead_end_small_talk_and_safety(user, reply):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.chat_fakes import ScriptedChatModel

    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": user}],
            llm=ScriptedChatModel(script=[{"content": reply}]),
            settings=Settings(answer_check_enabled=False, caveats_enabled=False),
        )
    ]
    assert not any(e["event"] == "plan" for e in events)


@pytest.mark.asyncio
async def test_dead_end_after_search_does_not_plan():
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.chat_fakes import ScriptedChatModel
    from tests.support.tools_support import FakeStore

    model = ScriptedChatModel(
        script=[
            {"tool_calls": [{"name": "search_knowledge", "args": {"queries": ["鳥海山の高さ"]}}]},
            {"content": "他の希望を教えてください。"},
        ]
    )
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": "鳥海山の高さは？"}],
            llm=model,
            store=FakeStore(),
            settings=Settings(answer_check_enabled=False, caveats_enabled=False),
        )
    ]
    assert any(e["event"] == "tool_start" and e["data"]["tool"] == "search_knowledge" for e in events)
    assert not any(e["event"] == "plan" for e in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["visit_date", "values"])
async def test_dead_end_with_existing_card_keeps_it(key):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.chat_fakes import ScriptedChatModel
    from tests.support.pending_question_routing_support import card

    shown = card(key)
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": "希望？？"}],
            plan_payload=shown,
            llm=ScriptedChatModel(script=[{"content": "まず1点だけ伺います。"}]),
            settings=Settings(answer_check_enabled=False, caveats_enabled=False),
        )
    ]
    assert not any(e["event"] == "plan" for e in events)
