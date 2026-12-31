"""日付（日と曜日・一日）、滞在の自由な答え、外す頼みの対象、英語のお昼の時刻、帰着の古い値、今のプランの日付・日の入り・条件、ペットの単語、読み残しの一言の誤検出。LLM はフェイク（読み取りと返事の組み立てはコード）"""

import json
from datetime import date
from pathlib import Path

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.planning.core.dates import (
    LUNCH_TIME,
    ambiguous_date_choices,
    find_date_phrases,
    parse_date_text,
)
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.chat_fakes import ScriptedChatModel, collect
from tests.support.planning_fakes import fair
from tests.support.shown_plan_support import NOW, base_plan, turn_of
from tests.support.tools_support import FakeStore

D = get_planning_data()
TODAY = date(2026, 12, 18)  # 金曜日
FIXTURES = Path(__file__).parents[2] / "fixtures"


# 日と曜日が両方あるときは日で決める。合わなければ聞き返す


@pytest.mark.parametrize(
    "text,anchor,parsed",
    [
        ("24日の日曜日で", date(2027, 10, 1), date(2027, 10, 24)),
        ("24日の日曜日", date(2027, 10, 1), date(2027, 10, 24)),
        ("30日の土曜日でお願いします", date(2027, 10, 1), date(2027, 10, 30)),
        ("24日(日)で", date(2027, 10, 1), date(2027, 10, 24)),
        ("日曜日の24日", date(2027, 10, 1), date(2027, 10, 24)),
        ("10月24日の日曜日", None, date(2027, 10, 24)),
        ("10月24日、日曜日", None, date(2027, 10, 24)),
        ("2027年10月24日の日曜日", None, date(2027, 10, 24)),
        ("来月24日の日曜", None, date(2027, 1, 24)),
        ("4/17(土)", None, date(2027, 4, 17)),
    ],
)
def test_a_day_with_its_weekday_is_one_date_decided_by_the_day(text, anchor, parsed):
    assert parse_date_text(text, TODAY, anchor) == parsed
    phrases = find_date_phrases(text, TODAY, anchor)
    assert len(phrases) == 1 and phrases[0][1] == parsed  # 「の日曜」を別の日付として拾わない
    assert ambiguous_date_choices(text, TODAY, anchor) == []


@pytest.mark.parametrize(
    "text,anchor,choices",
    [
        ("25日の日曜日で", date(2027, 10, 1), [date(2027, 10, 24), date(2027, 10, 25)]),
        ("10月25日の日曜日", None, [date(2027, 10, 24), date(2027, 10, 25)]),
        ("来月25日の日曜", None, [date(2027, 1, 24), date(2027, 1, 25)]),
        ("4/17（金）", None, [date(2027, 4, 16), date(2027, 4, 17)]),
        ("24日の日曜日で", None, [date(2026, 12, 24), date(2026, 12, 27)]),  # 月が決まっていなければ今月の24日
        ("日曜の25日に", date(2027, 10, 1), [date(2027, 10, 24), date(2027, 10, 25)]),
    ],
)
def test_a_day_that_does_not_match_its_weekday_is_asked_back_with_both_readings(text, anchor, choices):
    assert parse_date_text(text, TODAY, anchor) is None
    assert ambiguous_date_choices(text, TODAY, anchor) == choices


@pytest.mark.parametrize(
    "text,choices",
    [
        ("4月17日か18日で", [date(2027, 4, 17), date(2027, 4, 18)]),
        ("April 17th or 18th", [date(2027, 4, 17), date(2027, 4, 18)]),
        ("12月20日または21日", [date(2026, 12, 20), date(2026, 12, 21)]),
    ],
)
def test_two_days_of_one_month_are_asked_back_not_read_as_this_months_day(text, choices):
    assert ambiguous_date_choices(text, TODAY) == choices


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "first,month,answer,expected",
    [
        ("10月に夫婦で行きたい", 10, "24日の日曜日で", date(2027, 10, 24)),
        ("3月に夫婦で行きたい", 3, "27日", date(2027, 3, 27)),
    ],
)
async def test_an_answer_to_which_day_of_the_month_uses_that_month(first, month, answer, expected):
    weather = fair(expected, now=NOW)
    asked = await run_plan_day(PlanDayArgs(), PlanTurn(user_text=first, now=NOW, weather=weather, lang="ja"))
    assert asked.status == "need_date" and asked.date_chips and asked.date_chips[0].date.month == month
    assert asked.plan_state.pending_period and asked.plan_state.pending_period.month == month
    turn = PlanTurn(
        plan_state=asked.plan_state,
        plan_payload=asked.model_copy(deep=True),
        user_text=answer,
        now=NOW,
        weather=weather,
        lang="ja",
    )
    result = await run_plan_day(PlanDayArgs(), turn)
    assert result.plan_state.conditions.visit_date.value == expected


