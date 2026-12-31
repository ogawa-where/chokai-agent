"""自由文・聞き返し・おまかせの回帰試験。"""

import asyncio
from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.usecases.dialogue.plan_day_routing import (
    clarification_payload,
    omakase_action,
    omakase_reply,
    pending_plan_allowed,
    plan_intent,
)
from app.usecases.i18n import t as tr
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.dates import JST, parse_time_text, sun_times
from app.usecases.planning.core.origin import OUTSIDE_PLACES, resolve_place, stated_origin
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn, ValueArg
from app.usecases.planning.read.matching import mention_fold
from app.usecases.planning.read.value_mentions import value_mentions
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.pending_answers import answer_pending_values
from app.usecases.planning.run.run_plan_day import answer_pending_intake, run_plan_day
from app.usecases.planning.write.answer_text import plan_answer_text
from tests.support.planning_fakes import fair

DATA = get_planning_data()
DAY = date(2026, 10, 31)
NOW = datetime(2026, 10, 30, 8, tzinfo=JST)


def card(key):
    return PlanPayload(
        status={"visit_date": "need_date", "start_time": "need_time"}.get(key, "need_question"),
        plan_state=PlanState(intake=True),
        question=Question(
            key=key,
            text="元の問い？",
            options=[
                QuestionOption(label="選択", action=PlanAction(kind="set_condition", key="values", value="view")),
                QuestionOption(label="おまかせ", skip=True, action=PlanAction(kind="skip_question", key="values")),
            ],
        ),
    )


@pytest.mark.parametrize("text", ["象潟駅から", "酒田駅から", "酒田駅発", "酒田駅より", "From Sakata Station"])
def test_origin_suffix(text):
    assert resolve_place(text, DATA) is not None


@pytest.mark.parametrize(
    "text", ["象潟駅から", "酒田駅から", "明日、大人2人、車で、象潟駅から。", "From Sakata Station"]
)
def test_stated_origin(text):
    assert stated_origin(text, DATA) is not None


def test_approximate_end_time():
    assert parse_time_text("10時から3時くらいまで", sun_times(DAY)) == (600, 900)


@pytest.mark.parametrize(
    "text,value",
    [
        ("小学校1年生です", "elementary_low"),
        ("小1", "elementary_low"),
        ("1年生", "elementary_low"),
        ("小学四年生", "elementary_high"),
        ("年長", "preschool"),
        ("3歳", "preschool"),
        ("中学生", "junior_high_plus"),
    ],
)
def test_child_grade(text, value):
    result = apply_args(PlanDayArgs(), PlanState(intake=True), text, DAY, DATA)
    assert result.state.conditions.youngest.value == value
    assert result.state.conditions.youngest.status == "confirmed"


@pytest.mark.parametrize(
    "key",
    [
        "values",
        "experience",
        "party",
        "youngest",
        "has_car",
        "origin",
        "stay",
        "start_time",
        "visit_date",
        "start_past",
        "effort",
        "peak",
        "rain",
        "weather_mode",
        "booking",
        "bear",
        "avoid_previous",
        "repeat",
        "walk",
        "lunch",
        "interest",
        "focus",
        "peak_first",
        "end_time",
    ],
)
@pytest.mark.parametrize("lang,text", [("ja", "どういう意味？"), ("en", "What do you mean?")])
def test_explanation_keeps_card(key, lang, text):
    shown = card(key)
    result = clarification_payload(shown, text, lang)
    assert result is not None
    assert result.question.options == shown.question.options
    assert result.question.key == key
    assert result.question.text.endswith("元の問い？")
    assert shown.question.lead == ""


@pytest.mark.parametrize(
    "text", ["はい", "うん", "OK", "yes", "sure", "Preferences??", "希望？", "？？", "why", "what does that change"]
)
def test_nonanswer_keeps_card(text):
    assert clarification_payload(card("values"), text, "en" if text.isascii() else "ja")


def test_yes_no_stays_answer():
    assert clarification_payload(card("has_car"), "はい", "ja") is None
    assert clarification_payload(card("rain"), "yes", "en") is None


@pytest.mark.parametrize(
    "text",
    [
        "わからない",
        "分からない",
        "どれでも",
        "なんでも",
        "任せる",
        "お任せ",
        "おすすめで",
        "おすすめでお願いしたい．",
        "決めて",
        "特にない",
        "I don't know",
        "not sure",
        "no idea",
        "anything",
        "whatever",
        "you decide",
        "up to you",
        "surprise me",
        "Just recommend something.",
    ],
)
def test_omakase(text):
    assert omakase_reply(text)
    assert omakase_action(card("values")).kind == "skip_question"


def test_skip_is_separate():
    assert not omakase_reply("決めずに進める")
    assert not omakase_reply("skip for now")


@pytest.mark.parametrize(
    "text",
    [
        "なんかいい感じのとこない？",
        "おすすめある？",
        "どこがいい？",
        "何がおすすめ？",
        "any good spots?",
        "what do you recommend?",
    ],
)
def test_recommendation_is_plan(text):
    assert plan_intent(text, DAY)


@pytest.mark.parametrize("text", ["雨が心配", "大人3人です", "やっぱり車なしで", "酒田駅から"])
def test_other_condition_is_plan(text):
    assert pending_plan_allowed(card("start_time"), text, "ja", DAY, DATA)


@pytest.mark.parametrize("text", ["紅葉を見たい", "元滝伏流水に行きたい", "温泉だけ入りたい"])
def test_topic_does_not_become_value(text):
    args = PlanDayArgs(values=[dict(value="view", evidence=text, direction="like")])
    result = apply_args(args, PlanState(intake=True), text, DAY, DATA)
    assert "view" not in result.state.chosen_values


def test_first_ack_preserves_conditions():
    async def run():
        turn = PlanTurn(
            plan_state=PlanState(intake=True),
            user_text="明日、元滝伏流水を中心に日帰りプランを作って。大人2人、車で、象潟駅から。",
            now=NOW,
            weather=fair(DAY),
        )
        result = await run_plan_day(PlanDayArgs(), turn, Settings(question_writer=False))
        text = result.question.text
        assert "大人2人" in text and "車" in text and "元滝伏流水" in text
        assert result.plan_state.origin is not None
        assert result.question.key not in ("party", "has_car", "origin", "visit_date")

    asyncio.run(run())


