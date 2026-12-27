"""出発・終了時刻（設計書 field-experiment-design §5.2）: 枠の境目・検査・条件の操作・前提の1行。

出発は 9:00 以後、終了は 17:00 と日の入りの早い方まで。今日の計画で出発が今より前なら今から。
PlanContext.bounds が枠の境目の唯一の出所で、verify もそれを読む。
"""
from __future__ import annotations

from datetime import date as Date
from datetime import datetime

import pytest
from planning_fakes import NOW, fair, state
from test_planning_invariants import _Plan

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction
from app.usecases.planning.apply.preferences import ActionError, ActionResult, set_condition
from app.usecases.planning.core.assemble import Assembled, Item
from app.usecases.planning.core.dates import JST, parse_time_text, sun_times
from app.usecases.planning.core.dates import NOW as NOW_MARK
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.verify import verify_payload, verify_plan
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.render import assumptions

DAY = Date(2026, 10, 18)  # 日の入り 16:58（10月中旬。17:00 より早いので終了の上限は日の入り）
SUNSET = sun_times(DAY).sunset
SUNSET_HM = "16:58"
DAY_1703 = Date(2026, 10, 15)  # 日の入り 17:03 → 上限は 17:00（17:00 と日の入りの早い方）


def _hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def _ctx(st, now=NOW):
    return PlanContext.build(get_planning_data(), st, now, fair(st.conditions.visit_date.value, now=now))


def test_sunset_of_the_fixture_days():
    assert SUNSET == 16 * 60 + 58
    assert sun_times(DAY_1703).sunset == 17 * 60 + 3


# ---------------------------------------------------------------------------
# 枠の境目（bounds）・長さ0の枠（passed）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("start,end,bounds,passed", [
    (None, None, (540, 720, 780, SUNSET), set()),
    (780, None, (780, 780, 780, SUNSET), {0, 1}),
    (840, None, (840, 840, 840, SUNSET), {0, 1}),
    (750, None, (750, 750, 780, SUNSET), {0}),
    (600, 900, (600, 720, 780, 900), set()),
    (540, 780, (540, 720, 780, 780), {2}),
    (540, 750, (540, 720, 720, 720), {1, 2}),
    (None, 18 * 60, (540, 720, 780, SUNSET), set()),  # 日の入りを超えない
    (8 * 60, None, (480, 720, 780, SUNSET), set()),  # 6:00 以降は指定どおり
])
def test_bounds_table(start, end, bounds, passed):
    kw = {}
    if start is not None:
        kw["start_time"] = start
    if end is not None:
        kw["end_time"] = end
    ctx = _ctx(state(DAY, **kw))
    assert ctx.bounds == bounds
    assert ctx.passed == frozenset(passed)
    assert not ctx.day_over


def test_bounds_compose_with_earliest_today():
    """今日の計画: 出発 = max(9:00, 出発時刻, 今)。"""
    now = datetime(2026, 10, 18, 11, 5, tzinfo=JST)  # 今 → 11:10
    assert _ctx(state(DAY, start_time=600), now).bounds == (670, 720, 780, SUNSET)
    assert _ctx(state(DAY, start_time=840), now).bounds == (840, 840, 840, SUNSET)
    assert _ctx(state(DAY), now).bounds == (670, 720, 780, SUNSET)
    now = datetime(2026, 10, 18, 12, 30, tzinfo=JST)
    ctx = _ctx(state(DAY), now)
    assert ctx.bounds == (750, 750, 780, SUNSET) and ctx.passed == frozenset({0})


def test_end_before_start_today_is_day_over():
    """終了 12:30 指定で今日の今が 15:00 → 終了 = 出発（すべての枠が長さ0）、今日の行程は終わり。"""
    now = datetime(2026, 10, 18, 15, 0, tzinfo=JST)
    st = state(DAY, end_time=750)
    ctx = _ctx(st, now)
    assert ctx.bounds == (900, 900, 900, 900)
    assert ctx.passed == frozenset({0, 1, 2})
    assert ctx.day_over
    p = plan(st, now, fair(DAY, now=now))
    assert p.status == "day_over" and not p.slots


# ---------------------------------------------------------------------------
# Review Focus 1–3
# ---------------------------------------------------------------------------


