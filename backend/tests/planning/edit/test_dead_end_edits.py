"""行き止まりを実データと固定気象で再現する。"""

from dataclasses import replace
from datetime import date

import pytest

from app.schemas.plan import Origin
from app.usecases.planning.core.lunch import spot_open
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import activities, minutes
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn
from app.usecases.planning.read.edit_request import late_consent
from app.usecases.planning.run.edit_state import on_route
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_edit, run_plan_edit
from tests.planning.edit.test_planning_edit_engine import NOW, D
from tests.support.planning_fakes import rain, state

DAY = date(2026, 10, 31)
FEWER = "行く場所をちょっと減らしてください"
LATER = "もっと遅くに出発したい。11時とか"
MORE = "帰る遅くなって良いので、もっといっぱい行きたいです。"


@pytest.fixture
def live():
    st = state(DAY, start_time=540, party_size=2, has_car=True)
    st.origin = Origin(kind="here", label="現在地", lat=39.386, lon=140.049)
    st.chosen_values = ["view", "local"]
    st.weather_mode = "fair"
    st.pinned = {"morning": "ACT-0907"}
    wx = rain(DAY, now=NOW)
    for rows in wx.forecasts.values():
        for row in rows:
            row.pop = 60
    shown = plan(st, NOW, wx, data=D)
    assert set(activities(shown)) == {"ACT-0907"}
    assert (activities(shown)["ACT-0907"].start, activities(shown)["ACT-0907"].end) == ("9:35", "15:35")
    return shown, wx


def edit(shown, wx, text, lang="ja"):
    return run_plan_edit([], PlanTurn(plan_payload=shown, now=NOW, weather=wx, user_text=text, lang=lang))


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_single_stop_fewer_shortens_same_activity(live, lang):
    shown, wx = live
    before = shown.model_dump()
    result = edit(shown, wx, FEWER, lang)
    assert shown.model_dump() == before
    assert set(activities(result)) == {"ACT-0907"}
    slot = activities(result)["ACT-0907"]
    assert minutes(slot.end) - minutes(slot.start) == 120
    assert not result.plan_state.dismissed
    assert result.edit_result["changed"]
    # 保存した状態からも同じ短縮版になる。共有データの6時間版は変えない。
    rebuilt = plan(result.plan_state, NOW, wx, data=D, lang=lang)
    slot = activities(rebuilt)["ACT-0907"]
    assert minutes(slot.end) - minutes(slot.start) == 120
    assert D.activities["ACT-0907"].dmax == 360
    from app.usecases.planning.core.verify import verify_payload, verify_plan
    from tests.planning.engine.test_planning_invariants import _Plan

    ctx = PlanContext.build(D, rebuilt.plan_state, NOW, wx)
    assert not verify_plan(_Plan(rebuilt, ctx), ctx)
    assert not verify_payload(rebuilt, ctx)


def test_fixed_duration_single_stop_only_offers_verified_replacement(live, monkeypatch):
    from app.catalog import activity_store

    shown, wx = live
    fixed = replace(D.activities["ACT-0907"], dmin=360)
    data = replace(D, activities={**D.activities, fixed.id: fixed})
    monkeypatch.setattr(activity_store, "get_planning_data", lambda *a, **k: data)
    result = edit(shown, wx, FEWER)
    assert result.slots == shown.slots
    assert "今は1か所だけです。短めにするなら、" in result.change_note
    assert result.change_note.endswith("替えますか？")
    for option in result.question.options:
        spec = EditSpec.loads(option.action.value)
        accepted = run_edit(spec, result.plan_state, result, NOW, wx, data).payload
        assert activities(accepted) and "ACT-0907" not in activities(accepted)
        assert max(minutes(s.end) - minutes(s.start) for s in activities(accepted).values()) < 360


def test_time_change_rebuilds_instead_of_empty_and_does_not_dismiss(live):
    shown, wx = live
    result = edit(shown, wx, LATER)
    assert result.plan_state.conditions.start_time.value == 660
    assert result.status == "ok" and activities(result)
    assert "ACT-0907" not in activities(result)
    assert not result.plan_state.dismissed
    assert "新しい時間に入らないので" in result.change_note
    assert result.area == shown.area


def test_no_stop_fits_keeps_previous_plan(live, monkeypatch):
    import app.usecases.planning.run.engine as engine

    shown, wx = live
    real = engine.plan

    def no_fit(st, *args, **kwargs):
        result = real(st, *args, **kwargs)
        result.slots = [s for s in result.slots if not s.activity_id]
        return result

    monkeypatch.setattr(engine, "plan", no_fit)
    result = edit(shown, wx, LATER)
    assert result.slots == shown.slots
    assert result.plan_state.conditions == shown.plan_state.conditions
    assert "残し" in result.change_note or "まま" in result.change_note


