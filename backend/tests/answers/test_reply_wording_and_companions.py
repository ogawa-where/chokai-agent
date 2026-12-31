"""プランの粗の修正の回帰：返事の文・同行者・否定・複数の頼み・画面まわり。LLM はフェイク（頼みの読み取りと返事の組み立てはコード）"""

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.chat.test_date_question_and_buttons import route_after
from tests.chat.test_tools import FakeStore
from tests.support.chat_fakes import ScriptedChatModel, collect
from tests.support.planning_fakes import fair
from tests.support.shown_plan_support import NOW, base_plan, chat_plan, turn_of


async def _settled(lang="ja"):
    """天気の記録を今の天気に合わせた表示中のプラン（天気の更新の注記が出ない）。"""
    shown, weather = base_plan(lang)
    payload = await run_plan_day(PlanDayArgs(), turn_of(shown, weather, "", lang))
    payload.question = None
    payload.edit_result = None
    return payload, weather


async def _chat(text, lang="ja", args=None, shown=None, weather=None, prev="プランです。"):
    """plan_day を空の引数で呼ぶ LLM（頼みの読み取りはコードだけ）で 1 ターン流し、（本文, plan イベント）を返す。"""
    if shown is None:
        shown, weather = await _settled(lang)
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text=text,
        now=NOW,
        weather=weather,
        lang=lang,
    )
    turn.prev_assistant = prev
    llm = ScriptedChatModel(
        script=[{"tool_calls": [{"name": "plan_day", "id": "p", "args": args or {}}]}, {"content": "はい。"}]
    )
    events = await collect(
        messages=[{"role": "assistant", "content": prev}, {"role": "user", "content": text}],
        llm=llm,
        store=FakeStore(),
        plan_turn=turn,
        settings=Settings(intent_llm_enabled=False),
        plan_payload=shown.model_copy(deep=True),
        plan_state=shown.plan_state,
    )
    reply = "".join(e["data"].get("text", "") for e in events if e["event"] == "token")
    plan = next((e["data"] for e in events if e["event"] == "plan"), None)
    return reply, plan


# 何も変わらないのに「この先の案に反映します」と言わない


@pytest.mark.asyncio
@pytest.mark.parametrize("text,lang", [("人数を0人にして", "ja"), ("出発地を月にして", "ja")])
async def test_a_request_that_changed_nothing_does_not_say_it_will_be_reflected(text, lang):
    reply, _ = await _chat(text, lang)
    assert "反映します" not in reply and "keep that in mind" not in reply
    assert "読み取れませんでした" in reply and "「" in reply  # 読めなかったことと、言える形の例


@pytest.mark.asyncio
async def test_an_unreadable_request_in_english_gives_examples_too():
    reply, _ = await _chat("Make the moon the start", "en")
    assert "keep that in mind" not in reply and "couldn't tell what to change" in reply and "Start at 10" in reply


@pytest.mark.asyncio
async def test_a_condition_that_is_already_so_says_so():
    reply, _ = await _chat("ペットは連れていきません")
    assert "もう今のプランに入っています" in reply and "反映します" not in reply


@pytest.mark.asyncio
async def test_a_preference_that_really_changed_is_still_acknowledged_as_for_the_next_plans():
    from app.usecases.planning.write.answer_text import remembered_something, unchanged_preference_text

    shown, _ = await _settled()
    after = shown.plan_state.model_copy(deep=True)
    assert not remembered_something(shown.plan_state, after)
    after.preferences = ["quiet"]
    assert remembered_something(shown.plan_state, after)
    after = shown.plan_state.model_copy(deep=True)
    after.conditions.effort.value = "hard"
    assert remembered_something(shown.plan_state, after)
    assert unchanged_preference_text(shown, None, "ja", remembered=True) == "わかりました。この先の案に反映します。"


# 同行者の知らせは条件で、好みではない


