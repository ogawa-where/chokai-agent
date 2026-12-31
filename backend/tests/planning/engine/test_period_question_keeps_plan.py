"""通し確認のあとの粗の回帰：表示中のプランがあるあいだ、聞き返しでプランを消さない"""

from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Dismissed, PlanAction, PlanPayload
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.edit_undo import undo_request
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.planning.edit.test_plan_edit_misreads_and_lunch_place import plan_of, reply_of
from tests.support.planning_fakes import fair
from tests.support.shown_plan_support import JST, NOW, base_plan, chat_plan, turn_of


def acts_of(p):
    return [(s.activity_id, s.start) for s in p.slots]


def assert_kept(asked, shown):
    assert asked.status == "ok" and asked.date == shown.date and acts_of(asked) == acts_of(shown)
    assert asked.plan_state.conditions.visit_date.value == shown.plan_state.conditions.visit_date.value


# 幅のある期間・出発時刻・今日の時間切れ・閉じた出発地の聞き返し


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("1月中旬にしたい", "ja"),
        ("来月にして", "ja"),
        ("再来月にして", "ja"),
        ("Make it mid January", "en"),
        ("Next month please", "en"),
    ],
)
async def test_a_period_for_the_date_asks_which_day_and_keeps_the_shown_plan(text, lang):
    shown, weather = base_plan()
    asked = await chat_plan(text, shown, weather, lang)
    assert_kept(asked, shown)
    q = asked.question
    assert q is not None and q.key == "visit_date" and q.kind == "edit"
    dated = [o for o in q.options if o.action.kind == "set_condition"]
    assert 1 <= len(dated) <= 4 and all(o.action.key == "visit_date" for o in dated)
    assert any(o.action.kind == "skip_question" for o in q.options)
    assert asked.change_note and ("Which day" in asked.change_note if lang == "en" else "どの日" in asked.change_note)


@pytest.mark.asyncio
async def test_choosing_a_day_of_the_period_rebuilds_for_that_day():
    shown, weather = base_plan()
    asked = await chat_plan("1月中旬にしたい", shown, weather)
    pick = next(o for o in asked.question.options if o.action.kind == "set_condition")
    out = plan(asked.plan_state.model_copy(deep=True), NOW, weather, pick.action, data=get_planning_data(), lang="ja")
    assert out.status == "ok" and out.date.isoformat() == pick.action.value


@pytest.mark.asyncio
async def test_a_day_typed_after_the_period_question_rebuilds_for_that_day():
    shown, weather = base_plan()
    asked = await chat_plan("1月中旬にしたい", shown, weather)
    out = await run_plan_day(PlanDayArgs(date_text="1月16日"), turn_of(asked, weather, "1月16日で"))
    assert out.status == "ok" and out.date.isoformat() == "2027-01-16"


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["いいえ", "このままで"])
async def test_declining_the_period_question_keeps_the_plan(text):
    from tests.chat.test_date_question_and_buttons import route_after

    shown, weather = base_plan()
    asked = await chat_plan("1月中旬にしたい", shown, weather)
    events, _ = await route_after(asked, weather, text, asked.change_note)
    assert reply_of(events) == "わかりました。今のプランのままにします。"
    kept = PlanPayload.model_validate(plan_of(events))
    assert_kept(kept, shown)


@pytest.mark.asyncio
async def test_another_edit_while_the_period_question_is_pending_works_on_the_shown_plan():
    shown, weather = base_plan()
    asked = await chat_plan("1月中旬にしたい", shown, weather)
    after = await chat_plan("温泉を外して", asked, weather)
    assert after.status == "ok" and after.date == shown.date and after.slots


@pytest.mark.asyncio
@pytest.mark.parametrize("text,lang", [("明日にして", "ja"), ("Make it tomorrow", "en")])
async def test_moving_to_tomorrow_does_not_blank_the_plan_to_ask_the_departure_time(text, lang):
    shown, weather = base_plan()
    out = await chat_plan(text, shown, weather, lang)
    assert out.status == "ok" and out.slots and out.date.isoformat() == "2026-12-19"


@pytest.mark.asyncio
async def test_moving_to_today_after_the_day_is_over_keeps_the_plan_and_says_so():
    shown, _ = base_plan()
    now = datetime(2026, 12, 18, 20, tzinfo=JST)
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text="今日にして",
        now=now,
        weather=fair(date(2026, 12, 26), now=now),
        lang="ja",
    )
    out = await run_plan_day(PlanDayArgs(), turn)
    assert_kept(out, shown)
    assert "今日の行程の時間は過ぎています" in out.change_note
    assert out.question is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("text,lang", [("鉾立から行きます", "ja"), ("Start from Hokodate", "en")])
