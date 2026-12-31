"""プランの粗の修正の回帰：月を言わない日付・取り消し・昼食・出発地の変更など"""

from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Dismissed, PlanAction, PlanPayload
from app.usecases.planning.core.dates import find_date_phrases, parse_date_text
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.planning_fakes import fair, state, unknown
from tests.support.shown_plan_support import JST, NOW, base_plan, chat_plan, turn_of

TODAY = date(2026, 12, 18)


# 月を言わない日付（「21日にして」）

ANCHOR = date(2026, 12, 26)  # 今のプラン・決まっている日付


@pytest.mark.parametrize(
    "text,expected",
    [
        ("21日にして", date(2026, 12, 21)),
        ("やっぱり21日にしてください", date(2026, 12, 21)),
        ("21日", date(2026, 12, 21)),
        ("二十一日にして", date(2026, 12, 21)),
        ("Change the date to the 21st", date(2026, 12, 21)),
        ("How about the 21st?", date(2026, 12, 21)),
        ("Make it the 31st", date(2026, 12, 31)),
        ("来月21日にして", date(2027, 1, 21)),
    ],
)  # 来月の日は、今のプランの月ではなく来月の日（「来月の10日です」）
def test_a_day_without_a_month_is_a_day_of_the_month_of_the_current_date(text, expected):
    assert parse_date_text(text, TODAY, ANCHOR) == expected


def test_a_day_without_a_month_takes_the_month_of_a_date_in_another_month():
    assert parse_date_text("21日にして", TODAY, date(2027, 7, 24)) == date(2027, 7, 21)
    assert parse_date_text("the 3rd please", TODAY, date(2027, 7, 24)) == date(2027, 7, 3)


@pytest.mark.parametrize("text", ["21日にして", "25日に行きたい", "the 21st", "Let's go on the 25th"])
def test_a_day_without_a_month_is_left_alone_when_no_date_is_known(text):
    assert parse_date_text(text, TODAY) is None and not any(day for _, day in find_date_phrases(text, TODAY))


@pytest.mark.parametrize(
    "text",
    [
        "3日間で回りたい",
        "2日目はどうする",
        "1日で回れますか",
        "もう1日組んでほしい",
        "1日券はありますか",
        "the 2nd day",
        "my 3rd visit",
    ],
)
def test_durations_and_ordinals_are_not_read_as_a_day_of_the_month(text):
    assert all(day is None for _, day in find_date_phrases(text, TODAY, ANCHOR))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang", [("21日にして", "ja"), ("やっぱり21日にしてください", "ja"), ("Change the date to the 21st", "en")]
)
async def test_a_day_without_a_month_changes_the_date_of_the_shown_plan(text, lang):
    shown, weather = base_plan(lang)
    out = await chat_plan(text, shown, weather, lang)
    assert out.status == "ok" and out.date == date(2026, 12, 21)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang,date_text",
    [
        ("やっぱり21日にしてください", "ja", "21日"),
        ("21日", "ja", None),
        ("Change the date to the 21st", "en", "the 21st"),
    ],
)
async def test_a_day_without_a_month_changes_the_date_before_a_plan_is_shown(text, lang, date_text):
    shown, weather = base_plan(lang)
    shown.plan_state.conditions.visit_date.value = date(2026, 12, 20)
    turn = PlanTurn(plan_state=shown.plan_state, plan_payload=None, user_text=text, now=NOW, weather=weather, lang=lang)
    out = await run_plan_day(PlanDayArgs(date_text=date_text), turn)
    assert out.plan_state.conditions.visit_date.value == date(2026, 12, 21)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang,expect", [("10日にして", "ja", "来月の1月10日"), ("Make it the 10th", "en", "next month's")]
)
async def test_a_past_day_without_a_month_asks_for_next_month_and_keeps_the_plan(text, lang, expect):
    shown, weather = base_plan(lang)
    out = await chat_plan(text, shown, weather, lang)
    assert out.status == "ok" and out.date == shown.date
    assert expect in out.change_note and out.question is not None and out.question.key == "visit_date"
    pick = next(o for o in out.question.options if o.action.kind == "set_condition")
    assert pick.action.value == "2027-01-10"


# 取り消しで前の案を組み直すと空になる（地域をまたいで追加した体験）


def _summer_state():
    import json
    from pathlib import Path

    from app.schemas.plan import PlanState

    return PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures" / "summer_state.json").read_text())
    )