@pytest.mark.parametrize(
    "text,expected",
    [
        ("祖母（80歳）も一緒です", True),
        ("子どもが小学2年生です", True),
        ("ペットの犬も連れていきます", True),
        ("母が78歳です", True),
        ("5歳の娘と行きます", True),
        ("My grandmother is 80", True),
        ("my son is 7 years old", True),
        ("We have a dog", True),
        ("子どもが楽しめる一日にしたい", False),
        ("歩く量は少なめで", False),
        ("静かに過ごしたい", False),
        ("the walk takes 80 minutes", False),
    ],
)
def test_a_companion_statement_is_told_from_a_preference(text, expected):
    from app.usecases.planning.read.condition_mentions import companion_statement

    assert companion_statement(text) is expected


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["祖母（80歳）も一緒です", "子どもが小学2年生です"])
async def test_the_llm_intent_label_does_not_turn_a_companion_into_a_preference(monkeypatch, text):
    from app.usecases.chat_turn.context import TurnContext
    from app.usecases.chat_turn.intent_stage import judge_intent
    from app.usecases.dialogue import intent_router

    async def fake(*args, **kwargs):
        return intent_router.Intent(intent="feedback", preference="less_walking", confidence=0.95)

    monkeypatch.setattr(intent_router, "classify_intent", fake)
    shown, weather = await _settled()
    ctx = TurnContext(
        messages=[{"role": "user", "content": text}],
        settings=Settings(intent_llm_enabled=True),
        turn=turn_of(shown, weather, text),
    )
    [e async for e in judge_intent(ctx)]
    assert ctx.preference_keys == []
    # 好みの言い方なら、これまでどおり LLM の判定を採る
    plain = TurnContext(
        messages=[{"role": "user", "content": "足が疲れやすくて"}],
        settings=Settings(intent_llm_enabled=True),
        turn=turn_of(shown, weather, "足が疲れやすくて"),
    )
    [e async for e in judge_intent(plain)]
    assert plain.preference_keys == ["less_walking"]


@pytest.mark.asyncio
@pytest.mark.parametrize("text,key", [("祖母（80歳）も一緒です", "has_75plus"), ("ペットの犬も連れていきます", "pets")])
async def test_a_companion_statement_sets_the_condition_not_the_preference(text, key):
    shown, weather = await _settled()
    out = await run_plan_day(PlanDayArgs(), turn_of(shown, weather, text))
    assert getattr(out.plan_state.conditions, key).value is True and out.plan_state.preferences == []


@pytest.mark.asyncio
async def test_a_plan_made_empty_by_a_pet_can_be_undone_with_words():
    """条件で組めなくなった（no_plan）あとの「取り消して」は、1つ前のプランへ戻す操作を実行する（言葉で戻せなかった）。"""
    from app.usecases.chat_turn.context import TurnContext
    from app.usecases.chat_turn.edit_confirm_stages import undo_last

    shown, weather = await _settled()
    empty = shown.model_copy(update={"status": "no_plan", "slots": [], "can_undo": True})
    ctx = TurnContext(
        messages=[{"role": "user", "content": "取り消して"}],
        settings=Settings(intent_llm_enabled=False),
        turn=turn_of(empty, weather, "取り消して"),
    )
    events = [e async for e in undo_last(ctx)]
    assert [e["event"] for e in events] == ["undo_request", "done"]
    ctx2 = TurnContext(
        messages=[{"role": "user", "content": "ペットの犬も連れていきます"}],
        settings=Settings(intent_llm_enabled=False),
        turn=turn_of(empty, weather, "ペットの犬も連れていきます"),
    )
    assert [e async for e in undo_last(ctx2)] == []


