"""操作・返事の修正：入れ替え、確認の問いへの返事・理由の文、プランを保つ、今の条件への答え、シートの値、返事がプランの事実と合う検査（操作の種類 × 冬・夏・地域またぎのプラン）。LLM はフェイク（読み取りと返事の組み立てはコード）"""

import pytest

from app.core.settings import Settings
from app.schemas.knowledge import SearchResult
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanTurn
from tests.planning.reply_fact_checks import plans, reply_problems, requests, run_request
from tests.support.chat_fakes import ScriptedChatModel, collect
from tests.support.planning_fakes import D
from tests.support.search_store_fakes import FakeStore, hit
from tests.support.shown_plan_scenes import NOW, base_plan

WINTER = base_plan("ja")  # 12/26：丸池様 9:05・旧青山本邸 10:10・お昼 遊楽里・あぽん西浜 12:50


def _periods(payload):
    return {
        s.activity_id: ("morning" if int(s.start.split(":")[0]) < 12 else "afternoon")
        for s in payload.slots
        if s.activity_id
    }


# 入れ替えは順番（時間帯）の入れ替え。別の体験への置き換えにしない


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text", ["あぽん西浜と丸池様を入れ替えて", "丸池様とあぽん西浜の順番を入れ替えて", "丸池様をあぽん西浜と入れ替えて"]
)
async def test_swap_of_two_stops_in_different_periods_trades_their_periods(text):
    shown, weather = WINTER
    before = _periods(shown)
    assert before["ACT-0214"] == "morning" and before["ACT-1001"] == "afternoon"
    result = await run_request(text, shown, weather)
    after = _periods(result)
    assert after["ACT-1001"] == "morning" and after["ACT-0214"] == "afternoon"  # 入れ替わった
    assert {"ACT-0214", "ACT-1001"} <= set(activities(result))  # 別の体験への置換ではない
    assert reply_problems(shown, result, text) == []


@pytest.mark.asyncio
async def test_swap_with_full_card_titles_that_contain_punctuation_and_to():
    shown, weather = WINTER
    titles = {s.activity_id: s.title for s in shown.slots if s.activity_id}
    text = f"{titles['ACT-0214']}と{titles['ACT-1001']}を入れ替えて"  # 「丸池様・牛渡川 周辺散策と…」：名前の中の「・」や「と」で分けない
    result = await run_request(text, shown, weather)
    after = _periods(result)
    assert after["ACT-1001"] == "morning" and after["ACT-0214"] == "afternoon"


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["旧青山本邸と丸池様を入れ替えて", "1番目と2番目を入れ替えて"])
async def test_swap_inside_one_period_is_refused_with_the_reason_and_the_plan_stays(text):
    shown, weather = WINTER
    result = await run_request(text, shown, weather)
    assert [(s.activity_id, s.start) for s in result.slots] == [(s.activity_id, s.start) for s in shown.slots]
    assert "入れ替えられません" in result.change_note and "午前" in result.change_note
    assert "替えました" not in result.change_note


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["元滝と温泉を入れ替えて", "温泉と滝を入れ替えて"])
async def test_swap_with_a_stop_that_is_not_in_the_plan_says_so_instead_of_replacing(text):
    shown, weather = WINTER
    result = await run_request(text, shown, weather)
    assert activities(result) == activities(shown)
    assert "2つともプランに入っている" in result.change_note and "替えました" not in result.change_note


@pytest.mark.asyncio
async def test_a_replace_request_is_still_a_replace():
    shown, weather = WINTER
    result = await run_request("丸池様を旧青山本邸に替えて", shown, weather)
    assert "ACT-0809" in activities(result)


@pytest.mark.asyncio
async def test_swap_in_english_trades_periods_or_says_why():
    shown, weather = WINTER
    result = await run_request("Swap the first and second stops", shown, weather, "en")
    assert reply_problems(shown, result, "") == []
    shown2 = shown
    result = await run_request("Swap Maruike-sama and Apon", shown2, weather, "en")
    assert activities(result) == activities(shown2) or reply_problems(shown2, result, "") == []


# 理由の文は事実に合う（屋内の体験を「雨の日は屋根のある体験に絞っているので入りません」と言わない）


@pytest.mark.asyncio
async def test_an_indoor_experience_that_does_not_fit_is_not_blamed_on_the_rain():
    from datetime import date

    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import rain, state

    day = date(2026, 12, 19)
    st = state(day, start_time=660, end_time=840, party_size=2)
    st.day.include = {"ACT-0809": "morning"}
    weather = rain(day, now=NOW)
    shown = plan(st, NOW, weather, lang="ja")
    assert shown.mode == "rain"
    result = await run_request("あぽん西浜を入れてほしい", shown, weather)
    assert "雨の日は屋根のある体験に絞っている" not in result.change_note
    assert "今の時間" in result.change_note and "あぽん西浜" in result.change_note
    assert activities(result) == activities(shown)


