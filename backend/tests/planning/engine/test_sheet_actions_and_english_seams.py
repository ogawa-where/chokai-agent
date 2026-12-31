"""プランの粗の修正の回帰：/plan の操作・古い保存状態・お昼・英語の継ぎ目"""

from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import ConditionItem, PlanAction, PlanPayload
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.planning.engine.test_day_without_month_and_cancel import _summer_state
from tests.support.planning_fakes import fair, unknown
from tests.support.shown_plan_support import NOW, base_plan

DAY = date(2026, 12, 26)
DAY_SET = PlanAction(kind="set_condition", key="visit_date", value="2026-12-26")


async def _world(monkeypatch, actions, lang="ja", seed=None, empty=None):
    """12/26 の遊佐のプランを最初の案として保存してから、操作を順に /plan で適用する（LLM なし）"""
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import plan_action
    from app.usecases.records.snapshot_store import save_snapshot

    shown0, weather = base_plan(lang)
    if seed is not None:
        shown0, weather = seed, fair(seed.date, now=NOW)

    async def build(st, action=None, **kw):
        return plan(st, NOW, weather, action, data=get_planning_data(), lang=kw.get("lang", "ja"))

    async def fetch(settings=None):
        return weather

    monkeypatch.setattr(plan_action, "build_plan", empty or build)
    monkeypatch.setattr("app.clients.jma_client.fetch_weather_context", fetch)
    repos = MemoryRepos()
    user = await repos.create_user("f12", "Owner", lang)
    conv = await repos.create_conversation(user.id, "Trip")
    s = Settings(intake_questions=False)
    await save_snapshot(repos, user.id, conv.id, shown0.model_copy(deep=True), "plan", None, None)
    shown = []
    for action in actions:
        shown.append(await plan_action.apply_plan_action(repos, user, conv.id, action, now=NOW, settings=s, lang=lang))
    return repos, user, conv, s, shown


def _times(start, end):
    return PlanAction(
        kind="set_conditions",
        items=[ConditionItem(key="start_time", value=start), ConditionItem(key="end_time", value=end)],
    )


# /plan の操作で結果が空になるとき、表示中のプランを残して理由と問いを返す


def _same_plan(a, b):
    return [(x.activity_id, x.start) for x in a.slots] == [(x.activity_id, x.start) for x in b.slots]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action,lang",
    [
        (_times(900, 940), "ja"),
        (_times(900, 940), "en"),
        (PlanAction(kind="set_condition", key="visit_date", value="2026-12-10"), "ja"),
        (PlanAction(kind="set_condition", key="visit_date", value="2026-12-10"), "en"),
    ],
)
async def test_a_sheet_change_that_leaves_nothing_keeps_the_shown_plan_and_says_why(monkeypatch, action, lang):
    shown, _ = base_plan(lang)
    repos, user, conv, s, out = await _world(monkeypatch, [action], lang)
    got = out[-1].payload
    assert got.status == "ok" and _same_plan(got, shown) and got.date == shown.date
    assert got.change_note and got.question is not None and got.edit_result["changed"] is False
    assert (
        got.plan_state.conditions.visit_date.value == shown.plan_state.conditions.visit_date.value
    )  # 組めなかった条件は残さない
    assert got.plan_state.conditions.start_time.value == shown.plan_state.conditions.start_time.value
    assert any(o.action.kind == "skip_question" for o in got.question.options)
    reply = out[-1].reply_message
    assert reply and ("15:00" not in reply or "could not" in reply.lower() or "組め" in reply or "足り" in reply)


@pytest.mark.asyncio
async def test_moving_the_date_to_tomorrow_on_the_sheet_does_not_empty_the_plan_to_ask_for_the_time(monkeypatch):
    _, _, _, _, out = await _world(
        monkeypatch, [PlanAction(kind="set_condition", key="visit_date", value="2026-12-19")]
    )
    got = out[-1].payload
    assert got.status == "ok" and got.slots and got.date == date(2026, 12, 19)