@pytest.mark.asyncio
async def test_a_snapshot_of_a_no_plan_result_can_be_undone_when_a_plan_came_before():
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records.snapshot_store import save_snapshot

    shown, _ = await _settled()
    repos = MemoryRepos()
    user = await repos.create_user("f13", "Owner", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    await save_snapshot(repos, user.id, conv.id, shown.model_copy(deep=True), "plan", None, None)
    empty = shown.model_copy(update={"status": "no_plan", "slots": []}, deep=True)
    await save_snapshot(repos, user.id, conv.id, empty, "plan", None, None)
    assert empty.can_undo is True
    only = PlanPayload.model_validate(shown.model_dump(mode="json"))
    only.status = "no_plan"
    other = await repos.create_conversation(user.id, "Other")
    await save_snapshot(repos, user.id, other.id, only, "plan", None, None)
    assert only.can_undo is False  # 戻る先が無い


# 「温泉は入りたくない」は温泉の希望ではない

NEGATIONS = [
    "温泉は入りたくない",
    "温泉には入りたくないです",
    "温泉は行きたくない",
    "温泉は入れたくない",
    "温泉は気分じゃない",
    "温泉は結構です",
    "温泉は遠慮します",
    "温泉に興味がない",
    "温泉は入らない",
    "温泉は要らない",
    "温泉は避けたい",
    "温泉は抜きで",
    "温泉はNG",
    "温泉は無理",
    "温泉が苦手",
    "温泉は好きじゃない",
    "滝は見たくない",
    "神社は行きたくない",
    "海は好きじゃない",
    "山は登りたくない",
    "食事は食べたくない",
    "雪は見たくない",
    "寺は興味ない",
    "川は見飽きた",
    "ドライブは嫌",
    "神社は好きじゃないです",
    "山は嫌いです",
    "滝も見たくない",
]


@pytest.mark.parametrize("text", NEGATIONS)
def test_a_negated_kind_is_avoided_never_liked_or_wished(text):
    from app.usecases.planning.read.preference_mentions import explicit_interest_mentions, wish_interest_mentions

    found = explicit_interest_mentions(text, "ja")
    assert found and all(direction in ("avoid", "decline") for _, direction in found), found
    assert wish_interest_mentions(text, "ja") == []


@pytest.mark.parametrize(
    "text",
    [
        "I do not want to go to a hot spring",
        "no hot springs please",
        "I don't want a hot spring",
        "not into hot springs",
        "hot springs are not my thing",
        "I would rather skip the onsen",
        "hot spring is out",
    ],
)
def test_a_negated_hot_spring_in_english_is_avoided_and_is_not_the_water_tag(text):
    from app.usecases.planning.read.preference_mentions import explicit_interest_mentions

    assert [tag for tag, _ in explicit_interest_mentions(text, "en")] == ["onsen"] and all(
        d in ("avoid", "decline") for _, d in explicit_interest_mentions(text, "en")
    )


@pytest.mark.parametrize(
    "text,expected",
    [
        ("温泉と滝が好き", [("water", "like"), ("onsen", "like")]),
        ("もっと滝を見たい", [("water", "like")]),
        ("滝は見たいけど温泉は入りたくない", [("onsen", "decline")]),
        ("I love hot springs but not waterfalls", [("water", "decline"), ("onsen", "like")]),
        ("I love hot springs", [("onsen", "like")]),
    ],
)
def test_each_clause_decides_its_own_direction(text, expected):
    from app.usecases.planning.read.preference_mentions import explicit_interest_mentions

    lang = "en" if text.isascii() else "ja"
    assert sorted(explicit_interest_mentions(text, lang)) == sorted(expected)


@pytest.mark.parametrize("text", ["温泉じゃなくて景色が見たい", "温泉より景色がいい"])
def test_the_withdrawn_side_of_a_correction_is_not_an_interest(text):
    from app.usecases.planning.read.preference_mentions import explicit_interest_mentions, wish_interest_mentions

    assert explicit_interest_mentions(text, "ja") == [] and wish_interest_mentions(text, "ja") == []


def test_a_negated_hot_spring_is_not_the_stated_interest_of_the_first_message():
    from app.usecases.planning.apply.intake_answer import interest_text, topic

    text = "12月20日、2人で車、温泉は入りたくない。景色が見たい"
    assert "温泉" not in interest_text(text)
    assert topic(text) is not None and topic(text)[0] == "景色"


@pytest.mark.asyncio
async def test_a_negated_kind_on_a_shown_plan_asks_whether_to_skip_it():
    reply, plan = await _chat("温泉は入りたくない")
    assert (
        "反映します" not in reply
        and "読み取れませんでした" not in reply
        and "「温泉・ひと休み」を控えるかどうかは、下のボタンで" in reply
        and plan["status"] == "ok"
    )
    assert any(
        c["id"] == "avoid:onsen" for c in plan["chips"]
    )  # 控えるかをボタンで確かめる（そのまま外さない・そのまま希望にしない）


# 1 文の 2 つの頼みは両方やる（片方を黙って落とさない）


async def _edit(text, lang="ja"):
    from app.usecases.planning.read.edit_request import ops_from_text
    from app.usecases.planning.run.plan_edit import run_plan_edit

    shown, weather = base_plan(lang)
    turn = turn_of(shown, weather, text, lang)
    return shown, run_plan_edit(ops_from_text(text, turn), turn, None, user_text=text)


@pytest.mark.parametrize(
    "text", ["出発を10時にして昼食を外して", "昼食を外して出発を10時にして", "出発を10時にして、お昼を外して"]
)
@pytest.mark.asyncio
async def test_a_departure_and_a_lunch_request_in_one_sentence_are_both_done(text):
    shown, out = await _edit(text)
    assert out.departure.time == "10:00" and not any(s.lunch for s in out.slots)
    assert "10:00" in out.change_note and "お昼" in out.change_note and "反映していません" not in out.change_note


@pytest.mark.asyncio
async def test_a_removal_and_a_lunch_request_in_one_sentence_are_both_done():
    shown, out = await _edit("温泉を外して昼食を外して")
    assert not any("あぽん" in s.title for s in out.slots) and not any(s.lunch for s in out.slots)
    assert "あぽん西浜を外しました" in out.change_note and "お昼の枠を外し" in out.change_note


@pytest.mark.asyncio
async def test_an_add_and_a_light_lunch_request_in_one_sentence_both_get_an_answer():
    shown, out = await _edit("丸池様を入れて昼食を軽くして")
    assert "丸池様" in out.change_note and "昼食" in out.change_note


@pytest.mark.asyncio
async def test_a_removal_with_a_comma_and_a_light_lunch_both_get_an_answer():
    shown, out = await _edit("あぽん西浜を外して、昼食を軽くして")
    assert "あぽん西浜を外しました" in out.change_note and "昼食" in out.change_note
    assert not any("あぽん" in s.title for s in out.slots)


@pytest.mark.asyncio
async def test_a_changed_departure_place_is_named_in_the_reply_with_a_lunch_request():
    shown, out = await _edit("出発地を象潟駅にして昼食を外して")
    assert out.plan_state.origin.label == "象潟駅" and "象潟駅" in out.change_note and "お昼" in out.change_note


def test_a_request_that_was_not_applied_is_named_in_the_reply():
    from app.usecases.planning.write.compound_requests import dropped_requests

    shown, _ = base_plan()
    after = shown.model_copy(deep=True)
    after.change_note = "お昼の枠を外しました。"
    lost = dropped_requests("出発を10時にして昼食を外して", shown, after, get_planning_data(), "ja")
    assert lost == ["出発を10時にして"]
    assert dropped_requests("出発を10時にして", shown, after, get_planning_data(), "ja") == []  # 頼みが 1 つなら見ない


@pytest.mark.parametrize("text", ["昼食を軽くして", "お昼を軽くしたい".replace("したい", "して")])
def test_make_lunch_lighter_is_a_light_meal_request(text):
    from app.usecases.dialogue.question_intent import topic

    assert topic(text, "light_meal")


# ボタンの選択肢を本文の箇条書きで二重に出さない


def test_a_bulleted_copy_of_the_buttons_is_removed_from_the_text():
    from app.schemas.plan import PlanAction, Question, QuestionOption
    from app.usecases.dialogue.reply_guards import drop_option_bullets

    shown, _ = base_plan()
    labels = ["一日（9時〜日の入り）", "午前だけ（9時〜13時）", "午後だけ（13時〜日の入り）"]
    shown = shown.model_copy(
        update={
            "status": "need_question",
            "question": Question(
                kind="condition",
                key="stay",
                text="どのくらい過ごしますか？",
                free_text=False,
                options=[
                    QuestionOption(label=x, answer=x, action=PlanAction(kind="chip", chip_id="stay:full"))
                    for x in labels
                ],
            ),
        }
    )
    text = "車があるのですね。\n\nでは、どのくらい過ごしますか？\n- 一日（9時〜日の入り）\n- 午前だけ（9時〜13時）\n- 午後だけ（13時〜日の入り）"
    assert drop_option_bullets(text, shown) == "車があるのですね。\n\nでは、どのくらい過ごしますか？"
    other = "車があるのですね。\n- 駐車場は無料です\n- 台数は50台です"
    assert drop_option_bullets(other, shown) == other


# 英語の継ぎ目


@pytest.mark.parametrize(
    "question,expected",
    [
        (
            "Understood. I couldn't read the date or time in your message. Choose a suggested date or write it like 'tomorrow' or 'from 2 pm'.",
            "I couldn't read the date or time in your message. Choose a suggested date or write it like 'tomorrow' or 'from 2 pm'.",
        ),
        (
            "Nature — got it. Sun, Dec 20, 2 adults, by car, hot springs — got it. How would you like to spend the day? Choose up to two.",
            "Next, How would you like to spend the day? Choose up to two.",
        ),
        ("Understood. How long would you like to spend?", "Next, How long would you like to spend?"),
        (
            "Understood. I couldn't read the date or time in your message. Choose a suggested date or write it like 'tomorrow'. How long would you like to stay?",
            "Next, How long would you like to stay?",
        ),  # 前の発話への断りは、問いを繰り返すときに付けない
        (
            "Sat, Dec 26 — got it. Clear skies are forecast that day. How would you like to spend the day? Choose up to two.",
            "Next, How would you like to spend the day? Choose up to two.",
        ),
    ],
)
def test_the_follow_on_does_not_put_next_before_an_acknowledgement(question, expected):
    from app.usecases.text import follow_on

    assert follow_on("en", question) == expected


@pytest.mark.asyncio
async def test_the_acknowledgement_of_an_interest_is_not_doubled_in_english():
    import re

    from app.usecases.planning.run.run_plan_day import run_plan_day as run

    turn = PlanTurn(
        user_text="Sunday December 20, two adults by car, hot springs and nature",
        now=NOW,
        weather=fair(NOW.date()),
        lang="en",
    )
    out = await run(PlanDayArgs(), turn)
    from app.usecases.planning.write.answer_text import plan_answer_text

    text = out.question.text if out.question else plan_answer_text(out, turn.user_text, get_planning_data(), "en")
    assert len(re.findall(r"— got it", text)) <= 1, text


# 範囲外の出発地の返事に、前のターンの問いと文を残さない


def test_a_refused_departure_place_does_not_keep_the_question_and_edit_reply_of_the_previous_turn():
    from app.schemas.plan import PlanAction, Question, QuestionOption
    from app.usecases.planning.core.out_of_area import rejected_plan

    shown, _ = base_plan()
    shown.question = Question(
        kind="edit",
        key="visit_date",
        text="",
        free_text=False,
        options=[
            QuestionOption(label="今日", action=PlanAction(kind="set_condition", key="visit_date", value="2026-12-18"))
        ],
    )
    shown.edit_result = {
        "status": "unchanged",
        "applied": [],
        "not_applied": [],
        "reply": "その時間からは組めません",
        "changed": False,
    }
    out = rejected_plan(shown, "東京", "ja")
    assert out.question is None and out.edit_result is None and out.slots == shown.slots
    assert any(d.key == "out_of_area_origin" for d in out.decisions)


# プランが無いときの「プランを見せて」は、決まった文で（架空のプランを作らせない）


@pytest.mark.parametrize(
    "lang,text",
    [("ja", "プランを見せて"), ("ja", "今のプランを見せて"), ("en", "Show me the plan"), ("en", "show me my plan")],
)
def test_show_me_the_plan_before_there_is_a_plan_says_there_is_none(lang, text):
    from app.usecases.answers.consultation_answers import shown_plan_answer

    turn = PlanTurn(user_text=text, now=NOW, weather=fair(NOW.date()), lang=lang)
    reply, confirmation = shown_plan_answer(turn, get_planning_data())
    assert confirmation is None and reply and ("まだプランはできていません" in reply or "There is no plan yet" in reply)


@pytest.mark.asyncio
async def test_show_me_the_plan_during_the_questions_says_so_and_keeps_asking():
    from app.usecases.chat_turn.context import TurnContext
    from app.usecases.chat_turn.entry import route_turn

    first = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(
            user_text="12月20日に3人で日帰り旅行したい",
            now=NOW,
            weather=fair(NOW.date()),
            intake_questions=True,
            offer_options=True,
        ),
    )
    assert first.status.startswith("need_")
    turn = turn_of(first, fair(NOW.date()), "今のプランを見せて")
    ctx = TurnContext(
        messages=[
            {"role": "assistant", "content": first.question.text if first.question else ""},
            {"role": "user", "content": "今のプランを見せて"},
        ],
        settings=Settings(intent_llm_enabled=False),
        turn=turn,
    )
    events = [e async for e in route_turn(ctx)]
    reply = "".join(
        e["data"].text if hasattr(e["data"], "text") else e["data"].get("text", "")
        for e in events
        if e["event"] == "token"
    )
    assert "まだプランはできていません" in reply and "続けて、" in reply and "- " not in reply