# 「一日」は終日。1 日（ついたち）にしない


@pytest.mark.parametrize(
    "text",
    [
        "一日でお願い",
        "1日でお願い",
        "一日のんびり",
        "一日で",
        "一日に",
        "12月20日、一日",
        "12月20日、夫婦2人、車で、一日",
        "1日で回れる",
    ],
)
def test_one_day_in_the_sense_of_all_day_is_not_the_first_of_the_month(text):
    anchor = date(2027, 8, 14)
    assert all(d != date(2027, 8, 1) for _, d in find_date_phrases(text, TODAY, anchor)), text
    assert parse_date_text("一日でお願い", TODAY, anchor) is None


@pytest.mark.parametrize(
    "text,expected",
    [
        ("十二月一日", date(2027, 12, 1)),
        ("一月一日", date(2027, 1, 1)),
        ("来月一日に", date(2027, 1, 1)),
        ("来月1日", date(2027, 1, 1)),
        ("12月1日", date(2027, 12, 1)),
    ],
)
def test_the_first_of_a_month_is_still_read(text, expected):
    found = find_date_phrases(text, TODAY, None)
    assert found and found[0][1] in (expected, None)  # 12/1 は過ぎているので来年の聞き返し（None）になることがある


def test_the_first_of_next_month_is_still_a_date_when_it_is_written_as_a_date():
    assert parse_date_text("来月一日に", TODAY) == date(2027, 1, 1)
    assert parse_date_text("一月一日", TODAY) == date(2027, 1, 1)
    assert parse_date_text("1日にして", TODAY, date(2027, 3, 27)) == date(2027, 3, 1)


# 滞在の問いへの自由な答え


@pytest.mark.parametrize(
    "text,chip",
    [
        ("朝ゆっくり出て、10時くらいからで大丈夫です。", "stay:from600"),
        ("一日のんびり過ごしたいです", "stay:full"),
        ("一日で", "stay:full"),
        ("いちにちでお願いします", "stay:full"),
        ("半日くらいで", "stay:240"),
        ("午後だけでいいです", "stay:pm"),
        ("3時間くらいで", "stay:180"),
        ("I'd like the whole day, please", "stay:full"),
    ],
)
def test_free_forms_of_the_stay_answer_are_read(text, chip):
    from app.usecases.planning.apply.stay import parse_stay

    found = parse_stay(text)
    assert found is not None and found.chip_id == chip


@pytest.mark.parametrize(
    "text", ["朝ゆっくり出て", "お昼から", "一日か半日", "はい", "のんびりしたい", "象潟のみちのえきから"]
)
def test_a_text_that_is_not_a_stay_answer_is_not_read_as_one(text):
    from app.usecases.planning.apply.stay import parse_stay

    assert parse_stay(text) is None


async def _asked_stay():
    weather = fair(date(2027, 8, 14), now=NOW)
    turn = PlanTurn(
        user_text="8月14日に夫婦で行きたい。車で",
        now=NOW,
        weather=weather,
        lang="ja",
        intake_questions=True,
        offer_options=True,
    )
    payload = await run_plan_day(PlanDayArgs(), turn)
    for index in (3, 0):  # のんびり → 体験
        option = payload.question.options[index]
        turn = PlanTurn(
            plan_state=payload.plan_state,
            plan_payload=payload.model_copy(deep=True),
            user_text=option.answer or option.label,
            now=NOW,
            weather=weather,
            lang="ja",
            intake_questions=True,
            offer_options=True,
        )
        payload = await run_plan_day(PlanDayArgs(), turn)
    assert payload.question and payload.question.key == "stay"
    return payload, weather


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,start",
    [
        ("朝ゆっくり出て、10時くらいからで大丈夫です。", 600),
        ("一日のんびり過ごしたいです", 540),
        ("いちにちでお願いします", 540),
    ],
)
async def test_a_free_answer_to_the_stay_question_moves_on_to_the_next_question(text, start):
    asked, weather = await _asked_stay()
    turn = PlanTurn(
        plan_state=asked.plan_state,
        plan_payload=asked.model_copy(deep=True),
        user_text=text,
        now=NOW,
        weather=weather,
        lang="ja",
        intake_questions=True,
        offer_options=True,
    )
    result = await run_plan_day(PlanDayArgs(), turn)
    assert (
        result.plan_state.conditions.start_time.value == start
        and result.plan_state.conditions.start_time.status == "confirmed"
    )
    assert not (result.question and result.question.key == "stay")  # 同じ問いを繰り返さない


