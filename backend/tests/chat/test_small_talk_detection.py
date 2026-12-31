import pytest

from app.usecases.dialogue.small_talk_reply import small_talk_instruction, small_talk_kind

JA = [
    "へえ",
    "なるほど",
    "そうなんだ",
    "いいね",
    "すごい",
    "了解",
    "OK",
    "うん",
    "ありがとう",
    "助かった",
    "おもしろいね",
    "きれいそう",
    "これで行きます",
    "へえ、涼しそう",
    "これで行きます、ありがとう",
    "ありがとう、これで決まりです",
    "そうですね",
    "了解です",
    "わかりました",
    "分かりました",
    "ええ",
    "はい",
    "ありがとうございます",
    "どうもありがとう",
    "助かりました",
    "いいですね",
    "すごいね",
    "楽しそう",
    "楽しみ",
    "素敵ですね",
    "またね",
    "ではまた",
    "さようなら",
]
EN = [
    "thanks",
    "cool",
    "I see",
    "got it",
    "nice",
    "sounds good",
    "we'll go with this",
    "thank you",
    "thanks a lot",
    "thank you very much",
    "many thanks",
    "okay",
    "OK",
    "understood",
    "all right",
    "alright",
    "yes",
    "great",
    "awesome",
    "sounds nice",
    "sounds fun",
    "lovely",
    "beautiful",
    "wonderful",
    "that sounds good",
    "we will go with this",
    "bye",
    "goodbye",
    "see you",
    "that's all",
    "Cool, thanks!",
    "I see, thank you.",
    "Got it!",
]


@pytest.mark.parametrize("lang,positive", [("ja", JA), ("en", EN)])
def test_positive(lang, positive):
    for text in positive:
        assert small_talk_kind(text, lang), text


@pytest.mark.parametrize(
    "lang,base,suffixes",
    [
        (
            "ja",
            "ありがとう",
            [
                "駐車場は？",
                "写真が好きだから気になるな",
                "元滝伏流水",
                "鳥海山",
                "象潟",
                "10月30日",
                "10時",
                "明日",
                "減らす",
                "足す",
                "替える",
                "変える",
                "プランを作って",
                "いつ",
                "どこ",
                "何",
                "どう",
                "涼しいですか",
                "？",
                "?",
                "最初の場所",
                "さっきの",
                "滝",
                "温泉",
                "予約",
                "料金",
                "営業",
                "道",
                "行ける",
                "クマ",
                "雪",
                "教えて",
            ],
        ),
        (
            "en",
            "thanks ",
            [
                "parking?",
                "Mototaki",
                "Chokai",
                "Kisakata",
                "tomorrow",
                "10:00",
                "October 30",
                "remove",
                "add",
                "swap",
                "change",
                "plan please",
                "what",
                "where",
                "when",
                "how",
                "why",
                "which",
                "can we go",
                "is it open",
                "first stop",
                "the walk",
                "waterfall",
                "hot spring",
                "reservation",
                "price",
                "opening",
                "road",
                "bear",
                "snow",
                "tell me",
                "I like photography",
                "?",
            ],
        ),
    ],
)
def test_negative(lang, base, suffixes):
    for suffix in suffixes:
        assert small_talk_kind(base + suffix, lang) is None
        assert small_talk_kind(suffix, lang) is None


def test_instructions():
    assert "1〜2文" in small_talk_instruction("ja")
    assert "one or two" in small_talk_instruction("en")
    assert "お気軽に" in small_talk_instruction("ja") and "echo" in small_talk_instruction("en")


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["ありがとう", "へえ、涼しそう", "Cool", "I see"])
async def test_no_tools_or_plan(text):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.chat_fakes import ScriptedChatModel

    model = ScriptedChatModel(script=[{"content": "そうですね。" if text[0] not in "CI" else "Glad you like it."}])
    from app.schemas.chat import ChatMessage

    history = [
        ChatMessage(role="user", content="元滝は？"),
        ChatMessage(role="assistant", content="苔の岩肌から水が湧きます。"),
    ]
    events = [
        e
        async for e in stream_chat_turn(
            [*history, ChatMessage(role="user", content=text)], llm=model, settings=Settings(answer_check_enabled=True)
        )
    ]
    assert not any(e["event"] in ("plan", "tool_start", "error") for e in events)
    assert events[-1]["event"] == "done"
    assert model.seen_tools == [None]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["need_date", "need_time", "need_experience", "need_question"])