async def _no_plan(st, action=None, **kw):
    st = st.model_copy(deep=True)
    if action is not None and action.kind == "set_condition" and action.key == "visit_date":
        st.conditions.visit_date.value = date.fromisoformat(action.value)
    return PlanPayload(status="no_plan", plan_state=st, notes=["この条件で組める体験が見つかりませんでした"])


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["ja", "en"])
async def test_a_sheet_change_that_finds_no_experience_keeps_the_shown_plan_and_says_why(monkeypatch, lang):
    shown, _ = base_plan(lang)
    _, _, _, _, out = await _world(monkeypatch, [_times(900, 960)], lang, empty=_no_plan)
    got = out[-1].payload
    assert (
        got.status == "ok"
        and _same_plan(got, shown)
        and got.question is not None
        and got.edit_result["changed"] is False
    )
    assert got.change_note and (
        "kept your current plan" in got.change_note
        or "stays" in got.change_note
        or "残しました" in got.change_note
        or "のまま" in got.change_note
    )
    assert got.plan_state.conditions.start_time.value == shown.plan_state.conditions.start_time.value
    assert out[-1].reply_message == got.change_note


@pytest.mark.asyncio
async def test_a_date_change_that_finds_no_experience_still_replaces_the_plan_as_in_the_chat(monkeypatch):
    """日付を変えた組めない結果は、チャットの条件変更と同じく置き換える（前の日のプランは新しい日の答えではない）。"""
    _, _, _, _, out = await _world(
        monkeypatch, [PlanAction(kind="set_condition", key="visit_date", value="2026-12-29")], empty=_no_plan
    )
    assert out[-1].payload.status == "no_plan"


# 古い保存状態（cross_area の印が無い）を、取り消し以外（チップ・条件シート）で組み直す


async def _old_cross_area_world(monkeypatch):
    """夏の遊佐で「丸池様を入れて」（地域をまたぐ追加）のあとの行程を、cross_area の印が無い古い形で保存した会話。"""
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import plan_action
    from app.usecases.records.snapshot_store import save_snapshot

    weather = unknown()
    data = get_planning_data()
    base = plan(_summer_state(), NOW, weather, None, data=data)
    added = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(
            plan_state=base.plan_state,
            plan_payload=base.model_copy(deep=True),
            user_text="丸池様を入れて",
            now=NOW,
            weather=weather,
            lang="ja",
        ),
    )
    assert added.status == "ok" and added.plan_state.day.cross_area
    old = added.model_copy(deep=True)
    old.plan_state.day.cross_area = False  # 印を付ける前の版が保存した形

    async def build(st, action=None, **kw):
        return plan(st, NOW, weather, action, data=data)

    async def fetch(settings=None):
        return weather

    monkeypatch.setattr(plan_action, "build_plan", build)
    monkeypatch.setattr("app.clients.jma_client.fetch_weather_context", fetch)
    repos = MemoryRepos()
    user = await repos.create_user("old12", "Owner", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    await save_snapshot(repos, user.id, conv.id, old, "plan", None, None)
    return repos, user, conv, Settings(intake_questions=False), added, plan_action


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action",
    [
        PlanAction(kind="chip", chip_id="more:water"),
        PlanAction(kind="recompute"),
        PlanAction(kind="set_condition", key="effort", value="easy"),
        _times(540, 1000),
    ],
)
async def test_a_stored_state_without_the_cross_area_mark_is_not_emptied_by_a_chip_or_the_sheet(monkeypatch, action):
    repos, user, conv, s, added, plan_action = await _old_cross_area_world(monkeypatch)
    out = await plan_action.apply_plan_action(repos, user, conv.id, action, now=NOW, settings=s)
    assert out.payload.status == "ok" and out.payload.slots
    assert "ACT-0214" in {x.activity_id for x in out.payload.slots}  # 追加した丸池様が残る
    assert (
        "組めません" not in (out.payload.change_note or "") and out.payload.question is None
    )  # 守りで残したのではなく、組み直せた


@pytest.mark.asyncio
async def test_undo_rebuilds_a_stored_state_without_the_cross_area_mark(monkeypatch):
    repos, user, conv, s, added, plan_action = await _old_cross_area_world(monkeypatch)
    out = await plan_action.apply_plan_action(
        repos, user, conv.id, PlanAction(kind="set_condition", key="start_time", value=600), now=NOW, settings=s
    )
    assert out.payload.status == "ok"
    undone = await plan_action.apply_plan_action(repos, user, conv.id, PlanAction(kind="undo"), now=NOW, settings=s)
    assert undone.payload.status == "ok" and "ACT-0214" in {x.activity_id for x in undone.payload.slots}