async def _summer_snapshots(texts):
    """2027-07-24（土）・2人・車・遊佐駅発のプランから、直しを順に行い、各段のプランを返す（LLM なし）。"""
    data = get_planning_data()
    weather = unknown()
    shown = plan(_summer_state(), NOW, weather, None, data=data)
    assert shown.status == "ok"
    steps = [shown]
    for text in texts:
        steps.append(
            await run_plan_day(
                PlanDayArgs(),
                PlanTurn(
                    plan_state=steps[-1].plan_state,
                    plan_payload=steps[-1].model_copy(deep=True),
                    user_text=text,
                    now=NOW,
                    weather=weather,
                    lang="ja",
                ),
            )
        )
    return steps, weather, data


def _slots(p):
    return [(s.activity_id, s.start) for s in p.slots]


@pytest.mark.asyncio
async def test_a_state_after_adding_an_experience_in_another_area_rebuilds_to_the_same_plan():
    steps, weather, data = await _summer_snapshots(["丸池様を入れて", "出発を8時にして", "最初のを外して"])
    added, early, removed = steps[1:]
    assert "ACT-0214" in {s.activity_id for s in added.slots} and early.status == removed.status == "ok"
    for step in (added, early):  # 取り消し・チップが使う「保存した状態から組み直す」と、その段の行程が同じになる
        for action in (None, PlanAction(kind="undo")):
            rebuilt = plan(step.plan_state.model_copy(deep=True), NOW, weather, action, data=data)
            assert rebuilt.status == "ok" and _slots(rebuilt) == _slots(step)


@pytest.mark.asyncio
async def test_a_chip_on_a_plan_with_experiences_in_two_areas_does_not_empty_the_plan():
    steps, weather, data = await _summer_snapshots(["丸池様を入れて"])
    out = plan(
        steps[-1].plan_state.model_copy(deep=True),
        NOW,
        weather,
        PlanAction(kind="chip", chip_id="more:water"),
        data=data,
    )
    assert out.status == "ok" and out.slots


def test_the_cross_area_mark_is_only_set_when_the_added_experiences_span_areas():
    data = get_planning_data()
    one = plan(state(date(2027, 7, 24)), NOW, unknown(), None, data=data)
    assert one.status == "ok" and one.plan_state.day.cross_area is False


# 取り消し