def test_exact_consent_and_empty_plan_recovery_three_requests(live):
    shown, wx = live
    assert late_consent(MORE)
    shown = edit(shown, wx, LATER)
    # 旧実装が作った「お昼だけ」の状態も復旧できる。
    shown.slots = [s for s in shown.slots if not s.activity_id]
    shown.plan_state.pinned = {}
    shown.plan_state.day.include = {}
    shown.plan_state.day.counts = {"morning": 0, "afternoon": 0}
    replies = []
    for utterance in [
        MORE,
        "帰りが遅くなってもいいので、もっとたくさん回りたいです。",
        "遅くなっても大丈夫なので行き先を増やしてください。",
    ]:
        result = edit(shown, wx, utterance)
        assert activities(result)
        assert result.change_note not in replies
        assert not result.change_note.startswith("やはり、")
        if not result.edit_result["changed"]:
            assert any(o.action.kind == "edit" for o in result.question.options) or "公園全域" in result.change_note
        replies.append(result.change_note)
        shown = result
    assert len(activities(shown)) >= 2


def test_lunch_alternatives_are_on_route_and_road_gated(live):
    shown, wx = live
    shown = edit(shown, wx, FEWER)
    result = edit(shown, wx, "昼食の場所も考えて")
    ctx = PlanContext.build(D, result.plan_state, NOW, wx)
    offered = []
    for option in result.question.options:
        if option.action.kind != "edit":
            continue
        spec = EditSpec.loads(option.action.value)
        if spec.target == "packed":
            continue
        offered.append(spec.target)
        candidate = run_edit(spec, result.plan_state, result, NOW, wx, D).payload
        assert on_route(candidate, D.lunch_spots[spec.target], ctx)
    assert "LUNCH-0003" not in offered
    lodge = D.lunch_spots["LUNCH-0003"]
    # 10/31 は道路の季節ゲート内。翌日からの冬期閉鎖を昼食にも適用する。
    assert spot_open(lodge, ctx, 720, 780)[0]
    assert not spot_open(lodge, replace(ctx, day=date(2026, 11, 1)), 720, 780)[0]


def test_repeat_checks_third_last_assistant_and_changes_verified_option():
    from app.usecases.planning.read.edit_request import PlanEditOp
    from tests.planning.edit.test_edit_ops import turn

    t = turn()
    first = run_plan_edit([PlanEditOp(op="more")], t)
    t = turn()
    t.recent_assistant = [first.change_note, "途中の説明です。", "別の質問への返答です。"]
    repeated = run_plan_edit([PlanEditOp(op="more")], t)
    assert repeated.change_note != first.change_note
    first_values = {o.action.value for o in first.question.options if o.action.kind == "edit"}
    assert repeated.question
    for option in repeated.question.options:
        assert option.action.kind == "edit"
        assert option.action.value not in first_values
        spec = EditSpec.loads(option.action.value)
        accepted = run_edit(spec, repeated.plan_state, repeated, NOW, t.weather, D).payload
        assert set(activities(repeated)) < set(activities(accepted))


def test_time_rebuild_prefers_fitting_user_choice_over_two_automatic_stops(live, monkeypatch):
    shown, wx = live
    chosen = "ACT-0907"
    automatic = {"ACT-0106", "ACT-1002"}
    original = next(iter(activities(shown).values()))
    for aid in sorted(automatic):  # 並びを固定（set のままだと seed で入れる順が変わる）
        slot = original.model_copy(deep=True)
        slot.activity_id, slot.title, slot.pinned = aid, D.activities[aid].title, False
        shown.slots.append(slot)

    def fit(st, *args, **kwargs):
        # 選択した一か所、または自動提案二か所だけが新しい窓に入る材料。
        kept = set(st.day.include)
        selected = kept if kept == {chosen} or kept == automatic else set()
        candidate = shown.model_copy(deep=True)
        candidate.plan_state = st.model_copy(deep=True)
        candidate.slots = [s for s in candidate.slots if s.activity_id in selected]
        return candidate

    monkeypatch.setattr("app.usecases.planning.run.engine.plan", fit)
    result = edit(shown, wx, LATER)
    assert set(activities(result)) == {chosen}
    assert result.plan_state.pinned == {"morning": chosen}
    assert not result.plan_state.dismissed