@pytest.mark.parametrize("lang,text", [("ja", "はい"), ("en", "Preferences??")])
def test_clarification_does_not_call_model(lang, text):
    from app.usecases.chat_turn import stream_chat_turn

    async def run():
        turn = PlanTurn(plan_payload=card("values"), user_text=text, now=NOW, weather=fair(DAY), lang=lang)
        events = [
            e
            async for e in stream_chat_turn([], plan_turn=turn, llm=object(), settings=Settings(question_writer=False))
        ]
        assert [e["event"] for e in events] == ["token", "done"]
        assert turn.latest.question.key == "values"
        assert events[-1]["data"]["tool_calls"] == 0

    asyncio.run(run())


def test_date_omakase_uses_first_available_date():
    from app.schemas.plan import DateChip

    async def run():
        shown = card("visit_date")
        shown.question.options = []
        shown.date_chips = [DateChip(id="date:2026-10-31", label="明日（10/31）", date=DAY)]
        turn = PlanTurn(plan_payload=shown, user_text="任せる", now=NOW, weather=fair(DAY))
        result = await answer_pending_intake(turn, Settings(question_writer=False))
        assert result.plan_state.conditions.visit_date.value == DAY
        text = result.question.text if result.question else "".join(result.notes)
        assert "明日（10/31）" in text
        assert result.status != "need_date"

    asyncio.run(run())


@pytest.mark.parametrize("text", ["やっぱり一人で", "やっぱり車なしで"])
def test_retraction_still_works(text):
    st = PlanState(intake=True)
    st.conditions.party_size.value = 4
    st.conditions.has_car.value = True
    result = apply_args(PlanDayArgs(), st, text, DAY, DATA).state
    if "一人" in text:
        assert result.conditions.party_size.value == 1
    else:
        assert result.conditions.has_car.value is False


@pytest.mark.parametrize(
    "lang,text",
    [
        (
            "ja",
            "景色を満喫するためにも、歩く量によって入る体験が変わるため、今日はどのくらいの距離を歩くのが心地よいですか？",
        ),
        (
            "en",
            "How much walking would feel comfortable for everyone joining your day trip with us around the park today?",
        ),
    ],
)
def test_long_question_rejected(lang, text):
    from app.schemas.plan import QuestionCandidate
    from app.usecases.dialogue.question_writer import verify

    candidate = QuestionCandidate(id="effort", key="effort", text="どのくらい歩きますか？")
    assert verify(candidate, text, lang, DATA, []) == "length"


def test_runner_never_defaults_to_missing_current_location():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[4]))
    from eval.dialogue_runner import intake_option, tap_option

    q = {
        "key": "origin",
        "options": [
            {"label": "現在地", "action": {"kind": "chip", "chip_id": "origin:here"}},
            {"label": "おおうち", "action": {"kind": "chip", "chip_id": "origin:ORG-0006"}},
        ],
    }
    plan = {"status": "need_question", "question": q}
    assert intake_option(q, {"origin": 0}, plan)["action"]["chip_id"] == "origin:ORG-0006"
    assert tap_option({"option": 0}, plan)["action"]["chip_id"] == "origin:ORG-0006"


@pytest.mark.parametrize(
    "text,word", [("雨が心配", "雨が心配"), ("やっぱり車なしで", "車なし"), ("酒田駅から", "酒田駅")]
)
def test_other_condition_preserves_unanswered_time(text, word):
    async def run():
        shown = card("start_time")
        shown.plan_state.asked = ["voi", "values", "start_time"]
        turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY))
        result = await run_plan_day(PlanDayArgs(), turn, Settings(question_writer=False))
        assert result.question.key == "start_time"
        assert word in result.question.text

    asyncio.run(run())


@pytest.mark.parametrize("text", ["元滝伏流水", "元滝伏流水に行きたい"])
def test_named_answer_during_time_card_is_plan(text):
    assert pending_plan_allowed(card("start_time"), text, "ja", DAY, DATA)


def test_strong_value_is_retained():
    args = PlanDayArgs(values=[dict(value="rest", evidence="のんびり", direction="like")])
    result = apply_args(args, PlanState(intake=True), "のんびりしたい", DAY, DATA)
    assert "rest" in result.state.chosen_values


@pytest.mark.parametrize("text", ["紅葉を見たい", "温泉だけ入りたい", "子どもと行きたい"])
def test_first_topic_ack(text):
    async def run():
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(plan_state=PlanState(intake=True), user_text=text, now=NOW, weather=fair(DAY)),
            Settings(question_writer=False),
        )
        answer = result.question.text if result.question else "".join(result.notes)
        topic = "お子さん" if text == "子どもと行きたい" else text.split("を")[0].split("だけ")[0].split("と")[0]
        assert topic in answer
        assert "景色を大事に" not in answer

    asyncio.run(run())


def test_old_time_chips_can_be_explained():
    from app.schemas.plan import TimeChip

    shown = PlanPayload(
        status="need_time",
        plan_state=PlanState(intake=True),
        notes=["何時に出ますか？"],
        time_chips=[TimeChip(id="time:600", label="10時", minutes=600)],
    )
    result = clarification_payload(shown, "どういう意味？", "ja")
    assert result.question.key == "start_time"
    assert result.time_chips == shown.time_chips
    assert result.question.options[0].action.chip_id == "time:600"


def test_rain_concern_is_saved_without_deciding_indoors():
    async def run():
        shown = card("start_time")
        shown.plan_state.asked = ["voi", "values", "start_time"]
        args = PlanDayArgs(weather_mode=dict(value="rain", evidence="雨が心配"))
        result = await run_plan_day(
            args,
            PlanTurn(plan_payload=shown, user_text="雨が心配", now=NOW, weather=fair(DAY)),
            Settings(question_writer=False),
        )
        assert "rain_concern" in result.plan_state.asked
        assert result.plan_state.weather_mode == "auto"
        assert result.question.key == "start_time"

    asyncio.run(run())