# 出した確認の問いへの返事は、その操作を実行する


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["はい", "はい、入れてください", "延ばしてください", "お願いします", "いいよ"])
async def test_an_answer_to_the_offered_extension_executes_that_offer(answer):
    from datetime import date

    from app.usecases.planning.core.origin import resolve_place
    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import rain, state

    day = date(2026, 12, 19)
    st = state(day, start_time=660, end_time=840, party_size=2)
    st.day.include = {"ACT-1002": "morning"}
    st.origin = resolve_place("ORG-0001", D, "ja")
    weather = rain(day, now=NOW)
    shown = plan(st, NOW, weather, lang="ja")
    asked = await run_request("あぽん西浜を入れてほしいです", shown, weather)
    assert asked.question and any(o.label == "延ばす" for o in asked.question.options)
    assert "ACT-1001" not in activities(asked)
    result = await run_request(answer, asked, weather)
    assert "ACT-1001" in activities(result)  # 「はい」で、出した操作が実行された
    assert reply_problems(asked, result, answer) == []
    assert "21:30" not in result.change_note  # 帰りの上限を動かすだけで終わらない


@pytest.mark.asyncio
async def test_an_answer_that_adds_another_request_is_not_taken_as_the_offer():
    from datetime import date

    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import rain, state

    day = date(2026, 12, 19)
    st = state(day, start_time=660, end_time=840, party_size=2)
    st.day.include = {"ACT-1002": "morning"}
    weather = rain(day, now=NOW)
    shown = plan(st, NOW, weather, lang="ja")
    asked = await run_request("あぽん西浜を入れてほしいです", shown, weather)
    result = await run_request("はい、眺海の湯を外して", asked, weather)
    assert "ACT-1001" not in activities(result)


@pytest.mark.asyncio
async def test_an_offered_request_is_not_reported_as_unreflected_and_the_note_has_no_broken_punctuation():
    from datetime import date

    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import rain, state

    day = date(2026, 12, 19)
    st = state(day, start_time=660, end_time=840, party_size=2)
    st.day.include = {"ACT-1002": "morning"}
    weather = rain(day, now=NOW)
    shown = plan(st, NOW, weather, lang="ja")
    result = await run_request("眺海の湯はいいです。あぽん西浜の温泉を入れてほしいです", shown, weather)
    assert "反映していません" not in result.change_note and "？。" not in result.change_note


# 今の条件への質問は、プランの値で決まった文で答える


def _answer_case(shown, text, lang="ja"):
    from app.usecases.answers.consultation_answers import plan_time_answer

    return plan_time_answer(shown, text, lang)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("今の人数は？", "今のプランは2人です。"),
        ("今の人数を教えて", "今のプランは2人です。"),
        ("現在の人数は？", "今のプランは2人です。"),
        ("今の日付は？", "12月26日"),
        ("今の出発地は？", "道の駅鳥海"),
        ("今の同行者は？", "大人の方だけです"),
        ("車は使いますか？", "車"),
        ("今の出発時刻は？", "出発は9:00"),
        ("今の終了時刻は？", "帰着は"),
    ],
)
def test_questions_about_the_current_conditions_are_answered_from_the_plan(text, expected):
    shown, _ = WINTER
    shown = shown.model_copy(deep=True)
    answer = _answer_case(shown, text)
    assert answer and expected in answer, (text, answer)


@pytest.mark.parametrize(
    "text", ["人数を3人にして", "今の人数を4人にしたい", "定員は何人ですか", "出発地を遊佐駅にして", "今日の天気は？"]
)
def test_changes_and_other_questions_are_not_taken_as_a_question_about_the_conditions(text):
    shown, _ = WINTER
    assert _answer_case(shown, text) is None


def test_the_answer_uses_the_plan_value_not_the_default():
    shown, _ = WINTER
    shown = shown.model_copy(deep=True)
    shown.plan_state.conditions.party_size.value = 4
    shown.plan_state.conditions.youngest.value = "preschool"
    assert _answer_case(shown, "今の人数は？") == "今のプランは4人です。"
    assert "未就学" in _answer_case(shown, "今の同行者は？")
    assert _answer_case(shown, "What is the party size?", "en") == "Your plan is for 4 people."