async def _undo_world(monkeypatch, actions):
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import plan_action

    weather = fair(date(2026, 12, 26))

    async def build(st, action=None, **kw):
        return plan(st, NOW, weather, action, data=get_planning_data())

    monkeypatch.setattr(plan_action, "build_plan", build)
    repos = MemoryRepos()
    user = await repos.create_user("undo11", "Owner", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    s = Settings(intake_questions=False)
    shown = []
    for action in actions:
        shown.append(await plan_action.apply_plan_action(repos, user, conv.id, action, now=NOW, settings=s))
    return repos, user, conv, s, shown, build


async def _undo(repos, user, conv, s):
    from app.usecases.records import plan_action, turn_prep

    prep = await turn_prep.prepare_turn(repos, user, conv.id, "1つ前に戻して", NOW)
    return await plan_action.undo_in_chat(repos, prep, NOW, s)


DAY_SET = PlanAction(kind="set_condition", key="visit_date", value="2026-12-26")
WATER = PlanAction(kind="chip", chip_id="more:water")
LATE = PlanAction(kind="set_condition", key="start_time", value=600)


@pytest.mark.asyncio
async def test_a_turn_that_changed_nothing_is_not_an_undo_step(monkeypatch):
    repos, user, conv, s, shown, _ = await _undo_world(
        monkeypatch, [DAY_SET, LATE, DAY_SET]
    )  # 3つ目は日付を同じにしただけ
    first, second, third = (x.payload for x in shown)
    assert [x.activity_id for x in third.slots] == [
        x.activity_id for x in second.slots
    ] and third.plan_state.conditions.start_time.value == 600
    assert third.can_undo
    payload, text, snap = await _undo(repos, user, conv, s)
    assert (
        payload.plan_state.conditions.start_time.value is None
    )  # 出発10時の変更を戻した（無変更の一巡を戻しただけにしない）
    assert "出発" in text


@pytest.mark.asyncio
async def test_a_first_plan_followed_by_no_change_cannot_be_undone(monkeypatch):
    repos, user, conv, s, shown, _ = await _undo_world(monkeypatch, [DAY_SET, DAY_SET])
    assert shown[1].payload.can_undo is False
    assert await _undo(repos, user, conv, s) is None


@pytest.mark.asyncio
async def test_undoing_after_an_undo_names_the_change_it_undoes_not_the_undo_itself(monkeypatch):
    repos, user, conv, s, shown, _ = await _undo_world(monkeypatch, [DAY_SET, LATE, WATER])
    _, first_text, _ = await _undo(repos, user, conv, s)
    assert "案" not in first_text.split("を取り消しました")[0]
    _, second_text, _ = await _undo(repos, user, conv, s)
    undone = second_text.split("を取り消しました")[0]
    assert "出発" in undone and "戻しました" not in undone


@pytest.mark.asyncio
async def test_an_undo_that_would_leave_an_empty_plan_is_not_done(monkeypatch):
    from app.routers.chat import _undo_events
    from app.usecases.records import plan_action, turn_prep
    from app.usecases.records.turn_record import TurnRecord

    repos, user, conv, s, shown, build = await _undo_world(monkeypatch, [DAY_SET, LATE])

    async def empty(st, action=None, **kw):
        return PlanPayload(status="no_plan", plan_state=st)

    monkeypatch.setattr(plan_action, "build_plan", empty)
    before = await repos.latest_snapshot(conv.id)
    prep = await turn_prep.prepare_turn(repos, user, conv.id, "undo", NOW)
    with pytest.raises(plan_action.UndoUnavailable):
        await plan_action.undo_in_chat(repos, prep, NOW, s)
    with pytest.raises(plan_action.UndoUnavailable):
        await plan_action.apply_plan_action(repos, user, conv.id, PlanAction(kind="undo"), now=NOW, settings=s)
    events = await _undo_events(repos, prep, s, TurnRecord())
    assert [e["event"] for e in events] == ["token"] and "今のプランのまま" in events[0]["data"]["text"]
    assert (await repos.latest_snapshot(conv.id)).id == before.id


# 「全部でどのくらい？」は出発〜帰着の総所要時間


@pytest.mark.parametrize(
    "text,lang,expect",
    [
        ("全部でどのくらいかかる？", "ja", "9:00出発、14:55帰着で、全部で約5時間55分"),
        ("全部でどのくらい時間がかかりますか", "ja", "約5時間55分"),
        ("全部でどのくらい？", "ja", "約5時間55分"),
        ("全部で何時間？", "ja", "約5時間55分"),
        ("How long does the whole plan take?", "en", "9:00 to 14:55, about 5 hours 55 minutes"),
        ("How long will this take in total?", "en", "5 hours 55 minutes"),
    ],
)
def test_the_total_time_of_the_plan_is_answered_from_departure_and_return(text, lang, expect):
    from app.usecases.answers.consultation_answers import plan_time_answer

    shown, _ = base_plan(lang)
    assert expect in plan_time_answer(shown, text, lang)


@pytest.mark.parametrize(
    "text,lang",
    [
        ("全部でいくらかかる？", "ja"),
        ("全部でどのくらいお金がかかる？", "ja"),
        ("全部で何円？", "ja"),
        ("入浴は全部でどのくらい？", "ja"),
        ("全部でどれくらい歩く？", "ja"),
        ("もし温泉を入れたら全部でどのくらい？", "ja"),
        ("How much does it cost in total?", "en"),
        ("How long is the drive to Maruike?", "en"),
    ],
)
def test_questions_about_cost_or_one_thing_are_not_the_total_time(text, lang):
    from app.usecases.answers.consultation_answers import plan_time_answer

    shown, _ = base_plan(lang)
    assert plan_time_answer(shown, text, lang) is None


@pytest.mark.asyncio
async def test_the_total_time_question_is_answered_in_the_route_without_the_llm():
    from tests.chat.test_date_question_and_buttons import route_after

    shown, weather = base_plan()
    events, _ = await route_after(shown, weather, "全部でどのくらいかかる？", "プランです。")
    assert events is not None and "全部で約5時間55分" in "".join(
        e["data"].text if hasattr(e["data"], "text") else e["data"].get("text", "")
        for e in events
        if e["event"] == "token"
    )


# 好みの文に「local food」があっても、食の一覧に流さない


async def _routed(text, lang):
    from app.core.settings import Settings
    from app.usecases.chat_turn.context import TurnContext
    from app.usecases.chat_turn.entry import route_turn

    turn = PlanTurn(user_text=text, now=NOW, weather=fair(date(2026, 12, 20)), lang=lang)
    ctx = TurnContext(
        messages=[{"role": "user", "content": text}], settings=Settings(intent_llm_enabled=False), turn=turn
    )
    events = [e async for e in route_turn(ctx)]
    return ctx.answered, events


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        (
            "I'd like a relaxing day trip on Sunday December 20th, 2 adults by car. We love hot springs and local food.",
            "en",
        ),
        ("We love hot springs and local food.", "en"),
        ("12月20日に2人で日帰りしたい。温泉とご当地グルメが好き", "ja"),
    ],
)
async def test_a_preference_for_local_food_in_a_first_message_is_not_answered_with_the_food_list(text, lang):
    answered, _ = await _routed(text, lang)
    assert not answered


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang", [("What local food can I try?", "en"), ("ご当地グルメは？", "ja"), ("名物を教えて", "ja")]
)
async def test_a_question_about_local_food_still_gets_the_food_list(text, lang):
    answered, events = await _routed(text, lang)
    assert answered