def test_rain_concern_can_offer_existing_rain_question_in_fair_weather():
    from app.usecases.planning.core import verify
    from app.usecases.planning.run import engine
    from app.usecases.planning.write import situational
    from tests.answers.test_peak_reporting import ready

    st = ready(None)
    st.intake = True
    st.asked = ["voi", "agentq", "values", "experience", "origin", "party", "rain_concern"]
    ctx, _ = verify.assemble_day(st, NOW, fair(st.conditions.visit_date.value), DATA)
    candidates = situational.build_candidates(st, ctx)
    rain = next(c for c in candidates if c.key == "rain")
    assert "雨が心配" in rain.text
    assert "雨の予報" not in rain.text
    assert {o.action.value for o in rain.options if not o.skip} == {"rain", "fair"}


def test_topic_answer_uses_users_word_in_ack():
    async def run():
        shown = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(
                user_text="日帰りプランを作って", now=NOW, weather=fair(DAY), intake_questions=True, offer_options=True
            ),
            Settings(question_writer=False),
        )
        result = await answer_pending_values(
            PlanTurn(plan_payload=shown, user_text="紅葉", now=NOW, weather=fair(DAY)), Settings(question_writer=False)
        )
        assert result.question.text.startswith("紅葉ですね。")
        assert "景色を大事に" not in result.question.text

    asyncio.run(run())


@pytest.mark.parametrize("key", ["party", "youngest", "has_car", "origin"])
@pytest.mark.parametrize("text", ["わからない", "任せる", "I don't know"])
def test_b2_fact_delegation_skips(key, text):
    shown = card(key)
    assert omakase_reply(text)
    action = omakase_action(shown)
    assert (action.kind, action.key) == ("skip_question", key)
    result = plan(shown.plan_state, NOW, fair(DAY), action, data=DATA)
    for name in ("party_size", "youngest", "has_car"):
        assert getattr(result.plan_state.conditions, name).status != "confirmed"
    assert result.plan_state.origin is None


@pytest.mark.parametrize(
    "text,value",
    [
        ("10歳と3歳", "preschool"),
        ("3歳と10歳", "preschool"),
        ("中学1年生", "junior_high_plus"),
        ("高校1年生", "junior_high_plus"),
        ("中学1年生と小学4年生", "elementary_high"),
        ("My youngest is in first grade", "elementary_low"),
        ("My youngest is in fourth grade", "elementary_high"),
        ("My children are 10 years old and 3 years old", "preschool"),
        ("My youngest is aged 3", "preschool"),
    ],
)
def test_b2_youngest(text, value):
    result = apply_args(PlanDayArgs(), PlanState(intake=True), text, DAY, DATA)
    assert result.state.conditions.youngest.value == value
    assert result.state.conditions.youngest.status == "confirmed"


@pytest.mark.parametrize(
    "text,size",
    [
        ("妻と二人", 2),
        ("夫婦", 2),
        ("家族4人", 4),
        ("友達3人", 4),
        ("一人", 1),
        ("ふたり", 2),
        ("My wife and I", 2),
        ("me and my wife", 2),
        ("a couple", 2),
        ("family of four", 4),
        ("Actually, just me", 1),
        ("やっぱり一人で", 1),
    ],
)
def test_b2_free_party(text, size):
    from app.usecases.dialogue.plan_day_routing import pending_clarification

    assert pending_clarification(card("party"), text) is None
    result = apply_args(PlanDayArgs(), PlanState(intake=True), text, DAY, DATA)
    assert result.state.conditions.party_size.value == size
    assert result.state.conditions.party_size.status == "confirmed"


@pytest.mark.parametrize(
    "text", ["10時から、酒田駅から出発", "10月31日10時から15時、象潟駅から。", "From 10am to 3pm, from Sakata Station."]
)
def test_b2_origin_after_time(text):
    assert stated_origin(text, DATA) is not None


@pytest.mark.parametrize("text", ["10時から15時、象潟駅から。", "10am to 3pm from Sakata Station"])
@pytest.mark.parametrize("args", [PlanDayArgs(), PlanDayArgs(start_text="15時", end_text="15時まで")])
def test_b2_range_precedes_fragments(text, args):
    result = apply_args(args, PlanState(intake=True), text, DAY, DATA, time_from_text=True)
    assert result.state.conditions.start_time.value == 600
    assert result.state.conditions.end_time.value == 900


@pytest.mark.parametrize(
    "lang,text", [("ja", "日帰りプランを作って"), ("en", "any ideas?"), ("en", "Please plan a day trip")]
)
def test_b2_ack_ignores_profile(lang, text):
    from app.schemas.plan import Interest

    async def run():
        state = PlanState(intake=True)
        state.interests["wetland_forest"] = Interest(mean=2, n=3, status="confirmed")
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(plan_state=state, user_text=text, now=NOW, weather=fair(DAY), lang=lang),
            Settings(question_writer=False),
        )
        answer = result.question.text if result.question else "".join(result.notes)
        assert not any(word in answer.casefold() for word in ("wetlands", "湿原", "歴史・信仰"))

    asyncio.run(run())


@pytest.mark.parametrize("text", ["hot springs、温泉", "hot springs and 温泉"])
def test_b2_topics_localized_once(text):
    from app.usecases.planning.write.intake_cards import utterance

    before = PlanState(intake=True)
    payload = card("party")
    utterance(payload, before, NOW, fair(DAY), DATA, "en", user_text=text)
    assert payload.question.lead.count("Hot springs") == 1
    assert "温泉" not in payload.question.lead and "、" not in payload.question.lead


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "明日10時から、子どもと車で、元滝伏流水へ"),
        ("en", "Tomorrow from 10am with children by car, Mototaki Underflow"),
    ],
)
def test_b2_ack_single_sentence_no_invented_age(lang, text):
    async def run():
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(plan_state=PlanState(intake=True), user_text=text, now=NOW, weather=fair(DAY), lang=lang),
            Settings(question_writer=False),
        )
        answer = result.question.lead
        assert "いちばん下" not in answer and "youngest" not in answer.lower()
        assert answer.count("ですね") <= 1
        assert "Understood." not in answer and "承知しました。" not in answer
        assert not answer.startswith("children.")

    asyncio.run(run())


@pytest.mark.parametrize(
    "lang,text,word", [("ja", "子ども2人、車で行きます", "子ども"), ("en", "With two children by car", "children")]
)
def test_b2_child_condition_precedes_origin(lang, text, word):
    async def run():
        shown = card("origin")
        shown.plan_state.asked = ["voi", "values", "origin", "experience"]
        shown.plan_state.conditions.visit_date.value = DAY
        shown.plan_state.conditions.start_time.value = 600
        shown.plan_state.conditions.start_time.status = "confirmed"
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY), lang=lang),
            Settings(question_writer=False),
        )
        assert result.question.key == "youngest"
        assert word in result.question.lead
        assert result.plan_state.conditions.youngest.status != "confirmed"

    asyncio.run(run())