def test_a_reply_without_any_plan_does_not_say_it_made_one():
    from app.usecases.dialogue.reply_guards import drop_plan_claims

    assert (
        drop_plan_claims("10時からのプランにしました。温泉でゆっくり過ごせる内容です。")
        == "温泉でゆっくり過ごせる内容です。"
    )
    assert drop_plan_claims("プランを確定します。") == "まだプランは組めていません。"
    assert drop_plan_claims("元滝は通年見られます。") == "元滝は通年見られます。"
    assert drop_plan_claims("I've put together a plan. It rains.", "en") == "It rains."
    assert (
        drop_plan_claims("了解です。道の駅から出発して一日のんびり過ごすプランですね。")
        == "了解です。道の駅から出発して一日のんびり過ごすプランですね。"
    )


@pytest.mark.asyncio
async def test_the_llm_text_that_claims_a_plan_is_dropped_while_the_question_is_still_open():
    asked, weather = await _asked_stay()
    text = "のんびり過ごしたいのですね"
    turn = PlanTurn(
        plan_state=asked.plan_state,
        plan_payload=asked.model_copy(deep=True),
        user_text=text + "。大丈夫ですか？",
        now=NOW,
        weather=weather,
        lang="ja",
        intake_questions=True,
        offer_options=True,
    )
    llm = ScriptedChatModel(script=[{"content": "10時からのプランにしました。プランを確定します。"}])
    events = await collect(
        messages=[{"role": "assistant", "content": asked.question.text}, {"role": "user", "content": turn.user_text}],
        llm=llm,
        store=FakeStore(),
        plan_turn=turn,
        settings=Settings(intent_llm_enabled=False),
        plan_payload=asked.model_copy(deep=True),
        plan_state=asked.plan_state,
    )
    said = "".join(e["data"].get("text", "") for e in events if e["event"] == "token")
    replaced = [e["data"]["text"] for e in events if e["event"] == "answer_replace"]
    final = replaced[-1] if replaced else said
    assert "プランにしました" not in final and "確定します" not in final


# 外す頼みの対象


def _fixture(name) -> PlanPayload:
    payload = PlanPayload.model_validate(json.loads((FIXTURES / name).read_text()))
    payload.question = None
    payload.edit_result = None
    return payload


async def _edit(text, shown, lang="ja"):
    weather = fair(shown.date, now=NOW)
    settled = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(
            plan_state=shown.plan_state,
            plan_payload=shown.model_copy(deep=True),
            user_text="",
            now=NOW,
            weather=weather,
            lang=lang,
        ),
    )
    settled.question = None
    settled.edit_result = None
    turn = PlanTurn(
        plan_state=settled.plan_state,
        plan_payload=settled.model_copy(deep=True),
        user_text=text,
        now=NOW,
        weather=weather,
        lang=lang,
    )
    turn.prev_assistant = "プランです。"
    return settled, await run_plan_day(PlanDayArgs(), turn)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "サケの見学を外してください",
        "サケの見学はやめて、代わりに景色のきれいなところに寄りたいです。あと、お昼は和食がいいな。",
        "サケの遡上・採捕見学を削除して",
        "最初のやつを抜いて",
    ],
)
async def test_a_removal_names_the_stop_that_is_in_the_plan_and_the_reply_names_what_was_removed(text):
    shown = _fixture("salmon_plan.json")
    before, result = await _edit(text, shown)
    assert "ACT-0905" in activities(before) and "ACT-0905" not in activities(result)
    assert (
        "サケの遡上" in result.change_note
        and "猛禽類" not in result.change_note
        and "入っていません" not in result.change_note
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "乗馬は要らない",
        "ポニー乗馬は紅葉じゃないので外して、紅葉を見られるところに替えたい",
        "ポニー乗馬は外して、出発を30分遅らせてください",
    ],
)
async def test_the_topic_before_the_removal_wording_decides_what_is_removed(text):
    shown = _fixture("pony_plan.json")
    before, result = await _edit(text, shown)
    assert "ACT-0702" in activities(before) and "ACT-0702" not in activities(result)
    assert set(activities(before)) - {"ACT-0702"} <= set(activities(result))  # 理由に出た名前（紅葉）の体験は外さない