# 今と同じ地域への「組み直す」を選択肢にしない


def _dec20_plan():
    import json
    from pathlib import Path

    return PlanPayload.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures" / "dec20_plan.json").read_text())
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["いいね、温泉も入れて", "温泉も入れて"])
async def test_adding_a_hot_spring_never_offers_to_replan_in_the_area_the_plan_is_already_in(text):
    from tests.support.shown_plan_support import chat_plan

    shown = _dec20_plan()
    out = await chat_plan(text, shown, fair(shown.date, now=NOW))
    labels = [o.label for o in (out.question.options if out.question else [])]
    assert shown.area.name not in out.change_note and not any(shown.area.name in label for label in labels)


# 日付の聞き返し（どの日にしますか？）への「はい」


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,text", [("ja", "はい"), ("ja", "それでいい"), ("en", "yes")])
async def test_yes_to_a_which_day_question_asks_again_instead_of_confirming_the_plan(lang, text):
    from app.schemas.plan import Question, QuestionOption
    from tests.chat.test_chat_turn_done_events import _run
    from tests.planning.edit.test_edit_ops import turn

    shown, weather = base_plan(lang)
    ask = (
        "来月のどの日にしますか？ 下から選ぶか、「1月10日」のように教えてください。今のプランはそのままです。"
        if lang == "ja"
        else "Which day next month? Pick one below. Your current plan stays as it is."
    )
    shown.change_note = ask
    shown.question = Question(
        kind="edit",
        key="visit_date",
        text="",
        free_text=False,
        options=[
            *[
                QuestionOption(
                    label=f"1/{d}", action=PlanAction(kind="set_condition", key="visit_date", value=f"2027-01-{d:02d}")
                )
                for d in (1, 2, 3, 9)
            ],
            QuestionOption(
                label="Keep as is" if lang == "en" else "このままで",
                action=PlanAction(kind="skip_question", key="edit"),
            ),
        ],
    )
    t = turn(shown, text, lang, previous=ask)
    events = await _run(text, t)
    said = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert said == ask and "このプランを登録" not in said and "Save this plan" not in said


# 「なぜこの順番？」


@pytest.mark.parametrize(
    "lang,text", [("ja", "なぜこの順番なの？"), ("ja", "この順番の理由は？"), ("en", "Why this order?")]
)
def test_why_this_order_says_the_order_first(lang, text):
    from app.usecases.planning.write.why_plan import why_plan_answer

    shown, _ = base_plan(lang)
    said = why_plan_answer(text, shown, lang)
    first = said.split("\n")[0]
    titles = [s.title for s in shown.slots]
    assert first.startswith("時間帯の順に並べています" if lang == "ja" else "The plan runs in time-of-day order")
    assert all(title in first for title in titles) and first.index(titles[0]) < first.index(titles[1]) < first.index(
        titles[-1]
    )
    assert "No reason for this order is recorded" not in said and "順番にした理由は記録されていません" not in said


def test_why_is_this_plan_like_this_still_gives_the_reasons_for_each_stop():
    from app.usecases.planning.write.why_plan import why_plan_answer

    shown, _ = base_plan()
    assert "一日として組みました" in why_plan_answer("なぜこのプランなの？", shown, "ja")


# 出発地・人数を変えても行程が同じなら、変更の文だけで答える


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,text", [("ja", "出発地を遊佐駅にして")])
async def test_a_change_that_keeps_the_same_stops_is_answered_with_the_change_note_only(lang, text):
    from app.core.settings import Settings
    from app.usecases.chat_turn import plan_narration
    from tests.support.shown_plan_support import chat_plan, turn_of

    shown, weather = base_plan(lang)
    out = await chat_plan(text, shown, weather, lang)
    turn = turn_of(shown, weather, text, lang)
    turn.payloads.append(out)
    said = plan_narration.chat_plan_text(out, turn, Settings())
    assert [s.activity_id for s in out.slots] == [s.activity_id for s in shown.slots] and out.change_note
    assert said == out.change_note and "3 件のプランを組みました" not in said and "I put together" not in said