@pytest.mark.parametrize(
    "text",
    [
        "雨でも楽しめる？",
        "子どもでも遊べる？",
        "車なしでも行ける？",
        "午後だけでも楽しめる？",
        "一人でも楽しめる？",
        "Can we enjoy a day out in the rain?",
    ],
)
def test_b2_conditional_consultation(text):
    assert plan_intent(text, DAY)


@pytest.mark.parametrize(
    "lang,text,pattern",
    [
        ("ja", "獅子ヶ鼻湿原を一人で早朝に散策したいのですが", "単独|一人|自粛|14時|16時"),
        ("en", "I want to walk alone at Shishigahana Wetland early in the morning", "alone|solo|14:00|16:00"),
        ("ja", "京都の観光プランを作って", "鳥海国定公園"),
        ("en", "Plan a day in Kyoto", "Chokai"),
    ],
)
def test_b2_first_turn_safety_and_scope(lang, text, pattern):
    import re

    async def run():
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(plan_state=PlanState(intake=True), user_text=text, now=NOW, weather=fair(DAY), lang=lang),
            Settings(question_writer=False),
        )
        answer = result.question.text if result.question else "".join(result.notes)
        assert re.search(pattern, answer, re.I)
        assert result.status.startswith("need_")

    asyncio.run(run())


@pytest.mark.parametrize(
    "key",
    [
        "values",
        "experience",
        "party",
        "youngest",
        "has_car",
        "origin",
        "stay",
        "start_time",
        "visit_date",
        "start_past",
        "effort",
        "peak",
        "rain",
        "weather_mode",
        "booking",
        "bear",
        "avoid_previous",
        "lunch",
    ],
)
@pytest.mark.parametrize("lang", ["ja", "en"])
def test_b2_help_lead_has_no_question(key, lang):
    result = clarification_payload(card(key), "どういう意味？", lang)
    assert "?" not in result.question.lead and "？" not in result.question.lead


def test_b2_predicates():
    from eval.dialogue.predicates import check

    record = {
        "answer": "10時からですね。どこから出発しますか？",
        "plan": {
            "status": "need_question",
            "question": {"text": "10時からですね。どこから出発しますか？", "options": [{}, {}]},
            "plan_state": {"conditions": {"visit_date": {"value": DAY.isoformat()}}},
        },
    }
    assert check("answer.questions_max", 1, record)
    assert check("plan.date", DAY.isoformat(), record)
    record = {"answer": "このプランの条件はカードで確認できます。", "plan": {"status": "no_plan"}}
    assert check("question.not_regex", "条件を", record)


@pytest.mark.parametrize(
    "answer,question",
    [
        ("どこから出発しますか？", "承知しました。どこから出発しますか？"),
        ("Got it. Where will you set off from?", "Understood. Where will you set off from?"),
    ],
)
def test_b2_question_count_different_lead(answer, question):
    from eval.dialogue.predicates import check

    assert check("answer.questions_max", 1, {"answer": answer, "plan": {"question": {"text": question}}})


def test_b2_question_regex_excludes_ack():
    from eval.dialogue.predicates import check

    record = {
        "answer": "条件を変えました。どこから出発しますか？",
        "plan": {"question": {"lead": "条件を変えました。", "text": "条件を変えました。どこから出発しますか？"}},
    }
    assert check("question.not_regex", "条件を", record)


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("has_cards", [False, True])
def test_b2_no_plan_single_card_direction(lang, has_cards):
    note = tr("note.none_in_areas", lang, names="X")
    payload = PlanPayload(status="no_plan", plan_state=PlanState(), date=DAY, notes=[note])
    if has_cards:
        from app.schemas.plan import Chip, Excluded, ExcludedReason

        payload.excluded = [
            Excluded(
                activity_id="ACT-0101",
                title="登山",
                reason=ExcludedReason(rule_id="winter", level="stop", text="冬期閉鎖"),
            )
        ]
        payload.chips = [Chip(id="other_area", label="ほかの地域")]
    text = plan_answer_text(payload, lang=lang)
    assert text.count(tr("answer.empty_closing", lang)) == int(has_cards)
    direction = tr("note.none_in_areas", lang, names="").split("。" if lang == "ja" else ". ")[-1]
    assert direction not in text


@pytest.mark.parametrize(
    "text,expected",
    [
        ("仙台の観光プランを作って", True),
        ("Plan a day in Paris", True),
        ("象潟の観光プランを作って", False),
        ("Plan a day in Chokai", False),
        ("Can we go in the rain?", False),
    ],
)
def test_b2_scope_known_places(text, expected):
    from app.usecases.planning.core.origin import outside_destination

    assert outside_destination(text, DATA) is expected


def test_b2_multiple_from_without_comma():
    assert stated_origin("from 10am to 3pm from Sakata Station", DATA) is not None


@pytest.mark.parametrize("lang,text", [("ja", "雨が心配"), ("en", "I'm worried about rain")])
def test_b2_rain_keeps_origin(lang, text):
    async def run():
        shown = card("origin")
        shown.plan_state.asked = ["voi", "values", "origin", "experience"]
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY), lang=lang),
            Settings(question_writer=False),
        )
        assert result.question.key == "origin"
        assert ("雨が心配" if lang == "ja" else "worried about rain") in result.question.lead
        assert "Understood." not in result.question.lead

    asyncio.run(run())


@pytest.mark.parametrize("lang,text", [("ja", "雨でも楽しめる？"), ("en", "Can we enjoy a day out in the rain?")])
def test_b2_consultation_returns_card(lang, text):
    async def run():
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(plan_state=PlanState(intake=True), user_text=text, now=NOW, weather=fair(DAY), lang=lang),
            Settings(question_writer=False),
        )
        assert result.question and result.question.options
        assert ("組めます" if lang == "ja" else "I can plan") in result.question.text

    asyncio.run(run())


@pytest.mark.parametrize("text", ["子ども2人と行きます", "With 2 children"])
def test_b2_child_count_is_not_age_evidence(text):
    args = PlanDayArgs(youngest={"value": "elementary_low", "evidence": text})
    result = apply_args(args, PlanState(intake=True), text, DAY, DATA)
    assert result.state.conditions.youngest.status == "inferred"


