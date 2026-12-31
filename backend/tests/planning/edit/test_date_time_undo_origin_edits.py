"""プランの粗の修正の回帰：日付・時刻・戻す・取り消し・出発地"""

from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanState
from app.usecases.i18n import t as tr
from app.usecases.planning.core.dates import parse_time_text, sun_times
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.edit_undo import revert_fields
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.planning_fakes import fair, unknown
from tests.support.shown_plan_support import JST, NOW, base_plan, chat_plan, turn_of

TODAY = date(2026, 12, 18)
SUN = sun_times(date(2026, 12, 20))


async def _first(text, lang="ja", **args):
    """最初の発話（プランなし）。LLM が何も読み取らなかったとして、発話の規則の読みだけで組む。"""
    turn = PlanTurn(
        plan_state=PlanState(),
        plan_payload=None,
        user_text=text,
        now=NOW,
        weather=fair(date(2026, 12, 26), now=NOW),
        lang=lang,
    )
    return await run_plan_day(PlanDayArgs(**args), turn)


# 時間帯の指定「午前中だけ」


@pytest.mark.parametrize(
    "text",
    [
        "午前中だけ",
        "午前だけにして",
        "土曜日の午前中だけ、道の駅象潟から",
        "午前中のみで",
        "午前のみ",
        "12月20日 午前中だけ 2人 車 のんびり",
        "Mt. Chokai Sunday 12/20 morning only, 1 adult, car",
        "morning only",
        "Make it morning only",
        "only the morning please",
        "just the morning",
        "in the morning only",
    ],
)
def test_morning_only_is_nine_to_one(text):
    assert parse_time_text(text, SUN) == (540, 780)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("午後だけ", (780, None)),
        ("10時から13時まで", (600, 780)),
        ("午前中に出発", (540, None)),
        ("朝から", (540, None)),
        ("10時から午前中だけ", (600, 780)),
        ("午前中だけ、14時までに帰る", (540, 840)),
        ("in the morning", (540, None)),
    ],
)
def test_the_other_time_bands_keep_their_reading(text, expected):
    assert parse_time_text(text, SUN) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("土曜日の午前中だけ、道の駅象潟から。夫婦で車", "ja"),
        ("12月20日 午前中だけ 2人 車 のんびり", "ja"),
        ("Mt. Chokai Sunday 12/20 morning only, 1 adult, car", "en"),
    ],
)
async def test_morning_only_in_the_first_message_ends_at_one(text, lang):
    out = await _first(text, lang)
    c = out.plan_state.conditions
    assert (c.start_time.value, c.end_time.value) == (540, 780)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang,args",
    [
        ("午前中だけにして", "ja", {}),
        ("午前中だけにして", "ja", {"start_text": "午前中だけ"}),
        ("morning only", "en", {}),
        ("Make it morning only", "en", {"end_text": "morning only"}),
    ],
)
async def test_morning_only_after_the_plan_ends_at_one(text, lang, args):
    shown, weather = base_plan(lang)
    out = await run_plan_day(PlanDayArgs(**args), turn_of(shown, weather, text, lang))
    c = out.plan_state.conditions
    assert (c.start_time.value, c.end_time.value) == (540, 780) and out.return_leg.time <= "13:00"
    assert "already" not in (out.change_note or "") and "すでに" not in (out.change_note or "")


# 終了時刻の変更


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang,end",
    [
        ("終わりを16時にして", "ja", 960),
        ("終わりを14時にして", "ja", 840),
        ("終了を15時にして", "ja", 900),
        ("9時から14時にして", "ja", 840),
        ("End at 3 pm", "en", 900),
        ("9am to 2pm", "en", 840),
    ],
)
async def test_an_end_time_change_is_applied_and_said(text, lang, end):
    shown, weather = base_plan(lang)
    out = await run_plan_day(PlanDayArgs(), turn_of(shown, weather, text, lang))
    assert out.plan_state.conditions.end_time.value == end
    assert out.change_note and "そのまま" not in out.change_note.split("。")[0] and "unchanged" not in out.change_note


@pytest.mark.asyncio
async def test_a_range_that_changes_only_the_end_is_not_answered_with_the_unchanged_start():
    shown, weather = base_plan()
    out = await run_plan_day(PlanDayArgs(), turn_of(shown, weather, "9時から14時にして"))
    assert "出発はすでに" not in (out.change_note or "") and out.return_leg.time <= "14:00"