# 「今のプランを見せて」に、プランに無い体験のカードを付けない


def test_show_me_the_plan_gets_no_experience_card_for_a_place_named_in_the_summary():
    from app.usecases.answers import answer_cards

    shown, weather = base_plan()
    shown = shown.model_copy(
        update={"slots": [s for s in shown.slots if s.activity_id != "ACT-0214"]}
    )  # 丸池様はプランに無い
    turn = turn_of(shown, weather, "今のプランを見せて")
    text = "12月26日（土）9時から、遊佐（吹浦・丸池様）で組みました。"
    assert answer_cards.turn_cards(turn, text, shown, "ja", planned=False) == []
    turn_en = turn_of(shown, weather, "Show me the plan", "en")
    assert answer_cards.turn_cards(turn_en, "Yuza (Fukura / Maruike Pond): ...", shown, "en", planned=False) == []


# 「別の店にして」はお昼の別の店


@pytest.mark.parametrize("text", ["別の店にして", "別のお店がいい", "他の店にして", "Pick another restaurant"])
@pytest.mark.asyncio
async def test_another_shop_without_the_word_lunch_is_a_request_for_another_lunch_place(text):
    shown, weather = base_plan("en" if text.isascii() else "ja")
    events, _ = await route_after(shown, weather, text, "プランです。")
    assert events is not None
    reply = "".join(
        e["data"].text if hasattr(e["data"], "text") else e["data"].get("text", "")
        for e in events
        if e["event"] == "token"
    )
    assert "ほかのお昼の候補" in reply or "Other lunch places" in reply or "お昼は" in reply
    assert "天気" not in reply and "反映" not in reply


