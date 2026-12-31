"""最初のプランの聞き取り・各言語の発話・保存・論理的な取り消し"""

import asyncio
import re
from datetime import date, datetime

import pytest
from pydantic import ValidationError

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import Interest, PlanAction, PlanState
from app.usecases.accounts import accounts
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.answer_text import pending_question_text, plan_answer_text
from app.usecases.records import conversations, plan_action, snapshot_store, turn_prep
from tests.support.planning_fakes import fair, rain, state

NOW = datetime(2026, 10, 25, 8, tzinfo=JST)
DAY = date(2026, 10, 26)
D = get_planning_data()
JA = re.compile(r"[ぁ-ヺ一-龯]")


def call(st, action=None, lang="ja", weather=None):
    return plan(st, NOW, weather or fair(DAY), action, data=D, lang=lang)


def intake(day=DAY, **kwargs):
    st = state(day, **kwargs)
    st.intake = True
    st.asked = ["values"]  # 答え済みの値。これらのテストは条件の聞き取りだけを切り出す
    return st


def test_order_and_skips():
    p = call(intake(None))
    assert p.status == "need_date" and not p.can_undo
    p = call(p.plan_state, PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()))
    assert p.status == "need_time" and re.fullmatch(r"\d\d:\d\d", p.sunset)
    p = call(p.plan_state, PlanAction(kind="skip_question", key="start_time"))
    for key, index in [("party", 1), ("has_car", 0), ("effort", -1), ("interest", -1)]:
        assert p.status == "need_question" and p.question.key == key
        assert not p.slots and not p.assumptions and not p.notes and not p.chips
        p = call(p.plan_state, p.question.options[index].action)
    assert p.status == "ok" and p.question is None


def test_already_given_and_experience_skip_interest():
    st = intake(party_size=2, has_car=True, start_time=600)
    st.interests["water"] = Interest(mean=2, n=1)
    p = call(st)
    assert p.question.key == "effort"
    p = call(p.plan_state, p.question.options[-1].action)
    assert p.status == "ok"
    st.interests = {}
    st.asked = ["values", "experience"]
    p = call(st)
    assert call(p.plan_state, p.question.options[-1].action).status == "ok"


def test_children_then_youngest_weakest_member():
    st = intake(start_time=600)
    p = call(st)
    p = call(p.plan_state, p.question.options[3].action)
    assert p.question.key == "youngest"
    p = call(p.plan_state, p.question.options[0].action)
    assert p.question.key == "party_size"
    p = call(p.plan_state, p.question.options[1].action)
    assert p.question.key == "has_car"
    p = call(p.plan_state, p.question.options[0].action)
    assert p.question.key == "interest"  # 推定した easy は聞かない


def test_skip_action_changes_only_tracking():
    st = intake()
    p = call(st, PlanAction(kind="skip_question", key="start_time"))
    assert p.plan_state.conditions == st.conditions
    assert p.plan_state.prompted_time and "start_time" in p.plan_state.asked
    assert p.change_note is None
    assert PlanAction(kind="skip_question", key="effort").storage_fields() == {"kind": "skip_question", "key": "effort"}
    with pytest.raises(ValidationError):
        PlanAction(kind="skip_question", key="bad")


def test_legacy_unchanged_and_intake_has_no_ok_question():
    p = call(state(DAY, start_time=600))
    assert p.status == "ok" and p.question.key == "party"
    st = intake(start_time=600)
    st.asked = ["values", "party", "has_car", "effort", "interest"]
    assert call(st).question is None


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_answers_and_forecast_ack(lang):
    p = call(intake(None), PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()), lang, rain(DAY))
    text = plan_answer_text(p, lang=lang)
    assert ("10月26日（月）" if lang == "ja" else "Mon, Oct 26") in text
    assert ("降水確率80%" if lang == "ja" else "80%") in text
    assert ("何時ごろ出発して" if lang == "ja" else "What time would") in text
    assert not any(x in text for x in ("にしました", "変わりませんでした"))
    assert pending_question_text(p, lang) == text
    p = call(p.plan_state, PlanAction(kind="skip_question", key="start_time"), lang)
    for key, index in [
        ("party", 3),
        ("youngest", 1),
        ("party_size", 1),
        ("has_car", 0),
        ("effort", -1),
        ("interest", -1),
    ]:
        assert p.question.key == key
        assert all(o.answer for o in p.question.options)
        if lang == "en":
            assert not JA.search(p.question.text)
            assert all(not JA.search(o.answer) for o in p.question.options)
        p = call(p.plan_state, p.question.options[index].action, lang)
    assert p.status == "ok" and not p.question