async def test_a_closed_origin_keeps_the_shown_plan_and_asks_for_another(text, lang):
    shown, weather = base_plan()
    out = await chat_plan(text, shown, weather, lang)
    assert_kept(out, shown)
    assert out.question is not None and out.question.key == "origin" and out.question.options
    assert out.plan_state.origin == shown.plan_state.origin


# 直前の変更の取り消しをチャットにつなぐ

UNDO_TEXTS = [
    "さっきの変更を取り消して",
    "今のをやめて、前に戻して",
    "1つ前に戻して",
    "一つ前に戻して",
    "undo",
    "Undo that",
    "go back to the previous plan",
    "Go back one step",
    "直前の変更を取り消したい",
    "前のプランに戻して",
    "前の案に戻したい",
    "さっきの案に戻して",
    "Take me back to the previous proposal",
    "cancel that change",
]


@pytest.mark.parametrize("text", UNDO_TEXTS)
def test_undo_phrases_are_read_as_undoing_the_last_change(text):
    shown, _ = base_plan()
    assert undo_request(text, shown, get_planning_data()) == "undo"


@pytest.mark.parametrize(
    "text",
    [
        "丸池様を戻して",
        "温泉を戻して",
        "Put the hot spring back",
        "出発を戻して",
        "最初の案に戻して",
        "案2に戻して",
        "Go back to the first plan",
        "Revert to proposal 1",
        "丸池様を外して",
        "1つ前の話なんだけど丸池様は？",
    ],
)
def test_other_phrases_are_not_undo(text):
    shown, _ = base_plan()
    shown.plan_state.dismissed = [Dismissed(id="ACT-0214", reason="none")]
    assert undo_request(text, shown, get_planning_data()) is None


@pytest.mark.parametrize("text", ["元に戻して", "戻して", "Put it back"])
def test_a_bare_put_it_back_is_undo_unless_a_removed_stop_could_also_be_meant(text):
    shown, _ = base_plan()
    assert undo_request(text, shown, get_planning_data()) == "undo"
    shown.plan_state.dismissed = [Dismissed(id="ACT-0214", reason="none")]
    assert undo_request(text, shown, get_planning_data()) == "ask"


async def _route(text, shown, weather, lang="ja"):
    from tests.planning.edit.test_plan_edit_misreads_and_lunch_place import route

    return await route(text, lang, shown, weather)


@pytest.mark.asyncio
async def test_undo_with_nothing_to_undo_says_so_and_changes_nothing():
    shown, weather = base_plan()
    shown.can_undo = False
    events, _ = await _route("さっきの変更を取り消して", shown, weather)
    assert reply_of(events) == "取り消せる変更がありません。" and plan_of(events) is None


@pytest.mark.asyncio
async def test_undo_asks_the_router_to_run_the_undo():
    shown, weather = base_plan()
    shown.can_undo = True
    events, _ = await _route("1つ前に戻して", shown, weather)
    assert [e["event"] for e in events] == ["undo_request", "done"]


@pytest.mark.asyncio
async def test_a_bare_put_it_back_with_a_removed_stop_asks_which():
    shown, weather = base_plan()
    shown.can_undo = True
    shown.plan_state.dismissed = [Dismissed(id="ACT-0214", reason="none")]
    events, _ = await _route("元に戻して", shown, weather)
    assert [e["event"] for e in events if e["event"] != "edit_record"] == ["token", "done"]
    assert "丸池様" in reply_of(events) and "を戻して" in reply_of(events) and "取り消して" in reply_of(events)


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["最初の案に戻して", "案2に戻して"])
async def test_going_back_several_steps_is_still_refused_with_the_one_step_hint(text):
    shown, weather = base_plan()
    shown.can_undo = True
    events, _ = await _route(text, shown, weather)
    assert "1つ前に戻して" in reply_of(events) and "できません" in reply_of(events)


