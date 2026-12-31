"""曜日の曖昧さは利用者に確かめ、推測しない"""

from datetime import date, datetime, timedelta

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanState
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.dates import (
    JST,
    ambiguous_date_choices,
    date_choice_question,
    md_label,
    parse_date_text,
)
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.read.date_proposals import resolve_date
from app.usecases.planning.run.engine import plan

EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
JA = ("月", "火", "水", "木", "金", "土", "日")


@pytest.mark.parametrize("today_wd", range(7))
@pytest.mark.parametrize("target_wd", range(7))
@pytest.mark.parametrize("prefix", ["next", "this", "coming", "今度の", "次の"])
@pytest.mark.parametrize("lang", ["en", "ja"])
def test_weekday_matrix(today_wd, target_wd, prefix, lang):
    today = date(2026, 10, 26) + timedelta(days=today_wd)
    text = f"{prefix} {EN[target_wd]}" if prefix.isascii() else f"{prefix}{JA[target_wd]}曜"
    ambiguous = prefix in ("next", "次の") and target_wd > today_wd
    coming = today + timedelta(days=(target_wd - today_wd) % 7 or 7)
    choices = [coming, coming + timedelta(days=7)] if ambiguous else []
    assert ambiguous_date_choices(text, today) == choices
    direct = today if prefix == "this" and target_wd == today_wd else coming
    assert parse_date_text(text, today) == (None if ambiguous else direct)
    original = PlanState()
    payload = plan(
        original,
        datetime.combine(today, datetime.min.time(), JST),
        None,
        PlanAction(kind="set_condition", key="visit_date", value=text),
        lang=lang,
    )
    assert original == PlanState()  # plan remains pure
    if ambiguous:
        assert payload.status == "need_date"
        assert [c.date for c in payload.date_chips] == choices
        assert [c.id for c in payload.date_chips] == [f"date:{d.isoformat()}" for d in choices]
        assert [c.label for c in payload.date_chips] == [md_label(d, lang) for d in choices]
        assert payload.notes == [date_choice_question(choices, lang)]
    else:
        assert payload.plan_state.conditions.visit_date.value == direct


@pytest.mark.parametrize(
    "lang,text,question",
    [
        ("en", "next Saturday", "Do you mean Sat, Oct 31 or Sat, Nov 7?"),
        ("ja", "次の土曜", "10月31日（土）と11月7日（土）のどちらですか？"),
    ],
)
def test_existing_plan_change_and_confirmation(lang, text, question):
    today = date(2026, 10, 26)
    now = datetime(2026, 10, 26, 10, tzinfo=JST)
    data = get_planning_data()
    st = PlanState()
    st.conditions.visit_date.value = today + timedelta(days=2)
    st.conditions.visit_date.status = "confirmed"
    st.pinned = {"morning": "old-pin"}
    before = st.model_copy(deep=True)
    applied = apply_args(PlanDayArgs(date_text="2026-11-07"), st, text, today, data, shown_status="ok", lang=lang)
    assert resolve_date("2026-11-07", text, today) is None
    payload = plan(applied.state, now, None, data=data, lang=lang)
    assert payload.status == "need_date"
    assert payload.notes == [question]
    assert payload.plan_state.pinned == st.pinned
    assert st == before
    confirmed = plan(
        payload.plan_state, now, None, PlanAction(kind="chip", chip_id=payload.date_chips[0].id), data=data, lang=lang
    )
    assert confirmed.date == date(2026, 10, 31)
    assert confirmed.status == "ok"
    assert confirmed.plan_state.pinned == {}
    assert confirmed.plan_state.pending_date_choices == []


@pytest.mark.parametrize("intake", [False, True])
@pytest.mark.parametrize("with_args", [False, True])
def test_chat_path_keeps_two_choices_and_one_line(intake, with_args):
    import asyncio

    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from tests.support.planning_fakes import fair

    now = datetime(2026, 10, 26, 10, tzinfo=JST)
    st = PlanState()
    st.intake = intake
    st.conditions.visit_date.value = date(2026, 10, 28)
    st.conditions.visit_date.status = "confirmed"
    shown = plan(st, now, fair(date(2026, 10, 28)), lang="en")
    turn = PlanTurn(
        plan_state=shown.plan_state,
        plan_payload=shown,
        user_text="Actually, let's make it next Saturday",
        now=now,
        weather=fair(date(2026, 10, 31)),
        lang="en",
    )
    result = asyncio.run(run_plan_day(PlanDayArgs(date_text="next Saturday" if with_args else None), turn))
    if intake:  # 聞き取りの途中（まだプランが無い）は、従来どおり日付を聞く
        assert result.status == "need_date"
        assert result.notes == ["Do you mean Sat, Oct 31 or Sat, Nov 7?"]
        assert [c.date for c in result.date_chips] == [date(2026, 10, 31), date(2026, 11, 7)]
        return
    # 表示中のプランがあるので、プランと日付はそのまま、二つの候補は問いとして出すだけ
    assert result.status == "ok" and result.date == date(2026, 10, 28)
    assert result.change_note == "Do you mean Sat, Oct 31 or Sat, Nov 7?"
    assert [o.action.value for o in result.question.options if o.action.kind == "set_condition"] == [
        "2026-10-31",
        "2026-11-07",
    ]


def test_text_confirmation_of_existing_date_clears_pending_choice():
    today = date(2026, 10, 26)
    st = PlanState()
    st.conditions.visit_date.value = date(2026, 10, 31)
    st.conditions.visit_date.status = "confirmed"
    st.pending_date_choices = [date(2026, 10, 31), date(2026, 11, 7)]
    for text, expected in [("Oct 31", date(2026, 10, 31)), ("Nov 7", date(2026, 11, 7))]:
        result = apply_args(PlanDayArgs(), st, text, today, get_planning_data(), shown_status="need_date")
        assert result.state.conditions.visit_date.value == expected
        assert result.state.pending_date_choices == []