def test_focus1_start_before_now_today_starts_now():
    """An older stated departure requires confirmation before the clamp."""
    now = datetime(2026, 10, 18, 15, 0, tzinfo=JST)
    w = fair(DAY, now=now)
    p = plan(state(DAY), now, w, PlanAction(kind="set_condition", key="start_time", value="14:00"))
    assert p.status == "need_question" and p.question.key == "start_past"
    p = plan(p.plan_state, now, w, PlanAction(kind="chip", chip_id="time:now"))
    assert p.plan_state.conditions.start_time.value == 900
    ctx = PlanContext.build(get_planning_data(), p.plan_state, now, w)
    assert ctx.bounds[0] == 900
    assert not any("出発を今の時刻" in n for n in p.notes)
    assert all(_hm(s.start) >= 900 for s in p.slots)
    assert not verify_plan(_Plan(p, ctx), ctx) + verify_payload(p, ctx)


def test_no_now_note_when_start_is_after_now():
    now = datetime(2026, 10, 18, 10, 0, tzinfo=JST)
    p = plan(state(DAY, start_time=840), now, fair(DAY, now=now))
    assert not any("出発を今の時刻" in n for n in p.notes)


def test_focus2_end_after_sunset_is_capped():
    """「夕方まで」が 18:00 に解けても、終了は日の入り（16:58。10月中旬）。"""
    st = state(DAY)
    res = set_condition(st, ActionResult(state=st), "end_time", "18:00", NOW.date())
    assert st.conditions.end_time.value == SUNSET
    assert st.conditions.end_time.status == "confirmed"
    assert res.change_note == f"終了を{SUNSET_HM}（日の入り）にしました"
    assert _ctx(st).bounds[3] == SUNSET
    p = plan(st, NOW, fair(DAY))
    assert all(_hm(s.end) <= SUNSET for s in p.slots)


def test_end_capped_at_17_when_sunset_is_later():
    """日の入り 17:03 の日は、18:00 を頼まれても 17:00（17:00 と日の入りの早い方）。"""
    st, res = _set("end_time", "18:00", day=DAY_1703)
    assert st.conditions.end_time.value == 17 * 60
    assert res.change_note == "終了を17:00にしました"
    assert _ctx(st).bounds[3] == 17 * 60
    rows = assumptions(state(DAY_1703), NOW.date(), get_planning_data())
    assert _row(rows, "end_time").value_label == "17:00まで"


def test_focus3_end_1230_is_morning_only_without_violation():
    """終了 12:30 → 午後なし・昼なし、午前だけ。verify は違反にしない。"""
    st = state(DAY, end_time=750)
    w = fair(DAY)
    p = plan(st, NOW, w)
    assert p.status == "ok"
    assert p.slots and {s.slot for s in p.slots} == {"morning"}
    assert any(s.kind == "activity" for s in p.slots)
    assert all(_hm(s.end) <= 750 for s in p.slots)
    ctx = PlanContext.build(get_planning_data(), p.plan_state, NOW, w)
    assert verify_plan(_Plan(p, ctx), ctx) == []
    assert verify_payload(p, ctx) == []


def test_start_13_is_afternoon_only():
    st = state(DAY, start_time=780)
    w = fair(DAY)
    p = plan(st, NOW, w)
    assert {s.slot for s in p.slots} == {"afternoon"}
    ctx = PlanContext.build(get_planning_data(), p.plan_state, NOW, w)
    assert verify_plan(_Plan(p, ctx), ctx) + verify_payload(p, ctx) == []


# ---------------------------------------------------------------------------
# verify: 長さ0の枠に置いたら違反
# ---------------------------------------------------------------------------


def test_verify_flags_item_in_zero_length_slot():
    ctx = _ctx(state(DAY, end_time=750))  # 昼・午後は長さ0
    bad = Assembled(area="chokai", mode="fair", items=[Item(start=0, span=1), Item(start=1, span=1)],
                    total=0.0, free_slots=2)
    v = verify_plan(bad, ctx)
    assert "missing timeline" in v, v


def test_verify_has_no_end_before_13_violation():
    ctx = _ctx(state(DAY, end_time=780))
    ok = Assembled(area="chokai", mode="fair", items=[Item(start=0, span=1), Item(start=1, span=1)],
                   total=0.0, free_slots=2)
    p = plan(state(DAY, end_time=780), NOW, fair(DAY))
    assert p.status == "ok"
    assert verify_plan(_Plan(p, ctx), ctx) == []