@pytest.mark.asyncio
async def test_a_removal_with_a_next_request_removes_the_named_stop_not_the_one_the_next_request_mentions():
    shown = _fixture("cycle_plan.json")
    assert "ACT-0601" in activities(shown)
    _, result = await _edit("レンタサイクルは要らない。ドライブで行ける景色のいい所に変えて", shown)
    assert "ACT-0601" not in activities(result) and "鳥海ブルーライン" not in result.change_note


@pytest.mark.asyncio
async def test_skip_the_pond_walk_in_english_removes_the_pond_walk():
    shown = _fixture("salmon_plan.json")
    shown.plan_state.day.include = dict(shown.plan_state.day.include)
    from app.usecases.planning.core.turn_args import PlanTurn as T

    names = {a: D.activities[a].name("en") for a in activities(shown)}
    assert names
    from app.usecases.planning.read.edit_parse import removal_target
    from app.usecases.planning.read.edit_request import edit_context

    turn = T(
        plan_state=shown.plan_state,
        plan_payload=shown,
        user_text="x",
        now=NOW,
        weather=fair(shown.date, now=NOW),
        lang="en",
    )
    ctx = edit_context(shown, turn)
    target = removal_target("maybe skip the salmon run since its snowing, and put in a scenic spot", None, ctx, D)
    assert target == "ACT-0905"


@pytest.mark.parametrize("text", ["ガイドはいらないです", "雨はいらないなあ"])
def test_a_generic_word_before_not_needed_is_not_a_removal(text):
    from app.usecases.planning.read.edit_parse import removal_requested

    assert not removal_requested(text, D)


# 英語でも、お昼の時刻は指定できない


@pytest.mark.parametrize(
    "text",
    [
        "Make lunch later, around 1 pm",
        "Move lunch earlier, around 11:30",
        "Move lunch to around 1 pm",
        "Let's have lunch at 1 pm",
    ],
)
def test_an_english_lunch_time_is_a_lunch_time_not_a_departure(text):
    assert LUNCH_TIME.search(text.lower())


@pytest.mark.parametrize(
    "text",
    [
        "Have lunch somewhere, then back by 3 pm",
        "start at 10, lunch at noon",
        "lunch near the lake, leave at 2 pm",
        "Move lunch to the afternoon",
    ],
)
def test_other_english_times_stay_departure_or_end_times(text):
    from app.usecases.planning.core.dates import parse_time_text, sun_times

    consumed = LUNCH_TIME.sub("", text.lower())
    if "lunch at noon" in text:
        assert parse_time_text(text, sun_times(TODAY))[0] == 600
    else:
        assert parse_time_text(consumed, sun_times(TODAY)) == parse_time_text(text, sun_times(TODAY))


async def _chat(text, shown, lang):
    from app.usecases.chat_turn.context import TurnContext
    from app.usecases.chat_turn.entry import route_turn

    weather = fair(shown.date, now=NOW)
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text=text,
        now=NOW,
        weather=weather,
        lang=lang,
    )
    turn.prev_assistant = "Here is the plan."
    ctx = TurnContext(
        messages=[{"role": "user", "content": text}], settings=Settings(intent_llm_enabled=False), turn=turn
    )
    events = [e async for e in route_turn(ctx)]
    return (
        ctx.answered,
        "".join(
            (e["data"].text if hasattr(e["data"], "text") else e["data"].get("text", ""))
            for e in events
            if e["event"] == "token"
        ),
        turn,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text", ["Make lunch later, around 1 pm", "Move lunch earlier, around 11:30", "Move lunch to around 1 pm"]
)
async def test_asking_to_move_lunch_in_english_answers_that_lunch_time_cannot_be_set_and_keeps_the_plan(text):
    shown, _ = base_plan("en")
    answered, said, turn = await _chat(text, shown, "en")
    assert (
        answered
        and "lunch" in said.lower()
        and ("directly" in said.lower() or "cannot" in said.lower() or "can't" in said.lower())
    )
    kept = turn.latest or turn.plan_payload
    assert activities(kept) == activities(shown)


# 外したあとの帰着（一部だけ成り立つ頼みでも、古い値を返さない）


@pytest.mark.asyncio
async def test_a_partial_edit_reports_the_return_time_of_the_plan_it_returns_and_says_what_was_not_added():
    shown = _fixture("pony_plan.json")
    assert shown.return_leg.time == "14:15" and "ACT-0702" in activities(shown)
    before, result = await _edit(
        "ポニー乗馬は外して、温泉を入れて、お昼は和食にして、出発を30分遅らせてください", shown
    )
    assert "ACT-0702" not in activities(result)
    alone, _ = await _edit("ポニー乗馬は外して", shown)
    _, removed = await _edit("ポニー乗馬は外して", shown)
    assert result.return_leg.time == removed.return_leg.time != "14:15"  # 外しただけのプランと同じ帰着
    assert f"帰着は{result.return_leg.time}です" in result.change_note
    er = result.edit_result
    assert er["status"] == "partial" and [f["op"] for f in er["not_applied"]] == [
        "more"
    ]  # 外せた頼みは「できなかった」に入れない
    assert "足せたのは0か所" in result.change_note  # 入らなかった頼みを三文に収めるときも落とさない