@pytest.mark.asyncio
async def test_another_place_is_still_a_question_about_what_to_change():
    shown, weather = base_plan()
    events, _ = await route_after(shown, weather, "別の場所にして", "プランです。")
    reply = "".join(
        e["data"].text if hasattr(e["data"], "text") else e["data"].get("text", "")
        for e in events
        if e["event"] == "token"
    )
    assert "どの体験を替えますか" in reply


# chat_plan の材料が使えること


@pytest.mark.asyncio
async def test_the_base_plan_still_reads_a_plain_edit():
    out = await chat_plan("あぽん西浜を外して")
    assert not any("あぽん" in s.title for s in out.slots)


@pytest.mark.asyncio
async def test_a_free_text_answer_during_the_stay_question_does_not_list_the_buttons_again():
    """質問待ちのカード（滞在時間のボタン）があるあいだの自由文の答えで、LLM がボタンと同じ選択肢を箇条書きにしても、本文には残さない。"""
    first = await run_plan_day(
        PlanDayArgs(date_text="10月16日"),
        PlanTurn(user_text="10月16日で", now=NOW, weather=fair(NOW.date()), intake_questions=True, offer_options=True),
    )
    assert first.question is not None and first.question.options
    labels = [o.label for o in first.question.options]
    bullets = "\n".join(f"- {label}" for label in labels)
    text = "車があるのですね。\n\nでは、どのくらい過ごしますか？\n" + bullets
    turn = PlanTurn(
        plan_state=first.plan_state,
        plan_payload=first.model_copy(deep=True),
        user_text="車はあります",
        now=NOW,
        weather=fair(NOW.date()),
        intake_questions=True,
        offer_options=True,
    )
    llm = ScriptedChatModel(script=[{"content": text}])
    events = await collect(
        messages=[{"role": "assistant", "content": first.question.text}, {"role": "user", "content": "車はあります"}],
        llm=llm,
        store=FakeStore(),
        plan_turn=turn,
        settings=Settings(intent_llm_enabled=False),
        plan_payload=first.model_copy(deep=True),
        plan_state=first.plan_state,
    )
    final = next(
        (
            e["data"].text if hasattr(e["data"], "text") else e["data"].get("text")
            for e in events
            if e["event"] == "answer_replace"
        ),
        None,
    )
    said = final if final is not None else "".join(e["data"].get("text", "") for e in events if e["event"] == "token")
    assert all(label not in said for label in labels), said
    assert "どのくらい過ごしますか" in said