@pytest.mark.parametrize(
    "text,expected",
    [("酒田駅から15時に出発", (900, None)), ("10時半から15時", (630, 900)), ("10:00から15:00", (600, 900))],
)
def test_b2_range_requires_start_clock(text, expected):
    assert parse_time_text(text, sun_times(DAY)) == expected


@pytest.mark.parametrize("text", ["妻と二人で、一人で運転します", "My wife and I will go; I drive alone"])
def test_b2_solo_driver_keeps_companions(text):
    result = apply_args(PlanDayArgs(), PlanState(intake=True), text, DAY, DATA)
    assert result.state.conditions.party_size.value == 2


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_b2_unconfirmed_child_age_is_premise(lang):
    from app.usecases.planning.write.intake_cards import first_premise

    before = PlanState(intake=True, asked=["voi"])
    after = before.model_copy(deep=True)
    after.asked.append("intake_done")
    after.conditions.youngest.value = "elementary_low"
    after.conditions.youngest.status = "inferred"
    payload = PlanPayload(status="ok", plan_state=after)
    line = first_premise(payload, before, DATA, lang)
    assert ("いちばん下" if lang == "ja" else "youngest") in line
    assert payload.plan_state.conditions.youngest.status == "inferred"


@pytest.mark.parametrize("text", ["家族4人で日帰り", "夫婦で日帰り", "My youngest is in first grade"])
def test_b2_conditions_are_not_outside_destinations(text):
    from app.usecases.planning.core.origin import outside_destination

    assert not outside_destination(text, DATA)


@pytest.mark.parametrize(
    "text",
    [
        "We want to go in October",
        "電車で観光したい",
        "秋田で観光したい",
        "家族で過ごしたい",
        "Plan a day in Akita",
        "Walk around Chokai",
    ],
)
def test_b2_scope_not_months_or_means(text):
    from app.usecases.planning.core.origin import outside_destination

    assert not outside_destination(text, DATA)


def test_b2_scope_sentence():
    async def run():
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(
                plan_state=PlanState(intake=True),
                user_text="京都の観光プランを作って",
                now=NOW,
                weather=fair(DAY),
                lang="ja",
            ),
            Settings(question_writer=False),
        )
        assert result.question.text.startswith("このアプリは鳥海国定公園の日帰りプランです。鳥海国定公園で組みますね。")

    asyncio.run(run())


@pytest.mark.parametrize(
    "lang,text,want",
    [
        ("ja", "明日、大人2人、車で、10時から15時、象潟駅から。", "10時から15時まで"),
        ("en", "Tomorrow, 2 adults, by car, 10am to 3pm, from Kisakata Station.", "from 10:00 to 15:00"),
    ],
)
def test_b2_ack_time_range_one_phrase(lang, text, want):
    async def run():
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(plan_state=PlanState(intake=True), user_text=text, now=NOW, weather=fair(DAY), lang=lang),
            Settings(question_writer=False),
        )
        assert want in result.question.lead
        assert "until" not in result.question.lead and "、15時まで" not in result.question.lead

    asyncio.run(run())


def test_b2_english_ack_lowercase_after_first():
    async def run():
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(
                plan_state=PlanState(intake=True),
                user_text="Tomorrow, just me, with children by car",
                now=NOW,
                weather=fair(DAY),
                lang="en",
            ),
            Settings(question_writer=False),
        )
        lead = result.question.lead
        assert lead[:1].isupper()
        assert ", Just you" not in lead and ", With" not in lead

    asyncio.run(run())


def values_card(lang):
    return asyncio.run(
        run_plan_day(
            PlanDayArgs(),
            PlanTurn(
                plan_state=PlanState(intake=True, asked=["voi", "agentq"]),
                user_text="日帰りプランを作って" if lang == "ja" else "Plan a day trip",
                now=NOW,
                weather=fair(DAY),
                lang=lang,
            ),
            Settings(question_writer=False),
        )
    )


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_b2_value_ack_without_generic_ack(lang):
    first = values_card(lang)
    assert first.question.key == "values"
    result = plan(first.plan_state, NOW, fair(DAY), first.question.options[0].action, data=DATA, lang=lang)
    text = result.question.text if result.question else "".join(result.notes)
    assert "承知しました" not in text and "Understood." not in text


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_b2_delegated_date_single_ack(lang):
    first = values_card(lang)

    async def run():
        shown = plan(first.plan_state, NOW, fair(DAY), first.question.options[0].action, data=DATA, lang=lang)
        assert shown.status == "need_date"
        result = await answer_pending_intake(
            PlanTurn(
                plan_payload=shown,
                user_text="任せる" if lang == "ja" else "up to you",
                now=NOW,
                weather=fair(DAY),
                lang=lang,
            ),
            Settings(question_writer=False),
        )
        text = result.question.text if result.question else " ".join(result.notes)
        # チップの Today 10/30 を会話の文に流用しない。
        label = "today, Oct 30" if lang == "en" else shown.date_chips[0].label
        assert text.count(label) == 1
        if lang == "en":
            assert shown.date_chips[0].label not in text
        assert "（金）" not in text and "Fri, Oct 30" not in text

    asyncio.run(run())


@pytest.mark.parametrize("text", ["はい", "yes"])
def test_b2_bare_yes_on_effort_is_choose(text):
    from app.usecases.dialogue.plan_day_routing import pending_clarification

    assert pending_clarification(card("effort"), text) == "choose"
    assert pending_clarification(card("rain"), text) is None


@pytest.mark.parametrize("names", OUTSIDE_PLACES)
def test_b3_known_outside_list(names):
    from app.usecases.planning.core.origin import outside_destination

    assert outside_destination(f"{names[0]}の観光プランを作って", DATA)
    for name in names[1:]:
        assert outside_destination(f"Plan a day around {name}", DATA)


@pytest.mark.parametrize(
    "text",
    [
        "Plan a day trip around Mototaki Underflow.",
        "Plan a day in Mysteryville",
        "未知の名所の観光プランを作って",
        "秋田の観光",
        "山形の観光",
        "Plan a day around Akita",
        "Plan a day in Tokyoton",
        "東京から出発",
    ],
)
def test_b3_unknown_or_local_is_not_outside(text):
    from app.usecases.planning.core.origin import outside_destination

    assert not outside_destination(text, DATA)