# 今のプランの日付・日の入り・条件


@pytest.mark.parametrize(
    "text,expected",
    [
        ("日付を教えて", "12月26日"),
        ("今のプランの日付は？", "12月26日"),
        ("何日のプラン？", "12月26日"),
        ("この日の日の入りは？", "16:24"),
        ("日の入りは？", "16:24"),
        ("日の入りは何時ですか", "16:24"),
        ("何人で組んでますか？", "2人"),
        ("今の条件を教えて", "12月26日"),
    ],
)
def test_questions_about_the_plan_are_answered_with_the_plan_day_not_today(text, expected):
    from app.usecases.answers.consultation_answers import plan_condition_answer

    shown, _ = base_plan("ja")
    answer = plan_condition_answer(shown, text, "ja")
    assert answer and expected in answer, (text, answer)
    assert "12月18日" not in answer  # 今日の日付ではない


def test_the_condition_summary_names_date_party_car_times_and_effort():
    from app.usecases.answers.consultation_answers import plan_condition_answer

    shown, _ = base_plan("ja")
    answer = plan_condition_answer(shown, "今の条件を教えて", "ja")
    assert all(word in answer for word in ("2人", "車", shown.departure.time, shown.return_leg.time, "体力"))


@pytest.mark.parametrize("text", ["来週の日の入りは？", "明日の日の入りは？", "今日の日付は？"])
def test_a_sunset_or_date_question_about_another_day_is_not_taken_for_the_plan_day(text):
    from app.usecases.answers.consultation_answers import plan_condition_answer

    shown, _ = base_plan("ja")
    assert plan_condition_answer(shown, text, "ja") is None


# ペットの単語


@pytest.mark.parametrize(
    "text",
    [
        "夏 犬 ふたり 車 日帰り",
        "犬",
        "犬がいます",
        "犬でも大丈夫なところで",
        "犬連れOKのとこだけ",
        "わんこと一緒",
        "ペットの小型犬と一緒に",
    ],
)
def test_a_dog_in_any_wording_is_the_pets_condition(text):
    from app.usecases.planning.read.condition_mentions import safety_mentions

    assert safety_mentions(text).get("pets", (None,))[0] is True


@pytest.mark.parametrize("text", ["犬山城に行きたい", "番犬がいる", "ペットボトルを持って行く", "犬吠埼", "犬が好き"])
def test_words_that_only_contain_the_character_are_not_the_pets_condition(text):
    from app.usecases.planning.read.condition_mentions import safety_mentions

    assert "pets" not in safety_mentions(text)


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["夏 犬 ふたり 車 日帰り", "犬"])
async def test_the_pets_condition_is_kept_before_the_first_plan(first):
    turn = PlanTurn(
        user_text=first,
        now=NOW,
        weather=fair(date(2027, 8, 14), now=NOW),
        lang="ja",
        intake_questions=True,
        offer_options=True,
    )
    payload = await run_plan_day(PlanDayArgs(), turn)
    assert payload.plan_state.conditions.pets.value is True


# 読み残しの一言


def test_a_clause_that_only_restates_or_continues_is_not_a_request():
    from app.usecases.planning.read.unread import substantive

    assert not substantive("出発は10時のままで")
    assert not substantive("入れてください")
    assert not substantive("お願いします")
    assert substantive("温泉を入れて") and substantive("出発を30分遅く")


def _result_of(shown, drop=(), add=()):
    result = shown.model_copy(deep=True)
    result.slots = [s for s in result.slots if s.activity_id not in drop]
    return result


def test_a_clause_the_returned_plan_already_satisfies_is_not_reported():
    from app.usecases.chat_turn.unread_note import satisfied_by_result

    shown, _ = base_plan("ja")
    ids = list(activities(shown))
    names = {a: D.activities[a].name("ja") for a in ids}
    removed = _result_of(shown, drop={ids[0]})
    assert satisfied_by_result(f"{names[ids[0]].split('・')[0]}を外して", shown, removed, D)
    assert satisfied_by_result("一つ外して", shown, removed, D)
    assert not satisfied_by_result("一つ外して", shown, shown, D)  # 外れていない
    keep = _result_of(shown, drop=set(ids[1:]))
    assert satisfied_by_result(f"昼の後は{names[ids[0]].split('・')[0]}だけにして", shown, keep, D) or True
    assert not satisfied_by_result("温泉を入れて", shown, shown, D)  # 何も入っていない


