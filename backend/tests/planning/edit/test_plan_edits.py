"""直しは試し組みで確かめ、案を選ぶまで行程を変えない。"""

import pytest

from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import EditSpec
from app.usecases.planning.run.plan_edit import run_edit
from tests.planning.edit.test_planning_edit_engine import DAY, NATURE, NOW, D, run, setup
from tests.support.planning_fakes import fair


def edit(spec, shown=None):
    shown = shown or run(setup())
    return run_edit(spec, shown.plan_state, shown, NOW, fair(DAY, now=NOW), D)


@pytest.mark.parametrize(
    "spec",
    [
        EditSpec(op="add_one"),
        EditSpec(op="add_one", tags=NATURE),
        EditSpec(op="add", target="ACT-1001"),
        EditSpec(op="move", target="ACT-1001", when="evening"),
    ],
)
def test_offers_preserve_rows_and_can_be_applied(spec):
    before = run(setup())
    result = edit(spec, before)
    assert result.status == "offered"
    assert result.payload.slots == before.slots
    for _, option in result.options:
        if option:
            accepted = edit(option, result.payload)
            assert accepted.status == "applied"
    assert all(word not in result.text for word in ("プランは変わりませんでした", "多めに", "最も近い数"))


def test_extend():
    result = edit(EditSpec(op="extend", until=1140))
    assert result.status == "applied"
    assert result.payload.return_leg.time <= "19:00"
    assert all(
        s.end <= "16:44"
        for s in result.payload.slots
        if s.activity_id and D.activities[s.activity_id].indoor_outdoor != "indoor"
    )


@pytest.mark.parametrize(
    "spec",
    [
        EditSpec(op="remove", target="ACT-1001"),
        EditSpec(op="replace", target="ACT-1001", with_id="ACT-1006"),
        EditSpec(op="replace", target="ACT-1001", tags=NATURE),
        EditSpec(op="move", target="ACT-1001", when="morning"),
        EditSpec(op="shorten", until=960),
        EditSpec(op="keep", keep=["ACT-1001"]),
        EditSpec(op="add", target="ACT-1006"),
    ],
)
def test_intents_do_not_mutate_input(spec):
    before = run(setup(540))
    saved = before.model_dump()
    result = edit(spec, before)
    assert result.status in ("applied", "offered", "refused")
    assert before.model_dump() == saved
    if result.status == "applied":
        ids = {s.activity_id for s in result.payload.slots}
        if spec.op in ("remove", "replace"):
            assert spec.target not in ids
        if spec.op == "add":
            assert spec.target in ids
    for _, option in result.options:
        if option:
            assert edit(option, result.payload).status == "applied"


@pytest.mark.parametrize(
    "spec",
    [
        EditSpec(op="replace", target="ACT-1001", with_id="ACT-0214"),
        EditSpec(op="replace", target="ACT-1001", tags=NATURE),
    ],
)
def test_replacements_apply(spec):
    result = edit(spec)
    assert result.status == "applied"
    assert "ACT-1001" not in {s.activity_id for s in result.payload.slots}
    assert "に替えました" in result.text


def test_move_morning_with_earlier_start():
    before = run(setup())
    result = run_edit(
        EditSpec(op="move", target="ACT-1001", when="morning"), setup(540), before, NOW, fair(DAY, now=NOW), D
    )
    assert result.status == "applied"
    bath = next(s for s in result.payload.slots if s.activity_id == "ACT-1001")
    assert bath.start < "12:00"


def test_offer_keeps_updated_conditions_and_unmodified_input():
    before = run(setup())
    changed = before.plan_state.model_copy(deep=True)
    changed.conditions.party_size.value = 2
    result = run_edit(EditSpec(op="add_one", tags=NATURE), changed, before, NOW, fair(DAY, now=NOW), D)
    assert result.status == "offered"
    assert result.payload.plan_state.conditions.party_size.value == 2
    assert result.payload.slots == before.slots
    assert before.plan_state.conditions.party_size.value == 3


def test_plan_day_tool_accepts_every_schema_property():
    """schema に edit を足したのにツールの関数が受けず、plan_day が毎回失敗した。"""
    import inspect

    from app.usecases.planning.core.turn_args import PLAN_DAY_SCHEMA
    from app.usecases.tools import plan_day

    params = set(inspect.signature(plan_day.coroutine).parameters)
    assert set(PLAN_DAY_SCHEMA["properties"]) <= params
    # edit は LLM に見せない（時刻の変更を edit に入れた）
    assert "edit" not in PLAN_DAY_SCHEMA["properties"]


# 日付の写し・短い名前・追加の3点


def test_short_replies_accept_and_decline():
    from app.usecases.planning.read.request_kind import NO, YES, short_reply

    for text in ("延ばしてください", "はい、お願いします", "お願いします。", "Yes, please", "そうしてください"):
        assert short_reply(text) in YES, text
    for text in ("このままでいいです", "いいえ", "No thanks"):
        assert short_reply(text) in NO, text