# 「Next, 」のあとの大文字


@pytest.mark.parametrize(
    "question,expected",
    [
        (
            "If you're unsure, just the closest one is fine. Please tell me the date.",
            "Next, if you're unsure, just the closest one is fine. Please tell me the date.",
        ),
        (
            "Sat, Dec 26, 2 adults — got it. How would you like to spend the day?",
            "Next, How would you like to spend the day?",
        ),  # 前置きしてきた「— got it.」の受け止めは、「Next, 」のあとに重ねない
        ("I'll plan it for you.", "Next, I'll plan it for you."),
        ("How long would you like to stay?", "Next, How long would you like to stay?"),
        ("Please tell me the date you want to go.", "Next, please tell me the date you want to go."),
    ],
)
def test_follow_on_does_not_leave_a_capital_after_next(question, expected):
    from app.usecases.text import follow_on

    assert follow_on("en", question) == expected
    assert follow_on("ja", "何時に出発しますか？") == "続けて、何時に出発しますか？"


# お昼を外したあとの「お昼はどこで食べるの？」


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,text", [("ja", "お昼はどこで食べるの？")])
async def test_lunch_options_say_when_the_plan_has_no_lunch_slot(lang, text):
    from app.usecases.answers.catalog_answers import lunch_answer
    from tests.support.shown_plan_support import chat_plan, turn_of

    shown, weather = base_plan(lang)
    with_lunch = lunch_answer(turn_of(shown, weather, text, lang), get_planning_data())
    assert with_lunch is not None and "お昼の枠が入っていません" not in with_lunch and "no lunch slot" not in with_lunch
    removed = await chat_plan("お昼を外して", shown, weather, lang)
    assert not any(s.kind.startswith("lunch") for s in removed.slots)
    said = lunch_answer(turn_of(removed, weather, text, lang), get_planning_data())
    assert said is not None and ("お昼の枠が入っていません" in said or "no lunch slot" in said)


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["ja", "en"])
async def test_a_winter_closed_trailhead_as_the_origin_on_the_sheet_keeps_the_shown_plan(monkeypatch, lang):
    """冬期閉鎖の登山口を条件シートで出発地にすると、組めず空（聞き返し）になっていた。プランを残して理由と問いを返す。"""
    shown = _dec20_plan()
    action = PlanAction(
        kind="set_conditions",
        items=[ConditionItem(key="origin", value="ORG-0013"), ConditionItem(key="return_trip", value=True)],
    )
    _, _, _, _, out = await _world(monkeypatch, [action], lang, seed=shown)
    got = out[-1].payload
    assert got.status == "ok" and _same_plan(got, shown)
    assert got.change_note and got.question is not None and got.plan_state.origin == shown.plan_state.origin


# 「今のプランを見せて」は表示中のプランの要約で答える（LLM の自由文にしない）


@pytest.mark.parametrize(
    "text", ["今のプランを見せて", "プランを教えて", "プランを教えてください", "今のプランを見せてください"]
)
def test_show_me_the_plan_is_answered_from_the_shown_plan(text):
    from app.usecases.answers.consultation_answers import shown_plan_answer
    from tests.support.shown_plan_support import turn_of

    shown, weather = base_plan()
    reply, confirmation = shown_plan_answer(turn_of(shown, weather, text), get_planning_data())
    assert confirmation is None and reply and all(s.title in reply for s in shown.slots if s.kind == "activity")
    assert "確認できませんでした" not in reply and "戻しました" not in reply


@pytest.mark.parametrize(
    "text", ["プランを変えて", "プランを教えて、なぜ丸池様？", "このプランの料金を教えて", "お昼を教えて"]
)
def test_other_requests_about_the_plan_are_not_taken_as_show_me_the_plan(text):
    from app.usecases.answers.consultation_answers import shown_plan_answer
    from tests.support.shown_plan_support import turn_of

    shown, weather = base_plan()
    assert shown_plan_answer(turn_of(shown, weather, text), get_planning_data())[0] is None