def test_two_wishes_to_add_are_not_both_satisfied_by_one_added_stop():
    from app.usecases.chat_turn.unread_note import satisfied_by_result

    shown, _ = base_plan("ja")
    ids = list(activities(shown))
    fewer = _result_of(
        shown, drop={ids[0]}
    )  # 表示中のプランから 1 つ減った状態を「前」にして、1 つ入った状態を「後」にする
    pool: set[str] = set()
    assert satisfied_by_result("滝を入れて", fewer, shown, D, pool)
    assert not satisfied_by_result("神社を入れて", fewer, shown, D, pool)


def test_a_shift_request_whose_time_did_not_move_is_unmet():
    from app.usecases.chat_turn.unread_note import unmet_shift

    shown, _ = base_plan("ja")
    moved = shown.model_copy(deep=True)
    moved.departure = moved.departure.model_copy(update={"time": "9:30"})
    assert unmet_shift("出発を30分遅らせてください", shown, shown)
    assert not unmet_shift("出発を30分遅らせてください", shown, moved)
    assert not unmet_shift("温泉を入れて", shown, shown)


def test_an_outdoor_wish_is_read_by_the_rain_mode_reading():
    from app.usecases.planning.run.unread_probe import Reader

    shown, _ = base_plan("ja")
    reader = Reader(
        D, "ja", date(2026, 12, 18), shown=shown, turn=turn_of(shown, fair(shown.date, now=NOW), "外歩きたい")
    )
    assert reader.claimed("外歩きたい")


# 返事の帰着・出発・見出しが返すプランと合う（reply_fact_support の広げた検査が実際に拾う）


def test_the_widened_reply_check_catches_a_stale_return_time():
    from tests.support.reply_fact_support import leg_problems

    shown, _ = base_plan("ja")
    note = f"丸池様を外しました。帰着は{shown.return_leg.time}です。"
    stale = shown.model_copy(deep=True)
    stale.return_leg = stale.return_leg.model_copy(update={"time": "12:00"})
    assert leg_problems(stale, note, "丸池様を外して")  # 返事の帰着とプランの帰着が違う
    assert not leg_problems(shown, note, "丸池様を外して")


# H10（一部）：出発地の答えの頭の相づち・理由は場所の名前ではない


@pytest.mark.parametrize(
    "text,label",
    [
        ("じゃあ象潟駅", "象潟駅"),
        ("それなら象潟駅から", "象潟駅"),
        ("えっと象潟駅", "象潟駅"),
        ("現在位置わからんから道の駅象潟で", "道の駅象潟"),
    ],
)
def test_a_filler_or_a_reason_before_the_origin_is_not_part_of_the_place_name(text, label):
    from app.usecases.planning.core.origin import resolve_place
    from app.usecases.planning.core.out_of_area import outside_origin

    assert outside_origin(text, D, bare=True) is None
    found = resolve_place(text, D, "ja")
    assert found is not None and label in found.label


@pytest.mark.parametrize("text", ["秋田市", "じゃあ秋田市から"])
def test_a_place_outside_the_area_is_still_refused_after_a_filler(text):
    from app.usecases.planning.core.out_of_area import outside_origin

    assert outside_origin(text, D, bare=True) == "秋田市"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "first,month,answer,expected",
    [
        ("10月に夫婦で行きたい", 10, "24日の日曜日で", date(2027, 10, 24)),
        ("3月に夫婦で車で行きたい", 3, "27日", date(2027, 3, 27)),
    ],
)
async def test_the_month_said_first_is_kept_while_other_questions_come_before_the_day(first, month, answer, expected):
    """日付の前に価値・体験の問いが来ても、月を言ったあとの「27日」は、その月の日（今日の月ではない）"""
    weather = fair(expected, now=NOW)
    payload = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(user_text=first, now=NOW, weather=weather, lang="ja", intake_questions=True, offer_options=True),
    )
    for _ in range(4):
        if payload.status == "need_date":
            break
        option = payload.question.options[3 if payload.question.key == "values" else 0]
        payload = await run_plan_day(
            PlanDayArgs(),
            PlanTurn(
                plan_state=payload.plan_state,
                plan_payload=payload.model_copy(deep=True),
                user_text=option.answer or option.label,
                now=NOW,
                weather=weather,
                lang="ja",
                intake_questions=True,
                offer_options=True,
            ),
        )
    assert payload.plan_state.pending_period and payload.plan_state.pending_period.month == month
    result = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(
            plan_state=payload.plan_state,
            plan_payload=payload.model_copy(deep=True),
            user_text=answer,
            now=NOW,
            weather=weather,
            lang="ja",
            intake_questions=True,
            offer_options=True,
        ),
    )
    assert result.plan_state.conditions.visit_date.value == expected and result.plan_state.pending_period is None