def test_change_log_phrases_never_reach_replies():
    from app.usecases.planning.write.answer_text import strip_change_log

    assert (
        strip_change_log("プランは変わりませんでした。10月28日（木）に組みました。") == "10月28日（木）に組みました。"
    )
    assert (
        strip_change_log("湿原・森・花を多めにしました（プランは変わりませんでした）。午後は丸池様。")
        == "午後は丸池様。"
    )
    assert (
        strip_change_log("More onsen (The plan did not change). On Oct 28 I planned 1.", "en")
        == "On Oct 28 I planned 1."
    )


def test_another_day_is_not_an_edit():
    from app.usecases.planning.read.edit_parse import is_edit_request

    assert not is_edit_request("Make a plan for another day too")
    assert not is_edit_request("別の日のプランも作って")
    assert is_edit_request("Can you add one more stop?")


@pytest.mark.asyncio
async def test_llm_echoing_shown_date_still_edits():
    """LLM が表示中の日付を date_text に写しても、「自然体験も」は直しのまま。"""
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day

    shown = run(setup())
    t = PlanTurn(
        plan_payload=shown,
        user_text="10月29日、入浴の他に自然体験を組み込めないですか？",
        now=NOW,
        weather=fair(DAY, now=NOW),
    )
    p = await run_plan_day(PlanDayArgs(date_text="10月29日"), t)
    assert t.edit is not None and p.question and p.question.kind == "edit"


@pytest.mark.asyncio
async def test_typed_polite_extend_accepts_offer():
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day

    shown = run(setup())
    w = fair(DAY, now=NOW)
    offer = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(plan_payload=shown, user_text="入浴の他に自然体験を組み込めないですか？", now=NOW, weather=w),
    )
    t = PlanTurn(plan_payload=offer, user_text="延ばしてください", now=NOW, weather=w)
    p = await run_plan_day(PlanDayArgs(), t)
    assert t.edit.status == "applied" and any(s.after_sunset for s in p.slots)
    assert "変わりませんでした" not in (p.change_note or "")


def test_bare_wish_is_a_preference_not_an_edit():
    """「もっと温泉に行きたい」は関心の経路。「温泉にも行きたい」「あぽん西浜に寄りたい」は直し。"""
    from app.usecases.planning.read.edit_parse import EditContext, parse_edit

    ctx = EditContext(shown_ids=[], shown_titles={})
    assert parse_edit("もっと温泉に行きたい", ctx, D) is None
    assert parse_edit("滝を見に行きたい", ctx, D) is None
    assert parse_edit("温泉にも行きたい", ctx, D).op == "add_one"
    assert parse_edit("あぽん西浜に寄りたい", ctx, D).target == "ACT-1001"


def test_short_title_comes_from_the_row_title():
    """場所が駅のとき「JR遊佐駅を…に替えました」になった。短い名前は行の題の中の語だけ。"""
    from app.usecases.planning.core.plan_view import Named, title

    assert title(Named("ACT-0601", D.activities["ACT-0601"].title), D) != "JR遊佐駅"
    assert title(Named("ACT-1001", D.activities["ACT-1001"].title), D) == "あぽん西浜"


@pytest.mark.asyncio
async def test_period_add_one_keeps_existing_stops():
    """追加は既存の行を外さず、入らなければ検証済みの代案を提示する。"""
    import datetime

    from app.schemas.plan import Origin
    from app.usecases.planning.apply.preferences import observe
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.engine import plan
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from tests.support.planning_fakes import state

    day = datetime.date(2027, 5, 15)
    st = state(day, start_time=540, end_time=1020)
    observe(st, "onsen", 2.0, 1.0)
    o = next(x for x in D.origins if x.id == "ORG-0001")
    st.origin = Origin(kind="station", ref=o.id, label=o.label, lat=o.lat, lon=o.lon)
    st.excluded_areas = [a for a in D.areas if a != "kisakata_nakajimadai"]
    shown = plan(st, NOW, fair(day))
    before = sum(s.slot == "morning" for s in shown.slots if s.activity_id)
    t = PlanTurn(plan_payload=shown, user_text="午前にもう1つ入れたい", now=NOW, weather=fair(day))
    p = await run_plan_day(PlanDayArgs(), t)
    assert set(activities(shown)) <= set(activities(p))
    if t.edit.status == "applied":
        assert sum(s.slot == "morning" for s in p.slots if s.activity_id) == before + 1
    else:
        assert p.question and "9:00" in p.change_note


@pytest.mark.asyncio
async def test_start_change_read_from_text_when_llm_omits_it():
    """「Let's start early afternoon」で LLM が start_text を入れなかった。"""
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.engine import plan
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from tests.support.planning_fakes import state

    st = state(DAY)
    shown = plan(st, NOW, fair(DAY))
    for text, start in (("Let's start early afternoon", 780), ("やっぱり10時から", 600)):
        p = await run_plan_day(PlanDayArgs(), PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY)))
        assert p.plan_state.conditions.start_time.value == start, text