# ---------------------------------------------------------------------------
# _set_condition（start_time / end_time）
# ---------------------------------------------------------------------------


def _set(key, value, day=DAY):
    st = state(day)
    res = set_condition(st, ActionResult(state=st), key, value, NOW.date())
    return st, res


def test_set_start_time_hm_and_minutes():
    st, res = _set("start_time", "14:00")
    assert (st.conditions.start_time.value, st.conditions.start_time.status) == (840, "confirmed")
    assert res.change_note == "出発を14:00にしました"
    st, res = _set("start_time", 600)
    assert st.conditions.start_time.value == 600 and res.change_note == "出発を10:00にしました"


def test_set_start_time_before_nine_is_accepted():
    st, res = _set("start_time", "7:30")
    assert st.conditions.start_time.value == 450
    assert res.change_note == "出発を7:30にしました"


def test_set_end_time():
    st, res = _set("end_time", "15:00")
    assert st.conditions.end_time.value == 900
    assert res.change_note == "終了を15:00にしました"


def test_set_end_time_sunset_option():
    st, res = _set("end_time", "sunset")
    assert (st.conditions.end_time.value, st.conditions.end_time.status) == (None, "confirmed")
    assert res.change_note == f"終了を日の入り（{SUNSET_HM}）にしました"


def test_set_end_time_without_date_caps_at_17():
    st, res = _set("end_time", "19:00", day=None)
    assert st.conditions.end_time.value == 17 * 60
    assert res.change_note == "終了を17:00にしました"


@pytest.mark.parametrize("key,value", [("start_time", "abc"), ("end_time", None), ("start_time", True)])
def test_set_time_invalid(key, value):
    with pytest.raises(ActionError):
        _set(key, value)


# ---------------------------------------------------------------------------
# 前提の1行
# ---------------------------------------------------------------------------


def _row(rows, key):
    return next(r for r in rows if r.key == key)


def test_assumptions_default_rows():
    rows = assumptions(state(DAY), NOW.date(), get_planning_data())
    s, e = _row(rows, "start_time"), _row(rows, "end_time")
    assert (s.label, s.value_label, s.inferred) == ("出発", "9:00", True)
    assert (e.label, e.value_label, e.inferred) == ("終了", f"{SUNSET_HM}（日の入り）まで", True)
    assert [o.value for o in s.options] == ["9:00", "10:00", "11:00", "13:00", "14:00", "15:00"]
    assert [o.value for o in e.options] == ["12:00", "13:00", "15:00", "16:00", "sunset"]
    assert e.options[-1].label == "日の入り"


def test_assumptions_confirmed_rows():
    rows = assumptions(state(DAY, start_time=840, end_time=900), NOW.date(), get_planning_data())
    s, e = _row(rows, "start_time"), _row(rows, "end_time")
    assert (s.value_label, s.inferred) == ("14:00", False)
    assert (e.value_label, e.inferred) == ("15:00まで", False)


def test_assumptions_end_capped_to_sunset_shows_sunset():
    rows = assumptions(state(DAY, end_time=SUNSET), NOW.date(), get_planning_data())
    assert _row(rows, "end_time").value_label == f"{SUNSET_HM}（日の入り）まで"


def test_assumptions_today_default_start_is_now():
    rows = assumptions(state(DAY), DAY, get_planning_data())
    assert _row(rows, "start_time").value_label == "今から"


# ---------------------------------------------------------------------------
# 遅い出発（Fix round 1）: どの日でも、出発から終わりまでが短ければ day_over
# ---------------------------------------------------------------------------

LATE_DAY = Date(2026, 10, 25)  # 日の入り 16:49


@pytest.mark.parametrize("start", [18 * 60, 16 * 60 + 40])
def test_late_start_on_future_day_is_day_over(start):
    assert sun_times(LATE_DAY).sunset == 16 * 60 + 49
    st = state(LATE_DAY, start_time=start)
    w = fair(LATE_DAY)
    ctx = PlanContext.build(get_planning_data(), st, NOW, w)
    assert ctx.day_over
    p = plan(st, NOW, w)
    assert p.status == "day_over" and not p.slots and p.date == LATE_DAY
    assert p.date_chips
    assert p.notes == ["その時間からは組めません。出発を早めるか、別の日を選んでください"]
    ctx = PlanContext.build(get_planning_data(), p.plan_state, NOW, w)
    assert verify_plan(_Plan(p, ctx), ctx) + verify_payload(p, ctx) == []