@pytest.mark.parametrize("text,lang", [("ありがとう", "ja"), ("Thanks", "en")])
async def test_pending_thanks_preserves_card(monkeypatch, status, text, lang):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.schemas.plan import PlanPayload, PlanState, Question
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.planning.core.turn_args import PlanTurn
    from tests.support.chat_fakes import ScriptedChatModel

    shown = PlanPayload(
        status=status, plan_state=PlanState(), question=Question(key="origin", text="Where from?", options=[])
    )

    async def forbidden(*a, **kw):
        raise AssertionError("An acknowledgement must not answer pending intake")

    monkeypatch.setattr("app.usecases.chat_turn.dialogue_replies.answer_pending_intake", forbidden)
    monkeypatch.setattr("app.usecases.chat_turn.dialogue_replies.answer_pending_values", forbidden)
    model = ScriptedChatModel(script=[{"content": "どういたしまして。" if lang == "ja" else "You're welcome."}])
    turn = PlanTurn(plan_payload=shown, lang=lang)
    events = [
        e
        async for e in stream_chat_turn(
            [HumanMessage(content=text)], llm=model, plan_turn=turn, settings=Settings(answer_check_enabled=True)
        )
    ]
    assert events[-1]["event"] == "done"
    assert not any(e["event"] in ("plan", "tool_start", "error") for e in events)
    assert turn.plan_payload is shown and turn.latest is None


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["うん", "はい", "OK"])
async def test_yes_no_choice_takes_existing_intake_path(monkeypatch, text):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.schemas.plan import PlanPayload, PlanState, Question
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.planning.core.turn_args import PlanTurn

    shown = PlanPayload(
        status="need_question",
        plan_state=PlanState(),
        question=Question(key="rain", text="屋内に絞りますか？", options=[]),
    )
    calls = []

    async def intake(turn, settings):
        calls.append(turn.user_text)
        return shown

    monkeypatch.setattr("app.usecases.chat_turn.dialogue_replies.answer_pending_intake", intake)
    monkeypatch.setattr("app.usecases.chat_turn.plan_narration.chat_plan_text", lambda *a: "条件を確認しました。")
    events = [
        e
        async for e in stream_chat_turn(
            [HumanMessage(content=text)], plan_turn=PlanTurn(plan_payload=shown), settings=Settings()
        )
    ]
    assert calls == [text]
    assert any(e["event"] == "plan" for e in events)


@pytest.mark.parametrize(
    "text,lang",
    [
        ("そういえば今日は寒いね", "ja"),
        ("It's cold today, by the way", "en"),
        ("ありがとう、今日はここまで", "ja"),
    ],
)
def test_c2_asides_and_closing_are_small_talk(text, lang):
    assert small_talk_kind(text, lang) in ("feeling", "closing")


@pytest.mark.parametrize(
    "text,lang",
    [
        ("そういえば今日は寒いけど散策できる？", "ja"),
        ("It's cold today, by the way, can we change the plan?", "en"),
        ("今日はここまで歩くと何分？", "ja"),
    ],
)
def test_aside_with_question_stays_factual(text, lang):
    assert small_talk_kind(text, lang) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("そういえば今日は寒いね", "ja"),
        ("It's cold today, by the way", "en"),
        ("ありがとう、今日はここまで", "ja"),
    ],
)
async def test_c2_asides_never_call_plan_with_displayed_itinerary(text, lang):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.planning.edit.test_edit_ops import turn
    from tests.support.chat_fakes import ScriptedChatModel

    t = turn(text=text, lang=lang)
    model = ScriptedChatModel(
        script=[{"content": "Enjoy the scenery." if lang == "en" else "暖かくしてお過ごしください。"}]
    )
    events = [
        e
        async for e in stream_chat_turn(
            [HumanMessage(content=text)], llm=model, plan_turn=t, settings=Settings(force_first_tool_call=True)
        )
    ]
    assert not any(e["event"] in ("plan", "tool_start", "error") for e in events)
    assert not (model.seen_tools and model.seen_tools[0])  # 相づちは決まった返事で、LLM を呼ばない場合もある
    assert not t.payloads


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "draft", ["", "   ", "<think>考え中</think>", "その滝の水は飲めます。", "It is safe to drink.", "入れます。"]
)
async def test_ack_rejects_unsupported_or_empty_output(draft):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.chat_fakes import ScriptedChatModel

    model = ScriptedChatModel(script=[{"content": draft}])
    events = [
        e
        async for e in stream_chat_turn(
            [HumanMessage(content="なるほど")],
            llm=model,
            settings=Settings(answer_check_enabled=True, caveats_enabled=True),
        )
    ]
    text = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert text.strip()
    from app.usecases.dialogue.reply_guards import _MINIMAL

    assert text in _MINIMAL["ja"]["ack"]
    assert model._cursor == 2


@pytest.mark.parametrize("draft", ["料金は450円。", "元滝伏流水も楽しそうですね。"])
def test_ack_new_numbers_and_names(draft):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.dialogue.small_talk_reply import grounded_ack

    assert not grounded_ack(draft, "なるほど", [], get_planning_data())
    assert grounded_ack(draft, draft, [], get_planning_data())