def test_future_time_and_today_day_over():
    assert call(intake(date(2026, 11, 20))).status == "need_time"
    st = intake(NOW.date())
    late = NOW.replace(hour=20)
    assert plan(st, late, None, data=D).status == "day_over"


def test_chat_typed_conditions_and_first_reply():
    async def run():
        shown = call(intake(start_time=600))
        turn = PlanTurn(
            plan_state=shown.plan_state,
            plan_payload=shown,
            user_text="大人2人で車で滝を見たい",
            now=NOW,
            weather=fair(DAY),
        )
        p = await run_plan_day(PlanDayArgs(), turn)
        assert p.question.key == "effort"
        assert "大人2人" in p.question.text
        assert p.change_note is None

    asyncio.run(run())


def test_events_and_undo_past_questions(monkeypatch):
    async def build(st, action=None, **kwargs):
        return call(st, action)

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def run():
        repos = MemoryRepos()
        user, _ = await accounts.register(repos, "intake", "ja", NOW)
        conv = await repos.create_conversation(user.id, "test")
        p = call(intake(None))
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        assert not p.can_undo
        for action in [
            PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()),
            PlanAction(kind="skip_question", key="start_time"),
        ]:
            result = await plan_action.apply_plan_action(repos, user, conv.id, action, NOW, answer="答え")
            p = result.payload
            assert not p.can_undo
        while p.status != "ok":
            option = (
                p.question.options[-1]
                if p.question.key in ("effort", "interest")
                else p.question.options[1 if p.question.key == "party" else 0]
            )
            result = await plan_action.apply_plan_action(repos, user, conv.id, option.action, NOW, answer=option.answer)
            p = result.payload
        assert not p.can_undo and result.reply_message
        first_id = result.snapshot.id
        assert await snapshot_store.previous_state(repos, conv.id) is None
        # 完成した2つのプランの間の質問の行は、取り消しの対象にならない
        q = call(intake(None))
        await snapshot_store.save_snapshot(repos, user.id, conv.id, q, "chat", None, None)
        later = p.plan_state.model_copy(deep=True)
        later.conditions.start_time.value, later.conditions.start_time.status = (
            600,
            "confirmed",
        )  # 同じプランの一巡は取り消しの1手にならないので、出発を変えた別のプラン
        p2 = call(later)
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p2, "chat", None, None)
        assert p2.can_undo
        assert (await snapshot_store.previous_state(repos, conv.id))[1] == first_id
        result = await plan_action.apply_plan_action(repos, user, conv.id, PlanAction(kind="undo"), NOW)
        assert result.payload.status == "ok" and not result.payload.can_undo
        events = [(e.kind, e.data) for e in repos._events]
        asked = [d["key"] for k, d in events if k == "question_asked"]
        assert len(asked) == len(set(asked)) and "party" in asked
        assert any(k == "question_answered" and d["via"] == "skip" for k, d in events)
        assert any(k == "question_answered" and d["via"] == "tap" for k, d in events)

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_focus_duration_once_and_experience_answers(lang):
    from app.usecases.planning.apply.preferences import apply_action
    from app.usecases.planning.write.experience import decide

    st = intake(None)
    st.interests = {"water": Interest(mean=2, n=1)}
    q = decide(st, NOW, None, D, lang, area=None, place_label=None).question
    assert all(o.answer for o in q.options)
    if lang == "en":
        assert all(not JA.search(o.answer) for o in q.options)
    aid = next(a.id for a in D.activities.values() if a.title == "元滝伏流水 散策")
    p = call(st, PlanAction(kind="set_condition", key="focus", value=aid), lang)
    assert ("元滝伏流水" if lang == "ja" else D.activities[aid].title_en + " it is.") in p.notes[0]
    p = call(p.plan_state, PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()), lang)
    assert ("予報" if lang == "ja" else "forecast") in p.notes[0]
    assert "focus_duration" not in p.plan_state.asked
    p = call(
        p.plan_state,
        PlanAction(
            kind="set_conditions", items=[{"key": "start_time", "value": 540}, {"key": "end_time", "value": 1008}]
        ),
        lang,
    )
    assert ("1時間" if lang == "ja" else "1 h") in p.question.text
    assert "focus_duration" in p.plan_state.asked
    p = call(p.plan_state, p.question.options[1].action, lang)
    assert ("1時間" if lang == "ja" else "1 h") not in p.question.text