def test_start_with_enough_time_is_not_day_over():
    ctx = _ctx(state(LATE_DAY, start_time=15 * 60 + 40))  # 16:49 まで 69分
    assert not ctx.day_over


@pytest.mark.parametrize("value", ["18:00", "16:40"])
def test_set_start_time_too_late_is_rejected(value):
    with pytest.raises(ActionError, match="出発が遅すぎます（終了 16:49 まで）"):
        _set("start_time", value, day=LATE_DAY)


def test_set_end_time_before_six_is_rejected():
    with pytest.raises(ActionError, match="終了が早すぎます"):
        _set("end_time", "5:30")


def test_zero_minutes_is_a_value_not_unset():
    """0 は「未設定」ではない（is not None で判定）。終了 0 は出発に詰まる。"""
    st = state(DAY)
    st.conditions.end_time.value = 0
    ctx = _ctx(st)
    assert ctx.bounds == (540, 540, 540, 540) and ctx.day_over


# --- 時刻の語句の解釈（Task 2。§5.2：LLM に計算させない）------------------------

SUN = sun_times(DAY)


@pytest.mark.parametrize("text, expected", [
    ("今から", (NOW_MARK, None)),
    ("いまから出ます", (NOW_MARK, None)),
    ("朝イチで", (480, None)),
    ("朝一で行きたい", (480, None)),
    ("朝から", (540, None)),
    ("午前中に出る", (540, None)),
    ("お昼過ぎに出発", (780, None)),
    ("昼過ぎから", (780, None)),
    ("昼から", (720, None)),
    ("午後から", (780, None)),
    ("午後に出る", (780, None)),
    ("10時に出発", (600, None)),
    ("10時半から", (630, None)),
    ("10:30から", (630, None)),
    ("１０：３０に出る", (630, None)),
    ("10時15分に出る", (615, None)),
    ("十時から", (600, None)),
    ("午後2時から", (840, None)),
    ("2時に出る", (840, None)),
    ("15時までに帰る", (None, 900)),
    ("15時までに戻りたい", (None, 900)),
    ("15時まで", (None, 900)),
    ("15時には帰りたい", (None, 900)),
    ("夕方まで", (None, SUN.sunset)),
    ("日没まで", (None, SUN.sunset)),
    ("暗くなる前に帰る", (None, SUN.sunset)),
    ("夜まで", (None, SUN.sunset)),
    ("14時に出て夕方まで", (840, SUN.sunset)),
    ("10時から15時まで", (600, 900)),
    ("午後から16時まで", (780, 960)),
    ("13:00-16:00", (780, 960)),
    ("13時〜16時", (780, 960)),
    ("10時~15時", (600, 900)),
    ("from 2 pm", (840, None)), ("From 2 pm.", (840, None)), ("at 2pm", (840, None)), ("2 pm", (840, None)),
    ("2:30 pm", (870, None)), ("14:00", (840, None)), ("9 o'clock", (540, None)), ("from 9 am", (540, None)),
    ("from 2", (840, None)),            # 手がかり語あり・am/pm なしの 1〜6 は午後
    ("by 4 pm", (None, 960)), ("until 4 pm", (None, 960)), ("back by 4", (None, 960)), ("be back at 3 pm", (None, 900)),
    ("from 9 am to 3 pm", (540, 900)), ("9 am - 3 pm", (540, 900)), ("between 1 and 4 pm", (780, 960)),
    ("now", (NOW_MARK, None)), ("right now", (NOW_MARK, None)), ("this morning", (540, None)), ("this afternoon", (780, None)),
    ("after lunch", (780, None)), ("from noon", (720, None)), ("until sunset", (None, 1018)), ("before dark", (None, 1018)),
    ("till evening", (None, 1018)), ("from 2 pm until sunset", (840, 1018)),
    ("2", None), ("We're 3 people", None), ("in 2 days", None), ("Oct 25", None),   # 目印なし
    ("I know the way", None), ("the sunset is nice", None),                         # now/sun の部分一致なし
    ("14:00まで", (None, 840)), ("2時から", (840, None)),                            # 日本語は不変
    # 設計書 2026-10-18 §4.2 の残りの語句・境界・既存処理との共存。
    ("2 p.m.", (840, None)), ("9a.m.", (540, None)),
    ("starting at 2", (840, None)), ("start at 2", (840, None)),
    ("leave at 2", (840, None)), ("depart at 2", (840, None)),
    ("return by 4", (None, 960)), ("finish by 4", (None, 960)),
    ("till 4", (None, 960)), ("at 12 am", (0, None)),
    ("12 pm", (720, None)), ("from 9 to 3", (540, 900)),
    ("1 to 4 pm", (780, 960)), ("between 7 and 9 pm", (420, 1260)),
    ("in the morning", (540, None)), ("early", (540, None)),
    ("in the afternoon", (780, None)), ("noon", (720, None)),
    ("midday", (720, None)), ("until dark", (None, 1018)),
    ("until evening", (None, 1018)), ("before night", (None, 1018)),
    ("Ｆｒｏｍ ２ ｐｍ", (840, None)), ("unknown", None),
    ("afternoon", None), ("2-3", None), ("2 pmish", None),
    ("25 pm", None), ("2:99 pm", None),
    ("10時~15:00", (600, 900)), ("午後2:00", (840, None)),
    ("14:00 まで", (None, 840)),
])
def test_parse_time_text_table(text, expected):
    assert parse_time_text(text, SUN) == expected