# 月を言わない日付が最初の日付


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang,day",
    [
        ("日帰りで鳥海山へ行きたいです。21日に大人2人、車で", "ja", date(2026, 12, 21)),
        ("22日に行きたい", "ja", date(2026, 12, 22)),
        ("A day trip on the 22nd please", "en", date(2026, 12, 22)),
        ("Hi, I want to go on the 21st", "en", date(2026, 12, 21)),
        ("Make it 21st", "en", date(2026, 12, 21)),
        ("18日に行きたい", "ja", date(2026, 12, 18)),
    ],
)
async def test_a_day_without_a_month_is_that_day_of_this_month_when_no_date_is_set(text, lang, day):
    out = await _first(text, lang)
    assert out.plan_state.conditions.visit_date.value == day


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang,expect",
    [("10日に行きたい", "ja", "来月の1月10日"), ("Hi, I want to go on the 10th", "en", "next month's")],
)
async def test_a_past_day_without_a_month_asks_for_next_month_when_no_date_is_set(text, lang, expect):
    out = await _first(text, lang)
    assert out.status == "need_date" and out.plan_state.conditions.visit_date.value is None
    assert out.question is not None and out.question.key == "visit_date"
    pick = next(o for o in out.question.options if o.action.kind == "set_condition")
    assert pick.action.value == "2027-01-10"
    assert expect in " ".join([out.question.text, *out.notes, out.change_note or ""])


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["3日間で回りたい", "1日で回れますか", "もう1日組んでほしい", "1日券はありますか"])
async def test_durations_are_not_a_day_of_the_month_when_no_date_is_set(text):
    out = await _first(text)
    assert out.plan_state.conditions.visit_date.value is None


# 泊まり


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("2泊3日にしたい", "ja"),
        ("1泊2日で行きたい", "ja"),
        ("二泊三日で", "ja"),
        ("3泊4日がいい", "ja"),
        ("泊まりで行きたい", "ja"),
        ("2 nights please", "en"),
        ("We want 3 nights", "en"),
    ],
)
async def test_a_stay_is_declined_and_its_numbers_are_not_a_date(text, lang):
    out = await _first(text, lang)
    assert out.plan_state.conditions.visit_date.value is None
    assert tr("answer.day_trip_only", lang) in out.notes and not any(
        "過ぎて" in n or "passed" in n for n in [*out.notes, out.change_note or ""]
    )


async def _route(shown, weather, text, lang):
    """コードだけで返す経路（LLM なし）：返した文と、プランを返したか。返さなければ (None, False)。"""
    from app.core.settings import Settings
    from app.usecases.chat_turn.context import TurnContext
    from app.usecases.chat_turn.entry import route_turn

    turn = turn_of(shown, weather, text, lang)
    ctx = TurnContext(
        messages=[{"role": "user", "content": text}], settings=Settings(intent_llm_enabled=False), turn=turn
    )
    events = [e async for e in route_turn(ctx)]
    said = "".join(
        e["data"].text if hasattr(e["data"], "text") else e["data"].get("text", "")
        for e in events
        if e["event"] == "token"
    )
    return (said if ctx.answered else None), any(e["event"] == "plan" for e in events), events


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("2泊3日にしたい", "ja"),
        ("1泊2日で行きたい", "ja"),
        ("泊まりで行きたい", "ja"),
        ("二泊三日で", "ja"),
        ("2 nights please", "en"),
        ("We want to stay 3 nights", "en"),
    ],
)
async def test_a_stay_after_the_plan_is_declined_in_the_existing_words_and_the_plan_stays(text, lang):
    shown, weather = base_plan(lang)
    said, plan_sent, _ = await _route(shown, weather, text, lang)
    assert said == tr("answer.day_trip_only", lang) and not plan_sent


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang", [("2泊3日で、出発を10時にして", "ja"), ("近くに泊まれる宿は？", "ja"), ("Can I stay overnight?", "en")]
)
async def test_a_stay_mentioned_with_another_request_or_a_question_is_not_declined_by_the_fixed_reply(text, lang):
    shown, weather = base_plan(lang)
    said, _, _ = await _route(shown, weather, text, lang)
    assert said != tr("answer.day_trip_only", lang)


# 値を指して戻す


@pytest.mark.parametrize(
    "text,fields",
    [
        ("日付を元に戻して", ("visit_date",)),
        ("出発地を元に戻して", ("origin",)),
        ("やっぱり日付を元に戻して", ("visit_date",)),
        ("元の出発地に戻して", ("origin",)),
        ("出発を元に戻して", ("start_time",)),
        ("出発時間を元に戻してください", ("start_time",)),
        ("終わりを元に戻して", ("end_time",)),
        ("人数を元に戻して", ("party_size",)),
        ("時間を元に戻して", ("start_time", "end_time")),
        ("Change the date back", ("visit_date",)),
        ("Put the starting point back", ("origin",)),
        ("Revert the start time", ("start_time",)),
        ("Restore the original date", ("visit_date",)),
    ],
)
def test_a_revert_that_names_a_value_is_read(text, fields):
    assert revert_fields(text) == fields