# 昼食の変更


async def _route_text(text, lang="ja"):
    from tests.chat.test_date_question_and_buttons import route_after

    shown, weather = base_plan(lang)
    events, _ = await route_after(shown, weather, text, "プランです。")
    assert events is not None, text
    from tests.planning.edit.test_plan_edit_misreads_and_lunch_place import plan_of, reply_of

    return reply_of(events), plan_of(events), shown


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,word",
    [
        ("お昼を海鮮にしたい", "海鮮"),
        ("昼食を海鮮にして", "海鮮"),
        ("お昼をカフェにして", "カフェ"),
        ("お昼を寿司屋にして", "寿司屋"),
        ("お昼は海鮮がいい", "海鮮"),
    ],
)
async def test_a_lunch_wish_names_the_word_without_a_particle_and_changes_nothing(text, word):
    reply, plan_payload, shown = await _route_text(text)
    assert (
        f"「{word}」に当たるお昼の場所は見つかりませんでした" in reply and "多めに" not in reply
    )  # 「海」の関心に読まない
    assert plan_payload is None  # プランは変えない（新しい案のカードも出さない）


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["お昼を別の店にして", "お昼は別の場所がいい"])
async def test_a_lunch_at_another_place_offers_the_other_places_that_fit(text):
    reply, plan_payload, shown = await _route_text(text)
    current = next(s.lunch.name for s in shown.slots if s.lunch and s.lunch.spot_id)
    assert "ほかのお昼の候補" in reply and current not in plan_payload["question"]["options"][0]["label"]
    picks = [o for o in plan_payload["question"]["options"] if o["action"]["kind"] == "edit"]
    assert 1 <= len(picks) <= 3
    assert [s["activity_id"] for s in plan_payload["slots"]] == [s.activity_id for s in shown.slots]


@pytest.mark.parametrize("text", ["お昼に魚は苦手です", "お昼は肉がいらない", "お昼は海鮮が食べられない"])
def test_a_dislike_of_a_food_is_not_a_lunch_place(text):
    from app.usecases.planning.read.lunch_place import lunch_place_noun

    assert lunch_place_noun(text) is None


# 出発地の変更（駅・登山口）


@pytest.mark.parametrize(
    "text,lang,ref",
    [
        ("出発地を遊佐駅にして", "ja", "ORG-0025"),
        ("出発地を象潟駅に変更", "ja", "ORG-0018"),
        ("スタートを酒田駅にして", "ja", "ORG-0022"),
        ("遊佐駅を出発地にして", "ja", "ORG-0025"),
        ("鉾立の駐車場から出発したい", "ja", "ORG-0003"),
        ("象潟口の5合目から出発にして", "ja", "ORG-0003"),
        ("Start from Yuza Station instead", "en", "ORG-0025"),
        ("Change the starting point to Kisakata Station", "en", "ORG-0018"),
    ],
)
def test_a_stated_departure_place_is_read_as_the_origin(text, lang, ref):
    from app.usecases.planning.core.origin import stated_origin

    found = stated_origin(text, get_planning_data(), lang)
    assert found is not None and found.ref == ref