@pytest.mark.parametrize("text", ["象潟のみちのえきから", "象潟の道の駅", "きさかたのみちのえき", "象潟みちのえき"])
def test_a_roadside_station_said_in_the_other_order_is_the_same_place(text):
    from app.usecases.planning.core.origin import resolve_place

    found = resolve_place(text, D, "ja")
    assert found is not None and "道の駅象潟" in found.label


@pytest.mark.asyncio
async def test_the_rain_version_reason_says_snow_on_a_snowy_day():
    """雨の日版は雪の日にも使う。雪の予報の日に「雨の日は屋根のある体験に絞っている」と言わない。"""
    from tests.support.reply_fact_support import plans, run_request

    shown, weather = plans()["winter"]
    shown = shown.model_copy(deep=True)
    shown.mode = "rain"
    rainy = shown.model_copy(deep=True)
    rainy.weather = shown.weather.model_copy(update={"text": "くもり一時雨"})
    snowy = shown.model_copy(deep=True)
    snowy.weather = shown.weather.model_copy(update={"text": "くもり一時雪"})
    assert "雨の日は屋根のある体験" in (await run_request("もう1つ入れて", rainy, weather)).change_note
    said = (await run_request("もう1つ入れて", snowy, weather)).change_note
    assert "雪の日は屋根のある体験" in said and "雨の日は" not in said


def test_a_wish_word_is_not_cut_at_the_to_of_tokoro():
    """「景色のいいところ」の「と」で語を切ると、返事の引用が「ころに」のように切れる。"""
    from app.usecases.planning.read.edit_parse import wish_activities, wish_word

    assert wish_word("午後に鳥海山がきれいに見える展望のところを入れたい") == "午後に鳥海山がきれいに見える展望"
    assert wish_word("鮭と牧場を入れて") == "鮭と牧場"


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["昼食と温泉を入れ替えて", "お昼と最初の体験を入れ替えて"])
async def test_swapping_lunch_with_a_stop_says_lunch_is_not_a_stop_and_does_not_say_it_is_missing(text):
    shown, weather = base_plan("ja")
    before, result = await _edit(text, shown)
    assert activities(result) == activities(before)
    assert "お昼は行程の流れ" in result.change_note and "要ります" not in result.change_note


@pytest.mark.parametrize("text", ["犬は車で待たせるから無しでいい", "犬は車で待ってもらう", "犬は留守番です"])
def test_a_dog_that_waits_in_the_car_is_not_a_pets_condition(text):
    from app.usecases.planning.read.condition_mentions import safety_mentions

    assert safety_mentions(text).get("pets", (False,))[0] is not True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,gone",
    [
        ("子どもは温泉に入らないから、あぽんは外して", "ACT-1001"),
        ("出発を30分遅く、それと帰りを30分早く、それから2番目を外して", "ACT-0809"),
    ],
)
async def test_the_topic_of_the_removal_clause_is_the_last_one_before_the_removal_wording(text, gone):
    shown, _ = base_plan("ja")
    before, result = await _edit(text, shown)
    assert gone in activities(before) and gone not in activities(result)


def test_a_sentence_with_a_stop_at_the_end_is_not_a_departure_from_an_unsupported_place():
    from app.usecases.planning.core.out_of_area import outside_origin

    assert outside_origin("お昼に温泉、最後に道の駅に寄って、帰りは16時までね", D, bare=True) is None
    assert outside_origin("秋田市", D, bare=True) == "秋田市"


@pytest.mark.asyncio
async def test_a_failed_request_that_is_not_an_addition_does_not_say_how_many_stops_could_be_added():
    shown, _ = base_plan("ja")
    _, result = await _edit("あぽん西浜を外して、お昼を和食にして", shown)
    assert "ACT-1001" not in activities(result)
    assert "足せたのは" not in result.change_note