def test_production_flag_and_legacy_conversation():
    async def run():
        for enabled in (False, True):
            turn = PlanTurn(user_text="明日、滝を見たい", now=NOW, weather=fair(DAY), intake_questions=enabled)
            p = await run_plan_day(PlanDayArgs(), turn, Settings(intake_questions=enabled))
            assert p.plan_state.intake is enabled
        shown = call(state(DAY, start_time=600))
        turn = PlanTurn(
            plan_state=shown.plan_state,
            plan_payload=shown,
            user_text="車で行きます",
            now=NOW,
            weather=fair(DAY),
            intake_questions=True,
        )
        assert not (await run_plan_day(PlanDayArgs(), turn)).plan_state.intake

    asyncio.run(run())


def test_typed_reply_skips_question_and_persists_question_message():
    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("typed", "User", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        shown = call(intake(start_time=600))
        await snapshot_store.save_snapshot(repos, user.id, conv.id, shown, "chat", None, None)
        prep = await turn_prep.prepare_turn(repos, user, conv.id, "車で行きます", NOW)
        assert prep.question_message == shown.question.text
        turn = PlanTurn(
            plan_state=prep.plan_state,
            plan_payload=prep.plan_payload,
            user_text="車で行きます",
            now=NOW,
            weather=fair(DAY),
        )
        p = await run_plan_day(PlanDayArgs(), turn)
        assert p.question.key == "effort" and p.plan_state.conditions.party_size.status == "default"
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        assert any(e.kind == "question_answered" and e.data == {"key": "party", "via": "text"} for e in repos._events)
        rows = await repos.list_messages(conv.id)
        assert rows[-2].meta["kind"] == "plan_question"
        assert rows[-1].role == "user"

    asyncio.run(run())


def test_undo_of_undo_ignores_interleaved_questions():
    from types import SimpleNamespace

    def row(id, status="ok", trigger="chat", undo_of=None):
        return SimpleNamespace(id=id, payload={"status": status}, trigger=trigger, undo_of=undo_of)

    rows = [row(1, "need_date"), row(2), row(3, "need_time"), row(4), row(5), row(6, trigger="undo", undo_of=5)]
    assert snapshot_store._previous_index(rows, 5) == 1
    rows.append(row(7, trigger="undo", undo_of=6))
    assert snapshot_store._previous_index(rows, 6) is None


def test_unanswered_question_advances_even_for_question_wording():
    async def run():
        shown = call(intake(start_time=600))
        turn = PlanTurn(
            plan_state=shown.plan_state,
            plan_payload=shown,
            user_text="どれでもよいですか？",
            now=NOW,
            weather=fair(DAY),
        )
        p = await run_plan_day(PlanDayArgs(), turn)
        assert p.question.key == "has_car"
        assert p.plan_state.conditions.party_size.status == "default"
        assert not p.notes

    asyncio.run(run())


def test_typed_adult_party_does_not_ask_child_age():
    async def run():
        shown = call(intake(start_time=600))
        turn = PlanTurn(
            plan_state=shown.plan_state, plan_payload=shown, user_text="大人2人です", now=NOW, weather=fair(DAY)
        )
        p = await run_plan_day(PlanDayArgs(party_size={"value": 2, "evidence": "大人2人"}), turn)
        assert p.question.key == "has_car"

    asyncio.run(run())


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("first_ok", [False, True])
def test_change_note_suppression_only_for_first_intake_plan(enabled, first_ok):
    st = state(DAY, start_time=600)
    st.intake = enabled
    st.asked = ["values", "party", "has_car", "effort", "interest"]
    p = call(st)
    assert p.status == "ok"
    p.change_note = "出発を9:00にしました"
    text = plan_answer_text(p, first_ok=first_ok)
    assert (p.change_note in text) is not (enabled and first_ok)


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize(
    "raw,ja,en,pop",
    [
        ("晴れ所により昼前まで霧", "晴れ", "Clear skies", 60),
        ("くもり昼過ぎから晴れ", "くもり", "Cloudy skies", None),
        ("雨昼過ぎから晴れ", "雨", "Rain", 60),
        ("雪所によりふぶく", "雪", "Snow", 60),
    ],
)
def test_forecast_touch_uses_only_leading_category(lang, raw, ja, en, pop):
    weather = fair(DAY)
    for forecasts in weather.forecasts.values():
        for fc in forecasts:
            fc.weather_text, fc.pop = raw, pop
    p = call(intake(None), PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()), lang, weather)
    probability = ("（降水確率60%）" if lang == "ja" else " (60% chance)") if ja in ("雨", "雪") else ""
    expected = (
        f"その日は{ja}の予報{probability}です。"
        if lang == "ja"
        else f"{en} are forecast that day."
        if ja in ("晴れ", "くもり")
        else f"{en} is forecast that day{probability}."
    )
    assert expected in p.notes[0]
    assert raw not in p.notes[0]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_entire_chosen_experience_intake_language_and_punctuation(lang):
    aid = next(a.id for a in D.activities.values() if a.title == "元滝伏流水 散策")
    p = call(intake(None), PlanAction(kind="set_condition", key="focus", value=aid), lang)
    for action in [
        PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()),
        PlanAction(
            kind="set_conditions", items=[{"key": "start_time", "value": 540}, {"key": "end_time", "value": 900}]
        ),
    ]:
        text = pending_question_text(p, lang)
        assert text.endswith(("。", "？") if lang == "ja" else (".", "?"))
        if lang == "en":
            assert not JA.search(text)
        p = call(p.plan_state, action, lang)
    if lang == "en":
        assert D.activities[aid].title_en + " takes about " in p.question.text
        assert "This experience" not in p.question.text
    while p.status != "ok":
        text = pending_question_text(p, lang)
        assert text.endswith(("。", "？") if lang == "ja" else (".", "?"))
        if lang == "en":
            assert not JA.search(text)
        p = call(p.plan_state, p.question.options[-1].action, lang)
    text = plan_answer_text(p, lang=lang)
    if lang == "en":
        assert not JA.search(text)
        assert "from 9:00" in text and "09:00" not in text
        assert ", built around the experience you chose" in text