@pytest.mark.parametrize(
    "text",
    [
        "元に戻して",
        "温泉を元に戻して",
        "日付を12月23日に変えて",
        "出発を10時にして",
        "Undo that",
        "日付はいつ？",
        "人数を3人にして",
    ],
)
def test_other_phrases_do_not_name_a_value_to_revert(text):
    assert revert_fields(text) == ()


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["やっぱり9時のままで", "出発を9時に戻して", "9時のままにして", "出発は9時のまま"])
async def test_staying_at_the_old_start_time_sets_the_start_not_the_end(text):
    shown, weather = base_plan()
    changed = await run_plan_day(PlanDayArgs(), turn_of(shown, weather, "出発を10時にして"))
    out = await run_plan_day(PlanDayArgs(), turn_of(changed, weather, text))
    assert out.plan_state.conditions.start_time.value == 540 and out.plan_state.conditions.end_time.value is None


@pytest.mark.asyncio
async def test_staying_at_the_date_keeps_the_date_and_does_not_read_the_day_as_an_hour():
    shown, weather = base_plan()
    shown.plan_state.conditions.visit_date.value = shown.date = date(2026, 12, 26)
    out = await run_plan_day(PlanDayArgs(), turn_of(shown, weather, "やっぱり26日のまま"))
    assert (
        out.date == date(2026, 12, 26)
        and out.plan_state.conditions.start_time.value == shown.plan_state.conditions.start_time.value
    )


# H3 / H2: 取り消し


async def _chat_world(texts, lang="ja"):
    """12/20 の最初の案を保存し、チャットの直し（LLM なし）を順に当てて保存する。"""
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import plan_action, turn_prep

    weather = unknown()
    data = get_planning_data()

    async def build(st, action=None, **kw):
        return plan(st, NOW, weather, action, data=data)

    plan_action.build_plan, saved = build, plan_action.build_plan
    repos = MemoryRepos()
    user = await repos.create_user("edit_owner", "Owner", lang)
    conv = await repos.create_conversation(user.id, "Trip")
    s = Settings(intake_questions=False)
    shown = [
        (
            await plan_action.apply_plan_action(
                repos,
                user,
                conv.id,
                PlanAction(kind="set_condition", key="visit_date", value="2026-12-20"),
                now=NOW,
                settings=s,
            )
        ).payload
    ]
    try:
        for text in texts:
            cur = shown[-1]
            if text == "__RM__":
                text = next(x.title for x in cur.slots if x.activity_id) + "を外して"
            prep = await turn_prep.prepare_turn(repos, user, conv.id, text, NOW)
            out = await run_plan_day(
                PlanDayArgs(),
                PlanTurn(
                    plan_state=cur.plan_state,
                    plan_payload=cur.model_copy(deep=True),
                    user_text=text,
                    now=NOW,
                    weather=weather,
                    lang=lang,
                ),
            )
            await turn_prep.record_plan(repos, prep, out, trigger="chat")
            shown.append(out)
    finally:
        pass
    return repos, user, conv, s, shown, saved


def _acts(rows_payload):
    return [(x["activity_id"], x["start"]) for x in rows_payload["slots"] if x.get("activity_id")]


async def _undo(repos, user, conv, s, text="取り消して", fields=()):
    from app.usecases.records import plan_action, turn_prep

    prep = await turn_prep.prepare_turn(repos, user, conv.id, text, NOW)
    return await plan_action.undo_in_chat(repos, prep, NOW, s, fields)


UNDO_SEQUENCES = [
    ["3月14日にして", "出発を10時にして", "__RM__"],
    ["3月14日にして", "出発を10時にして"],
    ["出発を8時にして", "12月27日にして"],
    ["出発を10時にして", "終わりを14時にして"],
    ["出発を8時にして", "出発を10時にして"],
    ["12月27日にして", "出発地を象潟駅にして"],
    ["出発を8時にして", "終わりを15時にして"],
    ["出発を8時にして", "人数を3人にして"],
    ["12月27日にして", "出発を10時にして", "終わりを14時にして"],
    ["出発を10時にして", "12月27日にして", "出発を8時にして"],
    ["出発地を酒田駅にして", "昼食を外して", "12月27日にして"],
    ["__RM__", "昼食を外して", "出発を10時にして"],
]  # 昼食を外した行程（時間を詰めない）は、状態からの組み直しでは再現できない