@pytest.mark.parametrize(
    "fact",
    [
        "電話番号は0184-00-0000です。",
        "営業期間は春から秋です。",
        "入浴料は450円です。",
        "運行日は月曜日です。",
        "予約締切は前日です。",
    ],
)
def test_final_cleanup_preserves_volatile_confirmation(fact):
    from app.usecases.dialogue.reply_guards import (
        dedupe_confirmation,
        drop_consecutive_repeats,
        drop_repeated_confirmation,
    )

    note = "年度により変わるため、最新情報をご確認ください。"
    text = dedupe_confirmation(drop_consecutive_repeats(drop_repeated_confirmation(fact + note, [note]), note))
    assert fact in text and note in text


@pytest.mark.parametrize(
    "warning",
    [
        "増水した川には近づかないでください。",
        "雷が鳴ったら屋外での行動を控えてください。",
        "落石のある場所は避けてください。",
        "Do not approach the river.",
        "Never enter the closed trail.",
        "【注意】\n川岸は滑ります。",
    ],
)
def test_final_cleanup_preserves_warning(warning):
    from app.usecases.dialogue.reply_guards import (
        dedupe_confirmation,
        drop_consecutive_repeats,
        drop_repeated_confirmation,
    )

    result = dedupe_confirmation(
        drop_consecutive_repeats(drop_repeated_confirmation("雨です。" + warning, [warning]), warning)
    )
    assert warning in result


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body,previous,question",
    [
        ("電話番号は0184-00-0000です。", "年度により変わるため、最新情報をご確認ください。", "電話番号を教えて"),
        ("営業期間は春から秋です。", "年度により変わるため、最新情報をご確認ください。", "営業期間を教えて"),
        ("入浴料は450円です。", "年度により変わるため、最新情報をご確認ください。", "入浴料を教えて"),
        ("増水した川には近づかないでください。", "増水した川には近づかないでください。", "川は危険ですか？"),
        ("雷のときは屋外での行動を控えてください。", "雷のときは屋外での行動を控えてください。", "雷のときは？"),
        ("落石のある道は避けてください。", "落石のある道は避けてください。", "落石が心配です"),
    ],
)
async def test_stream_final_cleanup_keeps_notes(body, previous, question):
    from langchain_core.messages import AIMessage, AIMessageChunk

    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn

    note = "年度により変わるため、最新情報をご確認ください。"
    draft = body + note if previous == note else "天候に気をつけてください。" + body

    class Graph:
        async def astream_events(self, *a, **kw):
            yield {
                "event": "on_chat_model_stream",
                "run_id": "answer",
                "data": {"chunk": AIMessageChunk(content=draft)},
            }
            yield {"event": "on_chat_model_end", "run_id": "answer", "data": {"output": AIMessage(content=draft)}}

    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "assistant", "content": previous}, {"role": "user", "content": question}],
            graph=Graph(),
            settings=Settings(answer_check_enabled=False, caveats_enabled=False),
        )
    ]
    text = ""
    for event in events:
        if event["event"] == "token":
            text += event["data"]["text"]
        elif event["event"] == "answer_replace":
            text = event["data"]["text"]
    assert body in text
    if previous == note:
        assert note in text


@pytest.mark.asyncio
@pytest.mark.parametrize("utterance", ["OK", "yes", "thanks"])
@pytest.mark.parametrize("previous,lang", [("そうですね。", "ja"), ("That sounds good.", "en"), ("", "ja"), ("", "en")])
async def test_short_english_ack_uses_previous_language(monkeypatch, utterance, previous, lang):
    from app.core.settings import Settings
    from app.usecases import chat_turn
    from app.usecases.chat_turn import dialogue_replies
    from app.usecases.planning.core.turn_args import PlanTurn
    from tests.support.chat_fakes import ScriptedChatModel

    seen = []
    original = dialogue_replies.small_talk_kind

    def classify(text, language):
        seen.append(language)
        return original(text, language)

    monkeypatch.setattr(dialogue_replies, "small_talk_kind", classify)
    model = ScriptedChatModel(script=[{"content": "ええ。" if lang == "ja" else "Indeed."}])
    history = [{"role": "assistant", "content": previous}] if previous else []
    events = [
        e
        async for e in chat_turn.stream_chat_turn(
            [*history, {"role": "user", "content": utterance}],
            llm=model,
            plan_turn=PlanTurn(lang=lang),
            settings=Settings(answer_check_enabled=False),
        )
    ]
    assert seen == ["en", lang]
    assert small_talk_instruction(lang) in model.seen_messages[0][0].content
    assert events[-1]["event"] == "done"


@pytest.mark.asyncio
async def test_short_closing_repeat_falls_back_after_retry():
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.dialogue.reply_guards import _MINIMAL, minimal_ack
    from tests.support.chat_fakes import ScriptedChatModel

    previous = "良い旅を。"
    model = ScriptedChatModel(script=[{"content": previous}, {"content": previous}])
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "assistant", "content": previous}, {"role": "user", "content": "これで行きます、ありがとう"}],
            llm=model,
            settings=Settings(answer_check_enabled=True),
        )
    ]
    text = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert model._cursor == 2
    assert text == minimal_ack([previous], "ja", "closing")
    assert text in _MINIMAL["ja"]["closing"] and text != previous