@pytest.mark.parametrize("text", ["そのうち", "", "3時間くらい", "10月18日", "ゆっくりしたい",
                                  "2人で行く", "3歳の子", "2,236m", "2時間半"])
def test_parse_time_text_unknown_is_none(text):
    assert parse_time_text(text, SUN) is None


# ---------------------------------------------------------------------------
# 出発時刻の聞き返し（need_time。設計書 field-experiment-design §5.2：聞いてからプランを出す）
# ---------------------------------------------------------------------------

T_DAY = Date(2026, 10, 18)
AT_0800 = datetime(2026, 10, 18, 8, 0, tzinfo=JST)
AT_1000 = datetime(2026, 10, 18, 10, 0, tzinfo=JST)
TOMORROW = Date(2026, 10, 19)
AFTER_TOMORROW = Date(2026, 10, 20)
TIME_IDS = ["time:780", "time:840", "time:900"]
MORNING_IDS = ["time:540", *TIME_IDS]  # 今日でない日は「朝から（9時）」が先頭（Final review I3）


def _plan_at(st, now, action=None):
    return plan(st, now, fair(st.conditions.visit_date.value or now.date(), now=now), action,
                data=get_planning_data())


def test_today_before_nine_without_time_asks_for_time():
    p = _plan_at(state(T_DAY), AT_0800)
    assert p.status == "need_time"
    assert [c.id for c in p.time_chips] == ["time:now", *TIME_IDS]
    assert [c.label for c in p.time_chips] == ["今から", "午後から", "14時", "15時"]
    assert [c.minutes for c in p.time_chips] == [None, 780, 840, 900]
    assert p.notes == ["何時ごろ出発しますか？"]
    assert p.slots == [] and p.date_chips == []
    assert p.date == T_DAY and p.assumptions
    assert p.plan_state.prompted_time is True


def test_today_after_nine_does_not_ask_and_starts_now():
    p = _plan_at(state(T_DAY), AT_1000)
    assert p.status == "ok"
    assert p.plan_state.prompted_time is False
    start = next(a for a in p.assumptions if a.key == "start_time")
    assert start.value_label == "今から" and start.inferred
    assert min(_hm(s.start) for s in p.slots) >= 600


def test_tomorrow_without_time_asks_without_now_chip():
    p = _plan_at(state(TOMORROW), AT_1000)
    assert p.status == "need_time"
    assert [c.id for c in p.time_chips] == MORNING_IDS
    assert [c.label for c in p.time_chips] == ["朝から（9時）", "午後から", "14時", "15時"]
    assert p.time_chips[0].minutes == 540
    assert p.plan_state.prompted_time is True