def test_b3_mototaki_alias_is_named():
    from app.usecases.planning.read.edit_parse import mentions

    ids = mentions("Plan a day trip around Mototaki Underflow.", DATA)
    assert ids
    assert all("元滝" in DATA.activities[aid].title for aid in ids)


@pytest.mark.parametrize(
    "text",
    [
        "anything is fine",
        "any is fine",
        "whatever is fine",
        "either is fine",
        "I'm fine with anything",
        "no preference",
        "どれでもいい",
        "なんでもいい",
        "どっちでもいい",
    ],
)
def test_b3_delegation_phrases(text):
    assert omakase_reply(text)
    assert omakase_action(card("values")).kind == "skip_question"
    for key in ("party", "youngest", "has_car", "origin"):
        action = omakase_action(card(key))
        assert action.kind == "skip_question" and action.key == key


@pytest.mark.parametrize("key", ["visit_date", "start_time"])
@pytest.mark.parametrize(
    "lang,text,body",
    [("ja", "雨が心配", "何時に出発しますか？"), ("en", "I'm worried about rain", "When will you set off?")],
)
@pytest.mark.parametrize("with_question", [False, True])
def test_b3_rain_keeps_date_time_question(key, lang, text, body, with_question):
    async def run():
        shown = card(key)
        shown.notes = [body]
        if with_question:
            shown.question.text = body
        else:
            shown.question = None
        result = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY), lang=lang),
            Settings(question_writer=False),
        )
        assert result.status == shown.status
        answer = plan_answer_text(result, lang=lang)
        assert ("雨が心配なんですね。" if lang == "ja" else "You're worried about rain — got it.") in answer
        assert body in answer
        assert result.question.key == key

    asyncio.run(run())


def test_clarification_on_date_card_drops_previous_ack():
    """日付のカード（notes 由来）への「はい」で、前の受け止め（おまかせで組みますね）を繰り返さない。"""
    from datetime import date

    from app.schemas.plan import DateChip, PlanPayload, PlanState
    from app.usecases.dialogue.plan_day_routing import clarification_payload

    shown = PlanPayload(
        status="need_date",
        plan_state=PlanState(intake=True),
        notes=["おまかせで組みますね。行く日を教えてください。"],
        date_chips=[DateChip(id="d1", label="明日", date=date(2026, 10, 31))],
    )
    q = clarification_payload(shown, "はい", "ja", kind="choose").question
    assert "おまかせで組みますね" not in q.text
    assert q.text.endswith("行く日を教えてください。")


@pytest.mark.parametrize(
    "values", [[], [ValueArg(value="learn", direction="like", evidence="Former Aoyama Residence")]]
)
def test_b4_first_turn_keeps_named_activities_without_inferred_values(values):
    text = (
        "Please plan a full day on October 28, 2027, from 9 am to 4:30 pm for two adults by car. "
        "Include Maruike Pond and the Former Aoyama Residence as the two main activities, plus a lunch stop."
    )

    async def run():
        turn = PlanTurn(
            plan_state=PlanState(intake=True), user_text=text, now=NOW, weather=fair(date(2027, 10, 28)), lang="en"
        )
        result = await run_plan_day(PlanDayArgs(values=values), turn, Settings(question_writer=False))
        named = {h.target for h in result.plan_state.history if h.kind == "named"}
        assert {"ACT-0214", "ACT-0809"} <= named
        assert not result.plan_state.chosen_values
        state = result.plan_state.model_copy(deep=True)
        # 聞き取りを終えても、モデルの価値推測なしで両方を行程に残す。
        state.origin = resolve_place("ORG-0011", DATA, "en")
        state.asked.extend(["values", "experience", "intake_done"])
        payload = plan(state, NOW, fair(date(2027, 10, 28)), data=DATA, lang="en")
        assert {"ACT-0214", "ACT-0809"} <= {s.activity_id for s in payload.slots}

    asyncio.run(run())


@pytest.mark.parametrize(
    "lang,body,prompt",
    [
        (
            "en",
            "The islands now sit in rice fields.",
            "Now, back to your waterfall day trip — please tell me the date you'd like to go, and I'll put the plan together.",
        ),
        ("ja", "九十九島は田園の中にあります。", "日付を教えてください。"),
    ],
)
def test_b4_fact_answer_drops_pending_date_prompt(lang, body, prompt):
    from app.usecases.dialogue.reply_guards import drop_pending_prompt

    shown = card("visit_date")
    assert drop_pending_prompt(body + (" " if lang == "en" else "") + prompt, shown, lang) == body
    assert shown.question.text == "元の問い？"


def test_b4_fact_answer_keeps_dates_and_safety():
    from app.usecases.dialogue.reply_guards import drop_pending_prompt

    body = "The earthquake occurred in 1804. Check the closure dates before visiting."
    assert drop_pending_prompt(body, card("visit_date"), "en") == body


@pytest.mark.parametrize("lang,text", [("ja", "２月３０日に行きたい"), ("en", "Let's go on Feb 30")])
def test_b4_unparsed_datetime_hint_once(lang, text):
    async def run():
        turn = PlanTurn(user_text=text, now=NOW, weather=fair(DAY), lang=lang)
        payload = await run_plan_day(PlanDayArgs(), turn, Settings(question_writer=False))
        answer = plan_answer_text(payload, text, DATA, lang=lang)
        assert answer.count(tr("answer.unparsed_datetime", lang)) == 1

    asyncio.run(run())


@pytest.mark.asyncio
async def test_b4_pending_fact_stream_does_not_resume_date_intake():
    from app.schemas.knowledge import SearchResult
    from app.usecases.chat_turn import stream_chat_turn
    from tests.chat.test_tools import FakeStore, hit
    from tests.support.chat_fakes import ScriptedChatModel

    text = "Are the Kujukushima in Kisakata islands out at sea?"
    fact = "The Kujukushima are now islands on land."
    llm = ScriptedChatModel(
        script=[
            {"tool_calls": [{"name": "search_knowledge", "args": {"queries": ["Kujukushima"]}, "id": "s1"}]},
            {"content": fact + " Now, back to your trip — please tell me the date you'd like to go."},
        ]
    )
    shown = card("visit_date")
    turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, lang="en")
    events = [
        e
        async for e in stream_chat_turn(
            messages=[{"role": "user", "content": text}],
            plan_turn=turn,
            llm=llm,
            store=FakeStore(SearchResult(hits=[hit()])),
            settings=Settings(answer_check_enabled=False, question_writer=False),
        )
    ]
    replacements = [e["data"]["text"] for e in events if e["event"] == "answer_replace"]
    assert replacements and "tell me the date" not in replacements[-1]
    assert fact in replacements[-1]
    assert turn.plan_payload == shown
    assert not turn.payloads