@pytest.mark.asyncio
async def test_the_current_party_size_question_does_not_reach_the_llm_or_the_answer_filter():
    shown, weather = WINTER
    shown = shown.model_copy(deep=True)
    shown.plan_state.conditions.party_size.value = 4
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text="今の人数は？",
        now=NOW,
        weather=weather,
        lang="ja",
    )
    llm = ScriptedChatModel(
        script=[{"content": "今のプランは**4人**です。\n\n※定員は年度により変わるため、最新情報をご確認ください。"}]
    )
    events = await collect(
        messages=[{"role": "user", "content": "今の人数は？"}],
        llm=llm,
        store=FakeStore(SearchResult(hits=[hit()])),
        plan_turn=turn,
        settings=Settings(intent_llm_enabled=False),
        plan_payload=shown.model_copy(deep=True),
        plan_state=shown.plan_state,
    )
    assert not [e for e in events if e["event"] == "answer_replace"]
    assert "".join(e["data"].get("text", "") for e in events if e["event"] == "token") == "今のプランは4人です。"


@pytest.mark.asyncio
async def test_a_checked_answer_that_loses_its_first_sentence_is_not_left_as_a_fragment():
    """答えの文が根拠の無い数字で落ちて、「※…」「なお、…」の添え書きだけが残る断片は、答えとして出さない。"""
    shown, weather = WINTER
    text = "人数の目安を教えて"
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text=text,
        now=NOW,
        weather=weather,
        lang="ja",
    )
    answer = "目安は**4人**です。\n\n※定員は年度により変わるため、最新情報をご確認ください。\n\nなお、経産牛畜産プログラムは1回6名までと記載されています。"
    llm = ScriptedChatModel(script=[{"content": answer}])
    events = await collect(
        messages=[{"role": "user", "content": text}],
        llm=llm,
        store=FakeStore(SearchResult(hits=[hit()])),
        plan_turn=turn,
        settings=Settings(intent_llm_enabled=False),
        plan_payload=shown.model_copy(deep=True),
        plan_state=shown.plan_state,
    )
    replaced = [e["data"]["text"] for e in events if e["event"] == "answer_replace"]
    assert replaced and not replaced[-1].startswith(("※", "なお"))


# シートで変えた値と、チャットの答えが食い違わない


@pytest.mark.asyncio
async def test_the_car_question_is_answered_from_the_current_conditions():
    shown, weather = WINTER
    shown = shown.model_copy(deep=True)
    shown.plan_state.conditions.has_car.value = False
    shown.plan_state.conditions.has_car.status = "confirmed"
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text="車は使いますか？",
        now=NOW,
        weather=weather,
        lang="ja",
    )
    llm = ScriptedChatModel(script=[{"content": "はい、車を使います。"}])
    events = await collect(
        messages=[{"role": "user", "content": "車は使いますか？"}],
        llm=llm,
        store=FakeStore(),
        plan_turn=turn,
        settings=Settings(intent_llm_enabled=False),
        plan_payload=shown.model_copy(deep=True),
        plan_state=shown.plan_state,
    )
    text = "".join(e["data"].get("text", "") for e in events if e["event"] == "token")
    assert "車を使わない" in text and "はい、車を使います" not in text


# 返事がプランの事実と合う検査：操作の種類 × 代表のプラン


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("name", ["winter", "summer", "cross"])
async def test_every_edit_reply_matches_the_plan_it_returns(name, lang):
    shown, weather = plans()[name]
    checked = 0
    for kind, texts in requests(shown, lang).items():
        for text in texts:
            result = await run_request(text, shown, weather, lang)
            assert reply_problems(shown, result, text) == [], (name, kind, text, result.change_note)
            checked += 1
    assert checked >= 20


# H3/H4（会話の入口）：出した案への「延ばしてください」「はい、入れてください」は、LLM を通さず案を実行する


async def _chat_after_offer(answer):
    from datetime import date

    from app.usecases.planning.core.origin import resolve_place
    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import rain, state

    day = date(2026, 12, 19)
    st = state(day, start_time=660, end_time=840, party_size=2)
    st.day.include = {"ACT-1002": "morning"}
    st.origin = resolve_place("ORG-0001", D, "ja")
    weather = rain(day, now=NOW)
    shown = plan(st, NOW, weather, lang="ja")
    asked = await run_request("あぽん西浜を入れてほしいです", shown, weather)
    assert asked.question and any(o.label == "延ばす" for o in asked.question.options)
    turn = PlanTurn(
        plan_state=asked.plan_state,
        plan_payload=asked.model_copy(deep=True),
        user_text=answer,
        now=NOW,
        weather=weather,
        lang="ja",
    )
    turn.prev_assistant = asked.change_note
    llm = ScriptedChatModel(
        script=[{"tool_calls": [{"name": "plan_day", "id": "p", "args": {"end_text": "遅く"}}]}, {"content": "はい。"}]
    )
    events = await collect(
        messages=[{"role": "assistant", "content": asked.change_note}, {"role": "user", "content": answer}],
        llm=llm,
        store=FakeStore(),
        plan_turn=turn,
        settings=Settings(intent_llm_enabled=False),
        plan_payload=asked.model_copy(deep=True),
        plan_state=asked.plan_state,
    )
    plan_event = next((e["data"] for e in events if e["event"] == "plan"), None)
    return plan_event, "".join(e["data"].get("text", "") for e in events if e["event"] == "token")


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["延ばしてください", "はい、入れてください", "はい", "お願いします"])
async def test_chat_answer_to_the_offer_runs_the_offered_edit(answer):
    plan_event, text = await _chat_after_offer(answer)
    assert plan_event is not None
    assert "ACT-1001" in [s["activity_id"] for s in plan_event["slots"]], (answer, text)
    assert "21:30" not in text