def test_day_after_tomorrow_does_not_ask_and_defaults_to_nine():
    p = _plan_at(state(AFTER_TOMORROW), AT_1000)
    assert p.status == "ok"
    start = next(a for a in p.assumptions if a.key == "start_time")
    assert start.value_label == "9:00" and start.inferred
    assert min(_hm(s.start) for s in p.slots) == 540


def test_confirmed_start_is_not_asked():
    p = _plan_at(state(TOMORROW, start_time=600), AT_1000)
    assert p.status == "ok"


def test_date_is_asked_before_time():
    p = _plan_at(state(None), AT_0800)
    assert p.status == "need_date" and p.time_chips == []
    assert p.plan_state.prompted_time is False
    q = _plan_at(p.plan_state, AT_0800, PlanAction(kind="chip", chip_id=f"date:{TOMORROW.isoformat()}"))
    assert q.status == "need_time"
    assert [c.id for c in q.time_chips] == MORNING_IDS


def test_time_is_asked_only_once():
    p = _plan_at(state(TOMORROW), AT_1000)
    assert p.status == "need_time"
    q = _plan_at(p.plan_state, AT_1000, PlanAction(kind="recompute"))
    assert q.status == "ok"
    start = next(a for a in q.assumptions if a.key == "start_time")
    assert start.value_label == "9:00" and start.inferred


def test_time_chip_sets_a_confirmed_start():
    p = _plan_at(state(TOMORROW), AT_1000)
    q = _plan_at(p.plan_state, AT_1000, PlanAction(kind="chip", chip_id="time:840"))
    assert q.status == "ok"
    c = q.plan_state.conditions.start_time
    assert (c.value, c.status) == (840, "confirmed")
    assert min(_hm(s.start) for s in q.slots) >= 840
    assert q.change_note == "出発を14:00にしました"  # 見ていないプランとの差分は書かない


def test_time_chip_in_apply_action_and_bad_ids():
    from app.usecases.planning.apply.preferences import apply_action

    data = get_planning_data()
    kw = {"today": T_DAY, "data": data, "current_area": None, "current_slots": {}}
    res = apply_action(state(TOMORROW), PlanAction(kind="chip", chip_id="time:780"), **kw)
    assert res.state.conditions.start_time.value == 780
    assert res.state.conditions.start_time.status == "confirmed"
    for bad in ("time:now", "time:abc", "time:"):
        with pytest.raises(ActionError):
            apply_action(state(TOMORROW), PlanAction(kind="chip", chip_id=bad), **kw)


def test_verify_payload_need_time_has_no_slots():
    p = _plan_at(state(TOMORROW), AT_1000)
    ctx = _ctx(p.plan_state, AT_1000)
    assert verify_payload(p, ctx) == []
    ok = _plan_at(state(TOMORROW, start_time=600), AT_1000)
    bad = p.model_copy(update={"slots": ok.slots})
    assert verify_payload(bad, ctx)
    nd = _plan_at(state(None), AT_1000)
    assert verify_payload(nd.model_copy(update={"slots": ok.slots}), ctx)
    # 時刻を聞くのに候補のチップが無い（Task 3 のレビュー）
    assert verify_payload(p.model_copy(update={"time_chips": []}), ctx)


def test_apply_plan_action_resolves_time_now(monkeypatch):
    import asyncio

    from app.crud.repos_memory import MemoryRepos
    from app.schemas.plan import PlanPayload
    from app.usecases import conversations, plan_action
    from app.usecases.state_merge import split_state

    at = datetime(2026, 10, 18, 10, 25, tzinfo=JST)
    seen: list[PlanAction | None] = []

    async def fake_build_plan(st, action=None, *, now=None, settings=None, lang="ja") -> PlanPayload:
        seen.append(action)
        return _plan_at(st, now, action)

    monkeypatch.setattr(plan_action, "build_plan", fake_build_plan)

    async def go():
        repos = MemoryRepos()
        user = await repos.create_user("u1", "t", "ja")
        conv = await repos.create_conversation(user.id, "t")
        st = state(T_DAY)
        st.prompted_time = True
        await repos.add_snapshot(conv.id, {}, split_state(st)[1], None, "chat", None)
        return await plan_action.apply_plan_action(
            repos, user, conv.id, PlanAction(kind="chip", chip_id="time:now"), at.astimezone(JST))

    payload, _ = asyncio.run(go())
    # 計画36：「今から」は10分単位に切り上げる（10:25 → 10:30。問いの文「今（10時30分ごろ）」と合わせる）
    assert seen[0] is not None and seen[0].chip_id == "time:630"
    c = payload.plan_state.conditions.start_time
    assert (c.value, c.status) == (630, "confirmed")