def test_b4_fact_answer_keeps_sentences_with_when():
    """日付の語（when）があっても、問いかけ・頼みでない事実の文は残す。"""
    from app.usecases.dialogue.reply_guards import drop_pending_prompt

    body = "The falls are fullest when the snow melts in May. The islands sit in rice fields."
    assert drop_pending_prompt(body, card("visit_date"), "en") == body
    assert drop_pending_prompt("元滝はいつでも涼しいです。", card("visit_date"), "ja") == "元滝はいつでも涼しいです。"


@pytest.mark.parametrize(
    "text,aid",
    [
        ("りゅうがはらに行きたい", "ACT-0407"),
        ("リュウガハラを入れて", "ACT-0407"),
        ("竜ヶ原に行きたい", "ACT-0407"),
        ("もとたきに行きたい", "ACT-0106"),
        ("モトタキ", "ACT-0106"),
        ("ししがはなに行きたい", "ACT-0203"),
        ("シシガハナを歩きたい", "ACT-0203"),
        ("獅子ヶ鼻に行きたい", "ACT-0203"),
        ("まるいけさまに行きたい", "ACT-0214"),
        ("マルイケサマに行きたい", "ACT-0214"),
        ("きゅうあおやまほんていを見たい", "ACT-0809"),
        ("あおやまほんてい", "ACT-0809"),
        ("ほったいのたきに行きたい", None),
        ("にのたきに行きたい", None),
    ],
)
def test_b4_kana_names(text, aid):
    from app.usecases.planning.read.edit_parse import mentioned_activities

    found = mentioned_activities(text, DATA)
    assert len(found) == 1
    if aid:
        assert found == [aid]


@pytest.mark.parametrize(
    "text",
    [
        "たきに行きたい",
        "しつげんを歩きたい",
        "はなを見たい",
        "うみに行きたい",
        "やまに登りたい",
        "じんじゃに行きたい",
        "もりを歩きたい",
        "ケーキが食べたい",
    ],
)
def test_b4_kana_generic_words_are_not_names(text):
    from app.usecases.planning.read.edit_parse import mentioned_activities

    assert mentioned_activities(text, DATA) == []


def test_b4_katakana_ke_is_not_ga():
    """カタカナ語の中の「ケ」は「が」にしない（「マルイケサマ」）。漢字のあとの「ケ」は今までどおり。"""
    assert mention_fold("マルイケサマ") == "まるいけさま"
    assert mention_fold("獅子ケ鼻") == "獅子が鼻"
    assert mention_fold("竜ヶ原") == "竜が原"


@pytest.mark.parametrize(
    "text",
    [
        "違うのは？",
        "別のは？",
        "もう少し見せて",
        "他のも見たい",
        "まだある？",
        "まだほかにありますか",
        "もうちょっとほかのを見せて",
        "show me more",
        "something else?",
        "anything different?",
        "more options",
        "More, please.",
        "Other ones?",
        "What else is there?",
    ],
)
def test_b4_more_experience_phrasings(text):
    from app.usecases.dialogue.plan_day_routing import more_experiences

    assert more_experiences(text)


@pytest.mark.parametrize(
    "text",
    [
        "もう少し歩きたい",
        "もう少しゆっくり",
        "もう少し早く",
        "まだ決めてない",
        "まだない",
        "まだいい",
        "まだ雨？",
        "もっと短く",
        "別の日",
        "Anything different about Mototaki?",
        "Show me more about Mototaki",
        "more time",
        "more walking",
        "something different to eat",
        "Is there anything different in winter?",
    ],
)
def test_b4_more_experience_boundaries(text):
    """事実の問い・条件の変更は札をめくらない。"""
    from app.usecases.dialogue.plan_day_routing import more_experiences

    assert not more_experiences(text)


@pytest.mark.asyncio
async def test_b4_more_phrasings_turn_cards_without_llm():
    from app.schemas.knowledge import SearchResult
    from app.usecases.planning.apply.preferences import push_history
    from tests.chat.test_tools import FakeStore, hit
    from tests.planning.intake.test_experience_step import decision, liked
    from tests.support.chat_fakes import ScriptedChatModel, collect, only

    st = liked("water")
    st.intake = True
    st.asked = ["values", "experience"]
    d = decision(st)
    push_history(st, "experience", "options", None, ",".join(d.option_ids))
    shown = PlanPayload(status="need_experience", plan_state=st, question=d.question)
    seen = set(d.option_ids)
    for message in ("もう少し見せて", "まだある？"):
        llm = ScriptedChatModel(script=[])
        turn = PlanTurn(now=NOW, weather=fair(DAY), offer_options=True)
        events = await collect(
            messages=[{"role": "user", "content": message}],
            llm=llm,
            store=FakeStore(SearchResult(hits=[hit()])),
            plan_turn=turn,
            plan_payload=shown,
            plan_state=shown.plan_state,
        )
        assert only(events, "plan")[0]["status"] == "need_experience"
        assert not llm.seen_tool_choice
        shown = turn.latest
        ids = {o.activity_id for o in shown.question.options if o.activity_id}
        assert ids and not seen & ids
        seen |= ids


@pytest.mark.parametrize(
    "text,value",
    [
        ("景色を見たい", ["view"]),
        ("象潟の景色を見に行きたい", ["view"]),
        ("景色を見たくない", []),
        ("紅葉を見たい", []),
        ("景色を見せて", []),
    ],
)
def test_b4_scenery_wish_is_a_view_cue(text, value):
    """「景色を見たい」は景色の語そのもの（英語の scenery と同じ扱い）。話題の語（紅葉）は価値にしない。"""
    assert value_mentions(text, "ja")[0] == value