@pytest.mark.parametrize(
    "text,expected",
    [
        ("もっとゆっくりしたい", "easy"),
        ("のんびり歩きたい", "easy"),
        ("ゆっくり回りたい", "easy"),
        ("ゆっくり過ごしたい", "easy"),
        ("ゆっくりめ", "easy"),
        ("のんびりしたい", "easy"),
        ("のんびり過ごしたい", "easy"),
        ("楽に回りたい", "easy"),
        ("らくに歩きたい", "easy"),
        ("無理なく歩きたい", "easy"),
        ("疲れないコースで", "easy"),
        ("しっかり歩きたい", "hard"),
        ("がっつり歩きたい", "hard"),
        ("きつくてもいい", "hard"),
        ("take it easy", "easy"),
        ("slower pace", "easy"),
        ("more relaxed", "easy"),
        ("less walking", "easy"),
        ("easier", "easy"),
        ("more hiking", "hard"),
        ("harder", "hard"),
        ("challenging", "hard"),
        ("ゆっくり休める温泉", None),
        ("ゆっくりしたいわけではない", None),
        ("ゆっくりしたいですか？", None),
        ("I do not want a slower pace", None),
        ("Can we take it easy?", None),
    ],
)
def test_explicit_pace_cues_without_model_effort(text, expected):
    from app.usecases.planning.apply.apply_args import apply_args

    st = state(DAY, effort="normal")
    result = apply_args(PlanDayArgs(), st, text, DAY, D)
    assert result.state.conditions.effort.value == (expected or "normal")
    assert result.state.conditions.effort.status == "confirmed"
    assert st.conditions.effort.value == "normal"