# ---------------------------------------------------------------------------
# 日付変更で固定と時刻の聞き返しをリセット（§5.3）
# ---------------------------------------------------------------------------


def _pinned_state(day=DAY):
    st = state(day)
    st.pinned = {"morning": "ACT-0905"}
    st.prompted_time = True
    return st


def _apply(st, key, value):
    return set_condition(st, ActionResult(state=st), key, value, NOW.date())


def test_time_change_keeps_pinned():
    st = _pinned_state()
    _apply(st, "start_time", "10:00")
    _apply(st, "end_time", "15:00")
    assert st.pinned == {"morning": "ACT-0905"} and st.prompted_time


def test_same_date_reset_keeps_pinned():
    st = _pinned_state()
    res = _apply(st, "visit_date", DAY.isoformat())
    assert st.pinned == {"morning": "ACT-0905"} and st.prompted_time
    assert "固定" not in res.change_note


def test_date_change_clears_pinned_and_prompted_time():
    st = _pinned_state()
    res = _apply(st, "visit_date", "2026-10-25")
    assert st.pinned == {} and st.prompted_time is False
    assert res.change_note.endswith("。固定を外しました")


def test_date_change_without_pins_has_no_note():
    st = state(DAY)
    st.prompted_time = True
    res = _apply(st, "visit_date", "2026-10-25")
    assert st.prompted_time is False and "固定" not in res.change_note


def test_need_time_asks_again_after_date_change():
    tomorrow, later = Date(2026, 10, 12), Date(2026, 10, 25)
    w = fair(tomorrow)

    def move(p, d):
        return plan(p.plan_state, NOW, w, PlanAction(kind="set_condition", key="visit_date", value=d.isoformat()))

    p = plan(state(tomorrow), NOW, w)
    assert p.status == "need_time" and p.plan_state.prompted_time
    assert move(p, tomorrow).status == "ok"  # 同じ日の再設定では聞き返さない
    p = move(p, later)
    assert p.status == "ok" and not p.plan_state.prompted_time
    assert move(p, tomorrow).status == "need_time"  # 日付が変わったので、明日はまた聞く


@pytest.mark.parametrize("text,expected", [
    ("early October", None), ("early in October", None),
    ("leave early on Oct 25", None), ("early", (540, None)),
    ("this morning early", (540, None)),
    ("before 4 pm", (None, 960)), ("before 16:00", (None, 960)),
    ("before dark", (None, SUNSET)),
    ("from 2 adults", None), ("by 2 people", None),
    ("for 3 persons", None), ("in 2 hours", None),
    ("2 pm to sunset", (840, SUNSET)),
    ("from 2 pm to sunset", (840, SUNSET)),
])
def test_fix_round_1_time(text, expected):
    assert parse_time_text(text, sun_times(DAY)) == expected


@pytest.mark.parametrize("unit", [
    "people", "person", "persons", "adult", "adults", "kid", "kids",
    "children", "hour", "hours", "day", "days", "minute", "minutes",
    "night", "nights", "car", "cars",
])
def test_fix_round_1_counts(unit):
    assert parse_time_text(f"from 2 {unit}", sun_times(DAY)) is None


@pytest.mark.parametrize("text,expected", [
    ("from 2 o'clock", (840, None)), ("until 3 o'clock", (None, 900)),
    ("Let's start in the early afternoon", (780, None)),
    ("early afternoon", (780, None)), ("early evening", None), ("early night", None),
    ("not too early please", None), ("no need to start early", None),
    ("too early", None), ("not early", None), ("early", (540, None)),
    ("We want to hike 1 to 2 hours", None), ("2 to 3 hours", None),
    ("between 2 and 3 hours", None), ("we have 2 to 4 people", None),
    ("at 14:00", (840, None)), ("by 14:00", (None, 840)),
])
def test_final_review_english_time(text, expected):
    """誤った時刻を確定せず、目印を解釈する（設計書 2026-10-18 §2・§4.2）。"""
    assert parse_time_text(text, sun_times(DAY)) == expected