@pytest.mark.parametrize("text", ["出発を10時にして", "出発を午後にして", "Start at 10", "出発は9時でお願い"])
def test_a_departure_time_is_not_an_origin(text):
    from app.usecases.planning.core.origin import stated_origin

    assert stated_origin(text, get_planning_data(), "ja") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [("出発地を遊佐駅にして", "ja"), ("スタートを酒田駅にして", "ja"), ("Start from Yuza Station instead", "en")],
)
async def test_changing_the_departure_place_changes_the_origin_and_not_the_areas(text, lang):
    shown, weather = base_plan(lang)
    out = await chat_plan(text, shown, weather, lang)
    assert out.plan_state.origin.ref != shown.plan_state.origin.ref
    assert (
        "エリアだけ" not in (out.change_note or "")
        and out.plan_state.conditions.areas == shown.plan_state.conditions.areas
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["鉾立の駐車場から出発したい", "象潟口の5合目から出発にして"])
async def test_a_trailhead_closed_in_winter_is_explained_not_read_as_a_time(text):
    shown, weather = base_plan()
    out = await chat_plan(text, shown, weather)
    assert "冬期閉鎖" in out.change_note and "時刻" not in out.change_note
    assert out.plan_state.origin.ref == shown.plan_state.origin.ref and [s.activity_id for s in out.slots] == [
        s.activity_id for s in shown.slots
    ]


# 変えなかったターンの edit_result は前のターンの記録を引き継がない・「終わりを3時に」は終了時刻


def _applied_record(reply="出発を10:00にしました。"):
    return {"status": "applied", "applied": ["set_start"], "not_applied": [], "reply": reply, "changed": True}


def test_a_copy_of_the_shown_plan_with_a_new_note_does_not_keep_the_old_edit_result():
    from app.usecases.planning.run.run_plan_day import _drop_stale_edit_result

    shown, _ = base_plan()
    shown.edit_result = _applied_record()
    refused = shown.model_copy(deep=True)
    refused.change_note = "指定の時間と条件では体験を組めません。表示中のプランのまま、「このままで」を選べます。"
    _drop_stale_edit_result(shown, refused)
    assert refused.edit_result == {
        "status": "unchanged",
        "applied": [],
        "not_applied": [],
        "reply": refused.change_note,
        "changed": False,
    }


def test_a_fresh_edit_result_or_the_same_reply_is_left_alone():
    from app.usecases.planning.run.run_plan_day import _drop_stale_edit_result

    shown, _ = base_plan()
    shown.edit_result = _applied_record()
    fresh = shown.model_copy(deep=True)
    fresh.edit_result = _applied_record("出発を11:00にしました。")
    _drop_stale_edit_result(shown, fresh)
    assert fresh.edit_result["reply"] == "出発を11:00にしました。"
    same = shown.model_copy(deep=True)
    same.change_note = shown.edit_result["reply"]
    _drop_stale_edit_result(shown, same)
    assert same.edit_result == shown.edit_result


@pytest.mark.parametrize(
    "text,expected",
    [
        ("終わりを3時にしたい", (None, 900)),
        ("終わりを15時にして", (None, 900)),
        ("帰りは4時", (None, 960)),
        ("終了時刻を午後3時に", (None, 900)),
        ("帰りは夕方5時", (None, 1020)),
        ("出発は9時、帰りは4時", (540, 960)),
        ("出発を8時にして", (480, None)),
    ],
)
def test_a_time_named_after_an_end_word_is_the_end_time(text, expected):
    from app.usecases.planning.core.dates import parse_time_text, sun_times

    assert parse_time_text(text, sun_times(date(2026, 12, 26))) == expected


@pytest.mark.asyncio
async def test_asking_to_end_at_three_sets_the_end_not_the_departure():
    shown, weather = base_plan()
    out = await run_plan_day(PlanDayArgs(end_text="3時"), turn_of(shown, weather, "終わりを3時にしたい"))
    assert out.status == "ok" and out.plan_state.conditions.end_time.value == 15 * 60
    assert out.plan_state.conditions.start_time.value == shown.plan_state.conditions.start_time.value


# 「やっぱり戻して」