def test_model_effort_takes_precedence_over_pace_cue():
    from app.usecases.planning.apply.apply_args import apply_args

    args = PlanDayArgs(effort={"value": "hard", "evidence": "しっかり歩きたい"})
    result = apply_args(args, state(DAY), "ゆっくりしたいけどしっかり歩きたい", DAY, D)
    assert result.state.conditions.effort.value == "hard"


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_completed_intake_date_changes_follow_legacy(lang):
    st = intake(date(2026, 10, 28))
    st.asked = ["values", "party", "has_car", "effort", "interest"]
    st.prompted_time = True
    original = st.model_copy(deep=True)
    p = call(st, lang=lang)
    assert p.status == "ok" and "intake_done" in p.plan_state.asked
    assert st == original  # 完成は返したコピーに属する
    action = PlanAction(kind="set_condition", key="visit_date", value="2026-10-30")
    changed = call(p.plan_state, action, lang)
    legacy = p.plan_state.model_copy(deep=True)
    legacy.intake = False
    expected = call(legacy, action, lang)
    assert changed.status == expected.status == "ok"
    assert changed.change_note == expected.change_note and changed.change_note
    assert changed.question is None

    async def run():
        turn = PlanTurn(
            plan_state=p.plan_state,
            plan_payload=p,
            user_text="やっぱり今度の金曜にする" if lang == "ja" else "Actually, let's make it next Saturday",
            now=NOW,
            weather=fair(DAY),
            lang=lang,
        )
        result = await run_plan_day(PlanDayArgs(date_text="今度の金曜" if lang == "ja" else "next Saturday"), turn)
        assert result.status == "ok" and result.change_note and result.question is None

    asyncio.run(run())
    past = call(p.plan_state, PlanAction(kind="set_condition", key="visit_date", value="2025-10-01"), lang)
    assert past.status == "need_date" and past.change_note


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_intake_past_date_and_repeated_unparsed_time(lang):
    p = call(intake(date(2025, 10, 1)), lang=lang)
    assert ("過ぎた日付" if lang == "ja" else "date has passed") in plan_answer_text(p, lang=lang)

    async def run():
        shown = call(intake(), lang=lang)
        for _ in range(2):
            turn = PlanTurn(
                plan_state=shown.plan_state, plan_payload=shown, user_text="2", now=NOW, weather=fair(DAY), lang=lang
            )
            shown = await run_plan_day(PlanDayArgs(), turn)
            assert shown.status == "need_time" and shown.time_chips
            assert shown.plan_state.conditions.start_time.value is None
            assert ("読み取れ" if lang == "ja" else "couldn't read") in plan_answer_text(shown, lang=lang)

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_intake_warning_and_period_survive_composition(lang):
    async def run():
        shown = call(intake(None), lang=lang)
        for _ in range(2):
            turn = PlanTurn(
                plan_state=shown.plan_state,
                plan_payload=shown,
                user_text="2泊3日で回りたい" if lang == "ja" else "Please plan 2 days overnight",
                now=NOW,
                weather=fair(DAY),
                lang=lang,
            )
            shown = await run_plan_day(PlanDayArgs(), turn)
            text = plan_answer_text(shown, lang=lang)
            assert ("日帰り" if lang == "ja" else "day trip") in text
            assert text.endswith(("。", "？") if lang == "ja" else (".", "?"))
        from app.schemas.plan import PlanPayload
        from app.usecases.planning.read.date_proposals import apply_period_chips

        st = intake(None)
        st.asked = ["values", "experience"]
        experience = PlanPayload(status="need_experience", plan_state=st, notes=[""])
        probe = call(st, lang=lang)
        from app.usecases.i18n import t

        probe.notes = [t("note.need_date", lang)]
        apply_period_chips(probe, "来月上旬に行きたい", None, NOW.date(), lang)
        experience.notes, experience.date_chips = probe.notes, probe.date_chips
        turn = PlanTurn(
            plan_state=st,
            plan_payload=experience,
            user_text="おまかせ" if lang == "ja" else "Any is fine",
            now=NOW,
            weather=fair(DAY),
            lang=lang,
        )
        result = await run_plan_day(PlanDayArgs(), turn)
        assert result.status == "need_date"
        assert probe.notes[0] in plan_answer_text(result, lang=lang)
        assert result.date_chips == probe.date_chips

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_cloudy_forecast_is_not_called_rain(lang):
    """予報文が「くもり」なら、雨の日として組む（降水確率が高い）ときも「雨の予報」と言わない。降水確率を添える。"""
    weather = rain(DAY)
    for forecasts in weather.forecasts.values():
        for fc in forecasts:
            fc.weather_code, fc.weather_text, fc.pop = "200", "くもり", 70
    p = call(intake(None), PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()), lang, weather)
    assert (
        "その日はくもりの予報（降水確率70%）です。"
        if lang == "ja"
        else "Cloudy skies are forecast that day (70% chance)."
    ) in p.notes[0]
    assert "雨の予報" not in p.notes[0] and "Rain is forecast" not in p.notes[0]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_rain_judgement_spacing_and_clock_style(lang):
    weather = rain(DAY)
    for forecasts in weather.forecasts.values():
        for fc in forecasts:
            fc.weather_code, fc.weather_text, fc.pop = "200", "くもり時々雨", 70
    p = call(intake(None), PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()), lang, weather)
    # 予報文（くもり時々雨）を省かずに言い、降水確率を添える（先頭の「くもり」だけだと、あとの雨の日版の文と食い違う）
    assert (
        "その日はくもり時々雨の予報（降水確率70%）です。"
        if lang == "ja"
        else "Cloudy skies with occasional rain are forecast that day (70% chance)."
    ) in p.notes[0]
    st = p.plan_state.model_copy(deep=True)
    st.asked += ["party", "has_car", "effort", "interest"]
    assert call(st, lang=lang, weather=weather).mode == "rain"
    st = intake(None)
    p = call(st, PlanAction(kind="chip", chip_id="omakase"), lang)
    text = plan_answer_text(p, lang=lang)
    assert ("  " not in text) and (lang == "en" or " " not in text)
    p = call(intake(), PlanAction(kind="set_condition", key="start_time", value=840), lang)
    if lang == "en":
        from app.usecases.planning.core.dates import hm

        assert f"From {hm(840)}" in p.question.text
        assert "From 09:" not in p.question.text


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_cloudy_rain_plan_does_not_say_rain_is_forecast(lang):
    """予報文が「くもり」で降水確率が高いだけの日を雨の日版で組んだとき、答え・考え・判断の文も「雨の予報」と言わない。"""
    from app.usecases.answers.thought import plan_thought

    weather = rain(DAY)
    for forecasts in weather.forecasts.values():
        for fc in forecasts:
            fc.weather_code, fc.weather_text, fc.pop = "200", "くもり", 70
    p = call(intake(None), PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()), lang, weather)
    st = p.plan_state.model_copy(deep=True)
    st.asked += ["party", "has_car", "effort", "interest"]
    p = call(st, lang=lang, weather=weather)
    assert p.mode == "rain"
    text = (
        plan_answer_text(p, lang=lang)
        + " ".join(p.notes)
        + " ".join(d.text for d in p.decisions)
        + str(plan_thought(p, None, [], get_planning_data(), lang))
    )
    assert "雨の予報" not in text and "rain is forecast" not in text.lower()
    assert ("雨になりそう" if lang == "ja" else "Rain looks likely") in text


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_snow_plan_says_snow_not_rain(lang):
    from app.usecases.answers.thought import plan_thought

    weather = rain(DAY)
    for forecasts in weather.forecasts.values():
        for fc in forecasts:
            fc.weather_code, fc.weather_text, fc.pop = "400", "雪", 80
    p = call(intake(None), PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()), lang, weather)
    st = p.plan_state.model_copy(deep=True)
    st.asked += ["party", "has_car", "effort", "interest"]
    p = call(st, lang=lang, weather=weather)
    assert p.mode == "rain"
    text = (
        plan_answer_text(p, lang=lang)
        + " ".join(d.text for d in p.decisions)
        + str(plan_thought(p, None, [], get_planning_data(), lang))
    )
    assert (
        "雨の予報" if lang == "ja" else "rain is forecast"
    ) not in text.lower()  # 外した体験の理由（定型）も雪と言う
    assert ("雪の予報なので" if lang == "ja" else "Snow is forecast, so") in text


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize(
    "raw,ja,en",
    [
        ("くもり時々雨", "くもり時々雨", "Cloudy skies with occasional rain are forecast"),
        ("晴れ一時雨", "晴れ一時雨", "Clear skies with brief rain are forecast"),
        ("くもり後雪", "くもり後雪", "Cloudy skies turning to snow are forecast"),
    ],
)
def test_forecast_touch_keeps_the_rain_clause(lang, raw, ja, en):
    weather = fair(DAY)
    for forecasts in weather.forecasts.values():
        for fc in forecasts:
            fc.weather_text, fc.pop = raw, 60
    p = call(intake(None), PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()), lang, weather)
    assert (f"その日は{ja}の予報（降水確率60%）です。" if lang == "ja" else f"{en} that day (60% chance).") in p.notes[
        0
    ]