async def _no_plan_for_pets(st, action=None, **kw):
    from app.usecases.planning.run.engine import plan

    st = st.model_copy(deep=True)
    if action is not None and action.kind == "set_condition" and action.key == "pets":
        st.conditions.pets.value = True
        return PlanPayload(
            status="no_plan",
            plan_state=st,
            change_note="「ペット同伴」で組み直しました",
            notes=["組める体験が見つかりませんでした"],
        )
    return plan(st, NOW, fair(NOW.date()), action, data=get_planning_data(), lang=kw.get("lang", "ja"))


@pytest.mark.asyncio
async def test_undoing_a_no_plan_result_names_that_change_and_goes_back_one_step(monkeypatch):
    """条件で組めなくなった直後の「取り消して」は、その変更（ペット同伴）を取り消す。その前のプランの変更の名で答えず、2つ前へも戻らない。"""
    from app.schemas.plan import PlanAction
    from app.usecases.records import plan_action, turn_prep
    from tests.planning.engine.test_sheet_actions_and_english_seams import _world

    repos, user, conv, settings, out = await _world(
        monkeypatch, [PlanAction(kind="set_condition", key="has_75plus", value=True)]
    )
    assert out[-1].payload.status == "ok" and out[-1].payload.plan_state.conditions.has_75plus.value is True
    monkeypatch.setattr(plan_action, "build_plan", _no_plan_for_pets)
    pets = await plan_action.apply_plan_action(
        repos,
        user,
        conv.id,
        PlanAction(kind="set_condition", key="pets", value=True),
        now=NOW,
        settings=settings,
        lang="ja",
    )
    assert pets.payload.status == "no_plan" and pets.payload.can_undo
    monkeypatch.undo()  # 取り消しは本物の組み立てで前のプランを組み直す
    from app.catalog.activity_store import get_planning_data as data_of
    from app.usecases.planning.run.engine import plan as real_plan

    weather = fair(NOW.date())

    async def build(st, action=None, **kw):
        return real_plan(st, NOW, weather, action, data=data_of(), lang=kw.get("lang", "ja"))

    monkeypatch.setattr(plan_action, "build_plan", build)
    prep = await turn_prep.prepare_turn(repos, user, conv.id, "取り消して", NOW)
    payload, text, _ = await plan_action.undo_in_chat(repos, prep, NOW, settings)
    assert (
        payload.status == "ok"
        and payload.plan_state.conditions.pets.value is False
        and payload.plan_state.conditions.has_75plus.value is True
    )
    assert "ペット同伴" in text and "75歳以上" not in text