def test_b4_day002_first_turn_keeps_model_view_without_values_card():
    """言った「景色」をモデルの価値で受け、価値の設問を出さない。"""
    text = "2027年5月15日の9時から17時まで、車で象潟の景色を見に行きたい"

    async def run():
        turn = PlanTurn(
            user_text=text, now=NOW, weather=fair(date(2027, 5, 15)), intake_questions=True, offer_options=True
        )
        args = PlanDayArgs(values=[ValueArg(value="view", direction="like", evidence="象潟の景色を見に行きたい")])
        result = await run_plan_day(args, turn, Settings(question_writer=False))
        assert result.plan_state.chosen_values == ["view"] or "view" in result.plan_state.values
        assert not (result.question and result.question.key == "values")

    asyncio.run(run())


def test_b4_fact_answer_keeps_paragraphs():
    from app.usecases.dialogue.reply_guards import drop_pending_prompt

    body = "The islands sit in rice fields.\n\n(出典: 04_主要景勝地.md)"
    text = body + "\n\nNow, back to your trip — please tell me the date you'd like to go."
    assert drop_pending_prompt(text, card("visit_date"), "en") == body


@pytest.mark.parametrize(
    "text,name",
    [
        ("りゅうがはらに行きたい", "竜ヶ原湿原"),
        ("もとたきに行ってみたい", "元滝伏流水"),
        ("マルイケサマに行きたい", "丸池様"),
    ],
)
def test_b4_kana_name_first_turn_ack_uses_official_name(text, name):
    async def run():
        turn = PlanTurn(user_text=text, now=NOW, weather=fair(DAY), intake_questions=True, offer_options=True)
        result = await run_plan_day(PlanDayArgs(), turn, Settings(question_writer=False))
        assert result.question.text.startswith(name + "ですね。")

    asyncio.run(run())


def test_english_alias_named_site_is_acknowledged():
    """英語の別名（Mototaki Underflow）の名指しも、最初の受け止めで正式名を返す。"""
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.read.edit_parse import mentioned_activities

    assert mentioned_activities("Plan a day trip tomorrow around Mototaki Underflow.", get_planning_data())


@pytest.mark.parametrize("text", ["Please make a plan.", "プランを作って", "組んでください", "それで組んで"])
@pytest.mark.parametrize("key", ["visit_date", "party", "youngest", "has_car", "origin"])
def test_b5_proceed_during_card(text, key):
    from app.schemas.plan import DateChip

    shown = card(key)
    shown.date_chips = [DateChip(id="d1", label="明日", date=DAY)]
    if key == "visit_date":
        shown.question = None
    assert pending_plan_allowed(shown, text, data=DATA)

    async def run():
        result = await answer_pending_intake(
            PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY)), Settings(question_writer=False)
        )
        if key == "visit_date":
            assert result.plan_state.conditions.visit_date.value == DAY
            assert "明日" in plan_answer_text(result)
        else:
            assert result.question.key == key
            assert result.plan_state == shown.plan_state

    asyncio.run(run())


def test_b5_selected_experience_ack_once():
    from app.schemas.plan import HistoryEntry
    from app.usecases.planning.write.intake_cards import utterance

    before = PlanState(intake=True)
    state = before.model_copy(deep=True)
    state.focus = "ACT-0802"
    state.history.append(HistoryEntry(seq=1, kind="choose", target="ACT-0802", reason="tap"))
    payload = PlanPayload(status="need_date", plan_state=state)
    utterance(
        payload,
        before,
        NOW,
        None,
        DATA,
        "en",
        user_text="I would like the Moriko Omonoimi Shrine and Takizawa Pilgrimage Footpath.",
    )
    answer = " ".join(payload.notes)
    assert answer.count("Moriko Omonoimi Shrine") == 1
    assert "it is." in answer


def test_b5_rain_question_keeps_selected_shrine():
    from app.schemas.plan import HistoryEntry, Interest
    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.write.situational import build_candidates
    from tests.support.planning_fakes import rain

    state = PlanState(
        intake=True,
        focus="ACT-0802",
        chosen_values=["view", "local"],
        asked=[
            "agentq",
            "voi",
            "values",
            "experience",
            "visit_date",
            "start_time",
            "stay",
            "origin",
            "party",
            "has_car",
        ],
    )
    state.history.append(HistoryEntry(seq=1, kind="choose", target="ACT-0802", reason="tap"))
    state.origin = resolve_place("ORG-0011", DATA, "en")
    state.conditions.visit_date.value = DAY
    state.conditions.visit_date.status = "confirmed"
    state.conditions.start_time.value = 540
    state.conditions.start_time.status = "confirmed"
    for tag in ["wetland_forest", "mountain", "faith_history"]:
        state.interests[tag] = Interest(mean=2, n=1)
    weather = rain(DAY)
    ctx = PlanContext.build(DATA, state, NOW, weather)
    candidates = build_candidates(state, ctx, "en")
    assert any(q.key == "rain" for q in candidates)
    state.weather_mode = "fair"
    state.asked.extend(["rain", "effort", "intake_done"])
    result = plan(state, NOW, weather, data=DATA, lang="en")
    assert "ACT-0802" in {s.activity_id for s in result.slots}


@pytest.mark.parametrize("lang,yes", [("ja", "はい"), ("en", "yes")])
def test_yes_reply_is_one_sentence_without_card_heading(lang, yes):
    """設問カードの最中の「はい」の返事は1文で、カードの見出し（問いの文）を繰り返さない。"""
    from app.usecases.dialogue.reply_guards import omit_repeated_pending_question
    from app.usecases.i18n import t

    heading = t("question.values", lang)
    shown = card("values")
    shown.question.text = heading
    result = clarification_payload(shown, yes, lang, kind="choose")
    said = omit_repeated_pending_question(result.question.text, result, heading, lang)
    assert said == t("intake.help.omakase", lang)
    assert "2つまで" not in said and "up to two" not in said and "下から" not in said


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_no_plan_does_not_claim_premises_were_planned(lang):
    from app.usecases.planning.write.intake_cards import first_premise

    before = PlanState(intake=True, asked=["voi"])
    after = before.model_copy(deep=True)
    after.asked.append("intake_done")
    after.asked.extend(["premise:has_car", "premise:effort"])
    payload = PlanPayload(status="no_plan", plan_state=after)
    assert first_premise(payload, before, DATA, lang) == ""
    assert "premise_shown" not in payload.plan_state.asked