@pytest.mark.parametrize(
    "text", ["やっぱり戻して", "やっぱり元に戻して", "あ、やっぱり戻したい", "Actually, put it back", "Sorry, go back"]
)
def test_a_bare_put_it_back_with_a_leading_filler_is_still_the_bare_request(text):
    from app.usecases.planning.read.edit_undo import undo_request

    shown, _ = base_plan()
    assert undo_request(text, shown, get_planning_data()) == "undo"
    shown.plan_state.dismissed = [Dismissed(id=next(s.activity_id for s in shown.slots if s.activity_id))]
    assert undo_request(text, shown, get_planning_data()) == "ask"


# 「このままで」・同じ条件の再指定は、新しい案のカードにしない


@pytest.mark.asyncio
async def test_keeping_the_plan_or_repeating_the_same_condition_is_an_unchanged_reply(monkeypatch):
    from app.usecases.records import plan_action

    repos, user, conv, s, shown, _ = await _undo_world(monkeypatch, [DAY_SET, LATE])
    kept = (
        await plan_action.apply_plan_action(
            repos, user, conv.id, PlanAction(kind="skip_question", key="edit"), now=NOW, settings=s
        )
    ).payload
    again = (await plan_action.apply_plan_action(repos, user, conv.id, LATE, now=NOW, settings=s)).payload
    for payload in (kept, again):
        assert payload.proposal_no == shown[1].payload.proposal_no
        assert payload.edit_result is not None and payload.edit_result["changed"] is False
    assert (
        shown[1].payload.edit_result is None or shown[1].payload.edit_result["changed"] is not False
    )  # 本物の変更は、案のカードのまま


# 枠の差分が2つ続くときの括弧


@pytest.mark.parametrize(
    "diff,lang,expected",
    [
        (
            "（午前を「A」に替えました）（午後を「B」に替えました）",
            "ja",
            "午前を「A」に替えました。午後を「B」に替えました",
        ),
        ("（午前を「遊佐町の体験（豆払き）」に替えました）", "ja", "午前を「遊佐町の体験（豆払き）」に替えました"),
        (
            "（午前を「遊佐町の体験（豆払き）」に替えました）（午後を「B」に替えました）",
            "ja",
            "午前を「遊佐町の体験（豆払き）」に替えました。午後を「B」に替えました",
        ),
        (
            '(Replaced the morning with "A") (Replaced the afternoon with "B")',
            "en",
            'Replaced the morning with "A". Replaced the afternoon with "B"',
        ),
    ],
)
def test_two_slot_differences_alone_lose_their_brackets_without_a_stray_pair(diff, lang, expected):
    from app.usecases.planning.write.change_notes import join_diff

    assert join_diff(None, diff, lang) == expected


def test_a_slot_difference_after_a_note_keeps_its_brackets():
    from app.usecases.planning.write.change_notes import join_diff

    assert (
        join_diff("出発を10:00にしました", "（午前を「A」に替えました）")
        == "出発を10:00にしました（午前を「A」に替えました）"
    )


@pytest.mark.asyncio
async def test_a_day_question_does_not_need_the_turn_to_carry_a_clock():
    """ツールの経路は turn.now が空（組み直しの段が今を決める）。過ぎた日の聞き返しがそれで落ちない。"""
    shown, weather = base_plan()
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown.model_copy(deep=True),
        user_text="1日にして",
        now=None,
        weather=weather,
        lang="ja",
    )
    out = await run_plan_day(PlanDayArgs(date_text="1日"), turn)
    assert out.status == "ok"


@pytest.mark.asyncio
async def test_a_day_without_a_month_in_a_summer_plan_stays_in_that_month():
    steps, weather, _ = await _summer_snapshots([])
    out = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(
            plan_state=steps[0].plan_state,
            plan_payload=steps[0].model_copy(deep=True),
            user_text="21日にして",
            now=NOW,
            weather=weather,
            lang="ja",
        ),
    )
    assert out.status == "ok" and out.date == date(2027, 7, 21)


@pytest.mark.asyncio
async def test_the_undone_change_in_the_reply_has_no_nested_unchanged_remark(monkeypatch):
    repos, user, conv, s, shown, _ = await _undo_world(
        monkeypatch, [DAY_SET, PlanAction(kind="set_condition", key="party_size", value=3)]
    )
    note = shown[1].payload.change_note or ""
    _, text, _ = await _undo(repos, user, conv, s)
    undone = text.split("を取り消しました")[0]
    assert "人数" in undone and undone.count("（") == 1, (note, text)