# 表示中のプランは、どの経路で結果が空になっても消さない


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status", ["no_plan", "need_question", "need_date", "day_over", "need_time", "need_experience"]
)
async def test_an_emptied_result_never_replaces_the_shown_plan(monkeypatch, status):
    """どの段が空の結果（組めない・最初の聞き取りに戻る）を返しても、条件を変えていなければ、プランを残して理由と問いを返す。"""
    from app.schemas.plan import PlanPayload
    from app.usecases.planning.run import run_plan_day as module

    shown, weather = WINTER

    async def emptied(args, turn, settings=None):
        payload = PlanPayload(status=status, plan_state=shown.plan_state.model_copy(deep=True))
        turn.payloads.append(payload)
        return payload

    monkeypatch.setattr(module, "_run_plan_day", emptied)
    result = await run_request("眺海の湯を午後に移して", shown, weather)
    assert result.status == "ok" and activities(result) == activities(shown)
    assert result.change_note or result.question


@pytest.mark.asyncio
async def test_a_changed_condition_that_cannot_be_planned_still_replaces_the_plan_by_design(monkeypatch):
    from app.schemas.plan import PlanPayload
    from app.usecases.planning.run import run_plan_day as module

    shown, weather = WINTER

    async def emptied(args, turn, settings=None):
        state = shown.plan_state.model_copy(deep=True)
        state.conditions.pets.value = True
        payload = PlanPayload(status="no_plan", plan_state=state)
        turn.payloads.append(payload)
        return payload

    monkeypatch.setattr(module, "_run_plan_day", emptied)
    result = await run_request("犬を連れて行きます", shown, weather)
    assert result.status == "no_plan"


@pytest.mark.asyncio
async def test_moving_a_stop_that_is_not_in_the_plan_says_so():
    shown, weather = WINTER
    result = await run_request("眺海の湯を午後に移して", shown, weather)
    assert set(activities(result)) == set(activities(shown))
    assert "今のプランに入っていない" in result.change_note and "読み取れない" not in result.change_note


# 小さな直し


def test_a_place_name_used_as_the_origin_is_not_an_experience_mention():
    from app.usecases.planning.read.edit_parse import mentions

    assert mentions("2027年9月18日、大人2人、車、道の駅象潟から行きたい", D) == []
    assert "ACT-1002" in mentions("眺海の湯を午後に移して", D)
    assert "ACT-1002" in mentions("道の駅象潟のねむの丘の温泉を入れて", D)


def test_a_wrong_iso_weekday_is_corrected():
    from app.usecases.answers.answer_display import fix_iso_weekdays

    assert fix_iso_weekdays("2027-09-18（金）の予報") == "2027-09-18（土）の予報"
    assert fix_iso_weekdays("2027-09-18（土）") == "2027-09-18（土）"
    assert fix_iso_weekdays("2027-02-31（金）") == "2027-02-31（金）"


@pytest.mark.asyncio
async def test_a_named_beach_request_is_not_answered_with_an_unrelated_proposal():
    """「海水浴場を入れて」に、水のタグだけで選んだ別の体験（元滝伏流水）を足せると言わない。入れられない理由を言う"""
    shown, weather = WINTER
    result = await run_request("海水浴場を入れて", shown, weather)
    assert activities(result) == activities(shown)
    assert (
        "足せます" not in result.change_note
        and "海水浴場" in result.change_note
        and "入れられません" in result.change_note
    )


@pytest.mark.asyncio
async def test_an_area_change_that_cannot_be_planned_keeps_the_shown_plan_and_the_area():
    shown, weather = WINTER
    result = await run_request("飛島エリアだけにして", shown, weather)
    assert result.status == "ok" and set(activities(result)) == set(activities(shown))
    assert (
        "表示中のプランのまま" in result.change_note
        and result.plan_state.conditions.areas.value == shown.plan_state.conditions.areas.value
    )