@pytest.mark.asyncio
async def test_undo_in_chat_goes_back_one_plan_saves_it_and_says_what_was_undone(monkeypatch):
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import plan_action, turn_prep

    async def build(st, action=None, **kw):
        return plan(st, NOW, weather, action, data=get_planning_data())

    shown, weather = base_plan()
    monkeypatch.setattr(plan_action, "build_plan", build)
    repos = MemoryRepos()
    user = await repos.create_user("undo-owner", "Owner", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    first = await plan_action.apply_plan_action(
        repos,
        user,
        conv.id,
        PlanAction(kind="set_condition", key="visit_date", value="2026-12-26"),
        now=NOW,
        settings=Settings(intake_questions=False),
    )
    second = await plan_action.apply_plan_action(
        repos,
        user,
        conv.id,
        PlanAction(kind="chip", chip_id="more:water"),
        now=NOW,
        settings=Settings(intake_questions=False),
    )
    assert second.payload.can_undo
    prep = await turn_prep.prepare_turn(repos, user, conv.id, "1つ前に戻して", NOW)
    done = await plan_action.undo_in_chat(repos, prep, NOW, Settings(intake_questions=False))
    assert done is not None
    payload, text, snap = done
    assert snap.trigger == "undo" and snap.undo_of is not None
    assert [s.activity_id for s in payload.slots] == [s.activity_id for s in first.payload.slots]
    assert text.startswith("直前の変更") and "取り消しました" in text and "戻しました" in text
    again = await plan_action.undo_in_chat(
        repos,
        await turn_prep.prepare_turn(repos, user, conv.id, "1つ前に戻して", NOW),
        NOW,
        Settings(intake_questions=False),
    )
    assert again is None  # もう戻せるものが無い


@pytest.mark.asyncio
async def test_the_router_turns_the_undo_into_a_plan_event_and_a_sentence(monkeypatch):
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.routers.chat import _undo_events
    from app.usecases.records import plan_action, turn_prep
    from app.usecases.records.turn_record import TurnRecord

    shown, weather = base_plan()

    async def build(st, action=None, **kw):
        return plan(st, NOW, weather, action, data=get_planning_data())

    monkeypatch.setattr(plan_action, "build_plan", build)
    repos = MemoryRepos()
    user = await repos.create_user("undo-router", "Owner", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    s = Settings(intake_questions=False)
    await plan_action.apply_plan_action(
        repos,
        user,
        conv.id,
        PlanAction(kind="set_condition", key="visit_date", value="2026-12-26"),
        now=NOW,
        settings=s,
    )
    await plan_action.apply_plan_action(
        repos, user, conv.id, PlanAction(kind="chip", chip_id="more:water"), now=NOW, settings=s
    )
    prep = await turn_prep.prepare_turn(repos, user, conv.id, "1つ前に戻して", NOW)
    record = TurnRecord()
    events = await _undo_events(repos, prep, s, record)
    assert (
        [e["event"] for e in events] == ["plan", "token"]
        and record.snapshot_id is not None
        and record.payload is not None
    )
    assert (await repos.latest_snapshot(conv.id)).trigger == "undo"
    again = await _undo_events(
        repos, await turn_prep.prepare_turn(repos, user, conv.id, "1つ前に戻して", NOW), s, TurnRecord()
    )
    assert [e["event"] for e in again] == ["token"] and again[0]["data"]["text"] == "取り消せる変更がありません。"


# 相づちのあとに頼みが続く発話は、頼みをふつうに読む


@pytest.mark.parametrize(
    "text,rest",
    [
        ("楽しそう、お昼は軽くして", "お昼は軽くして"),
        ("いいですね、出発を10時にして", "出発を10時にして"),
        ("ありがとう！丸池様を外して", "丸池様を外して"),
        ("素敵ですね。いいですね、温泉を外して", "いいですね、温泉を外して"),
        ("いいですね、でも温泉は外して", "温泉は外して"),
        ("Sounds fun, skip lunch", "skip lunch"),
        ("Nice! Start at 10", "Start at 10"),
        ("Thanks, but skip the hot spring", "skip the hot spring"),
    ],
)
def test_a_leading_reaction_is_dropped_and_the_request_after_it_is_kept(text, rest):
    from app.usecases.planning.run.shown_plan_replies import strip_reaction

    assert strip_reaction(text) == rest


@pytest.mark.parametrize(
    "text",
    ["楽しそう", "いいですね", "ありがとう", "Sounds good", "Thanks", "いいですね！", "楽しそうな丸池様はどこ？"],
)
def test_a_reaction_alone_is_left_as_it_is(text):
    from app.usecases.planning.run.shown_plan_replies import strip_reaction

    assert strip_reaction(text) == text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [("楽しそう、お昼は軽くして", "ja"), ("いいですね、出発を10時にして", "ja"), ("Sounds fun, skip lunch", "en")],
)
async def test_a_request_after_a_reaction_is_not_answered_as_small_talk(text, lang):
    from tests.planning.edit.test_plan_edit_misreads_and_lunch_place import route
    from tests.support.chat_fakes import ScriptedChatModel
    from tests.support.plan_edit_support import shown_plan

    shown, weather = shown_plan(lang)
    model = ScriptedChatModel(script=[{"content": "LLM"}])
    events, turn = await route(text, lang, shown, weather, llm=model)
    assert not model.seen_messages  # 小話として LLM に返させない
    assert (
        turn.user_text
        == {
            "ja": {
                "楽しそう、お昼は軽くして": "お昼は軽くして",
                "いいですね、出発を10時にして": "出発を10時にして",
            }.get(text),
            "en": "skip lunch",
        }[lang]
    )


# 日付の聞き返しは、新しい案のカードにしない


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["12月5日にして", "1月中旬にしたい"])
async def test_a_date_question_leaves_no_new_plan_card_in_the_saved_reply(text):
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import turn_prep

    shown, weather = base_plan()
    asked = await chat_plan(text, shown, weather)
    assert asked.edit_result["changed"] is False  # 画面の isNewProposal もこれで案のカードにしない
    repos = MemoryRepos()
    user = await repos.create_user("card-owner", "Owner", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    prep = await turn_prep.prepare_turn(repos, user, conv.id, text, NOW)
    await turn_prep.record_plan(repos, prep, shown, trigger="chat")
    await turn_prep.record_plan(repos, prep, asked, trigger="chat")
    msg = await turn_prep.record_answer(repos, prep, asked.change_note, {"plan": True})
    assert "plan_payload" not in msg.meta


# プランそのものの時刻の質問は、直前の話題に引きずられず、プランの値で答える

PLAN_TIME_ASKS = [
    ("何時に帰れる？", "ja"),
    ("何時に帰れますか", "ja"),
    ("帰りは何時？", "ja"),
    ("帰着は何時ですか", "ja"),
    ("何時に出発？", "ja"),
    ("何時に出る？", "ja"),
    ("出発時刻は？", "ja"),
    ("What time will we get back?", "en"),
    ("When do we get back?", "en"),
    ("What time do we leave?", "en"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("text,lang", PLAN_TIME_ASKS)
async def test_a_question_about_the_plans_own_times_is_answered_from_the_plan_after_a_facility_question(text, lang):
    from app.core.settings import Settings
    from app.usecases.chat_turn.context import TurnContext
    from app.usecases.chat_turn.entry import route_turn

    shown, weather = base_plan(lang)
    turn = turn_of(shown, weather, text, lang)
    turn.prev_assistant = "あぽん西浜の営業時間は6:00〜21:30です。"
    msgs = [
        {"role": "user", "content": "この温泉は何時まで？"},
        {"role": "assistant", "content": turn.prev_assistant},
        {"role": "user", "content": text},
    ]
    ctx = TurnContext(
        messages=msgs, settings=Settings(intent_llm_enabled=False), turn=turn
    )  # LLM は渡さない（使えば落ちる）
    events = [e async for e in route_turn(ctx)]
    assert ctx.answered
    reply = reply_of(events)
    want = (
        shown.return_leg.time
        if text
        in (
            "何時に帰れる？",
            "何時に帰れますか",
            "帰りは何時？",
            "帰着は何時ですか",
            "What time will we get back?",
            "When do we get back?",
        )
        else shown.departure.time
    )
    assert want in reply and "21:30" not in reply and plan_of(events) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["丸池様は何時から？", "あぽん西浜は何時まで？", "もし温泉を入れたら何時に帰れる？"])
async def test_other_time_questions_are_not_taken_by_the_plan_time_answer(text):
    from app.usecases.answers.consultation_answers import plan_time_answer

    shown, _ = base_plan()
    assert plan_time_answer(shown, text, "ja") is None


# 理由の句は、どれも文として終わる（展開したカード・why の答えに句がそのまま出る）


def test_every_reason_clause_ends_as_a_sentence():
    import re
    from collections import defaultdict

    from app.usecases.i18n import T

    # 句末が名詞・「に」「て」で止まる断片（ので止まる句は、続く句が無ければ render が「選びました」を足す）
    fragment = re.compile(r"(?:に|て|を1つ|ち|あと|うち|ころ)$")
    bad = defaultdict(list)
    for key, entry in T.items():
        if key.startswith("reason.") and key != "reason.quote":
            text = re.sub(r"\{[^}]+\}", "X", entry["ja"]).rstrip("。")
            if fragment.search(text):
                bad[key].append(text)
    assert not bad, dict(bad)