@pytest.mark.asyncio
@pytest.mark.parametrize("texts", UNDO_SEQUENCES, ids=lambda x: ">".join(x))
async def test_undoing_after_a_chain_of_edits_returns_the_plan_before_the_last_change(texts):
    from app.usecases.records import plan_action

    repos, user, conv, s, shown, saved = await _chat_world(texts)
    try:
        rows = await repos.list_snapshots(conv.id)
        out = await _undo(repos, user, conv, s)
        assert out is not None
        last, before = shown[-1], shown[-2]
        assert (last.date, [(x.activity_id, x.start) for x in last.slots]) != (
            before.date,
            [(x.activity_id, x.start) for x in before.slots],
        )  # 最後の直しが実際に行程を変えた列だけ
        assert [(x.activity_id, x.start) for x in out[0].slots if x.activity_id] == _acts(rows[-2].payload)
        assert out[0].date == shown[-2].date
    finally:
        plan_action.build_plan = saved


@pytest.mark.asyncio
async def test_undoing_by_naming_the_changed_value_undoes_the_last_change():
    from app.usecases.records import plan_action

    repos, user, conv, s, shown, saved = await _chat_world(["12月27日にして"])
    try:
        out = await _undo(repos, user, conv, s, "日付を元に戻して", ("visit_date",))
        assert out is not None and out[0].date == date(2026, 12, 20)
    finally:
        plan_action.build_plan = saved


@pytest.mark.asyncio
async def test_undoing_a_value_that_was_not_the_last_change_says_so_and_changes_nothing():
    from app.usecases.records import plan_action

    repos, user, conv, s, shown, saved = await _chat_world(["12月27日にして", "出発を10時にして"])
    try:
        before = len(await repos.list_snapshots(conv.id))
        with pytest.raises(plan_action.UndoFieldUnchanged) as caught:
            await _undo(repos, user, conv, s, "日付を元に戻して", ("visit_date",))
        assert "日付" in str(caught.value) and "取り消して" in str(caught.value)
        assert len(await repos.list_snapshots(conv.id)) == before
    finally:
        plan_action.build_plan = saved


@pytest.mark.asyncio
async def test_the_chat_asks_for_the_revert_with_the_named_values():
    shown, weather = base_plan()
    shown.can_undo = True
    _, _, events = await _route(shown, weather, "日付を元に戻して", "ja")
    request = next(e for e in events if e["event"] == "undo_request")
    assert request["data"] == {"fields": ["visit_date"]}


# お昼の時刻


@pytest.mark.parametrize(
    "text",
    [
        "お昼を12時にして",
        "昼食を13時にして",
        "ランチは12時半で",
        "お昼は11時半にしてほしい",
        "昼食は12時から",
        "お昼の時間を12時にして",
        "Make lunch at 12",
        "lunch at noon please",
        "Move lunch to 1 pm",
    ],
)
def test_a_lunch_time_is_not_a_start_or_end_time(text):
    assert parse_time_text(text, SUN) is None


def test_a_lunch_time_next_to_a_start_time_keeps_the_start_time():
    assert parse_time_text("お昼は12時、出発を10時にして", SUN) == (600, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [("お昼を12時にして", "ja"), ("昼食を13時にして", "ja"), ("Make lunch at 12", "en"), ("Move lunch to 1 pm", "en")],
)
async def test_a_lunch_time_request_is_answered_without_moving_the_start(text, lang):
    shown, weather = base_plan(lang)
    said, plan_sent, _ = await _route(shown, weather, text, lang)
    assert said == tr("edit.lunch_time_fixed", lang) and not plan_sent


@pytest.mark.asyncio
async def test_a_lunch_time_with_a_start_time_still_changes_the_start():
    shown, weather = base_plan()
    out = await run_plan_day(PlanDayArgs(), turn_of(shown, weather, "お昼は12時、出発を10時にして"))
    assert out.plan_state.conditions.start_time.value == 600


# 駅を出発地に


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,ref",
    [
        ("出発は遊佐駅にして", "ORG-0025"),
        ("出発地を遊佐駅にして", "ORG-0025"),
        ("遊佐駅から出発したい", "ORG-0025"),
        ("出発は酒田駅から", "ORG-0022"),
        ("出発は象潟駅にして", "ORG-0018"),
        ("出発は羽後本荘駅にして", "ORG-0023"),
    ],
)
async def test_a_registered_station_after_the_departure_word_is_the_origin(text, ref):
    shown, weather = base_plan()
    out = await run_plan_day(PlanDayArgs(), turn_of(shown, weather, text))
    assert out.plan_state.origin is not None and out.plan_state.origin.ref == ref


@pytest.mark.parametrize(
    "text,place",
    [("出発は東京駅にして", "東京駅"), ("出発は秋田駅にして", "秋田駅"), ("出発地を秋田駅にして", "秋田駅")],
)
def test_a_station_outside_the_area_is_named_without_the_departure_word(text, place):
    from app.usecases.planning.core.out_of_area import outside_origin, refusal

    got = outside_origin(text, get_planning_data())
    assert got == place and "出発は" not in refusal(got)