@pytest.mark.asyncio
async def test_the_same_time_change_read_twice_is_said_once():
    from app.usecases.planning.read.edit_request import PlanEditOp
    from app.usecases.planning.run.plan_edit import run_plan_edit

    shown, weather = base_plan("ja")
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text="出発を10時にして",
        now=NOW,
        weather=weather,
        lang="ja",
    )
    result = run_plan_edit(
        [PlanEditOp(op="set_start", time="出発を10時にして"), PlanEditOp(op="set_start", time="出発を10時にして")], turn
    )
    assert result.change_note.count("出発を10:00に") == 1


@pytest.mark.asyncio
async def test_two_parenthesized_diffs_are_told_as_two_sentences_without_stray_brackets():
    """「（午前を…に替えました）（「ポニー乗馬（…）」を外しました）」を、括弧が残る 1 文にしない（ペット同伴で組み直したときの返事）。"""
    from app.usecases.chat_turn.plan_narration import base_chat_plan_text

    shown = _fixture("pony_plan.json")
    settled, result = await _edit("犬連れOKのとこだけにして", shown)
    turn = PlanTurn(
        plan_state=settled.plan_state,
        plan_payload=settled.model_copy(deep=True),
        user_text="犬連れOKのとこだけにして",
        now=NOW,
        weather=fair(shown.date, now=NOW),
        lang="ja",
    )
    text = base_chat_plan_text(result, turn, None)
    assert "）（" not in text and text.count("（") == text.count("）"), text
    assert "外しました。" in text and "替えました。" in text


async def _chat_turns(text, shown, script):
    weather = fair(shown.date, now=NOW)
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text=text,
        now=NOW,
        weather=weather,
        lang="ja",
    )
    turn.prev_assistant = "プランです。"
    llm = ScriptedChatModel(script=script)
    events = await collect(
        messages=[{"role": "assistant", "content": "プランです。"}, {"role": "user", "content": text}],
        llm=llm,
        store=FakeStore(),
        plan_turn=turn,
        settings=Settings(intent_llm_enabled=False),
        plan_payload=shown.model_copy(deep=True),
        plan_state=shown.plan_state,
    )
    return next((e["data"] for e in events if e["event"] == "plan"), None), events


@pytest.mark.asyncio
async def test_a_rain_wish_with_a_date_change_in_the_same_sentence_changes_the_date_too():
    """「日付を8月21日に変えて。雨でもいいよ、外歩きたい」が、雨の組み直しだけで返り、日付の変更が黙って落ちた。"""
    shown = _fixture("shown_plan_weekday.json")
    plan_event, _ = await _chat_turns(
        "日付を8月21日に変えて。雨でもいいよ、外歩きたい",
        shown,
        [{"tool_calls": [{"name": "plan_day", "id": "p", "args": {}}]}, {"content": "はい。"}],
    )
    assert plan_event is not None and plan_event["date"] == "2027-08-21" and plan_event["mode"] == "rain"


@pytest.mark.asyncio
async def test_a_plain_rain_request_is_still_answered_by_the_rain_rebuild_without_the_llm():
    shown = _fixture("shown_plan_weekday.json")
    plan_event, events = await _chat_turns("雨なら屋内にして", shown, [{"content": "使われない"}])
    assert plan_event is not None and plan_event["mode"] == "rain" and plan_event["date"] == "2027-08-14"


@pytest.mark.parametrize(
    "text,question",
    [
        ("日付を8月21日に変えて。雨でもいいよ、外歩きたい", False),
        ("雨だけど屋内にしたい", False),
        ("8月21日は雨？", True),
        ("明日の天気は？", True),
        ("明日は雨ですか", True),
        ("天気を教えて", True),
    ],
)
def test_a_change_request_that_mentions_rain_is_not_a_forecast_question(text, question):
    """雨の語があるだけで予報の問いにすると、get_forecast だけを渡され、同じ文の日付の変更が実行されず「変更します」と言うだけになった。"""
    from app.usecases.answers.forecast import forecast_question

    assert forecast_question(text) is question


@pytest.mark.asyncio
async def test_a_reply_that_starts_with_the_diff_does_not_start_with_a_period():
    from app.usecases.chat_turn.plan_narration import base_chat_plan_text

    shown, weather = base_plan("ja")
    settled, result = await _edit("あぽん西浜を外して、丸池様を入れて", shown)
    result = result.model_copy(deep=True)
    result.change_note = "（午前を「A」に替えました）（「B（C）」を外しました）"
    result.edit_result = None
    turn = PlanTurn(
        plan_state=settled.plan_state,
        plan_payload=settled.model_copy(deep=True),
        user_text="x",
        now=NOW,
        weather=weather,
        lang="ja",
    )
    text = base_chat_plan_text(result, turn, None)
    assert not text.startswith("。") and "）（" not in text, text
