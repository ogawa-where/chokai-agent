"""_run_plan_edit・run_edit の、ほかのテストが通らない枝を固定する特性化テスト（分ける前の出力が期待値）。
日付と現在時刻は固定（NOW・DAY）。set の反復順に頼る値は比べない。"""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from planning_fakes import fair
from test_planning_edit_engine import DAY, NOW, D, run, setup

from app.schemas.plan import Dismissed
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn
from app.usecases.planning.read.edit_request import PlanEditOp
from app.usecases.planning.run import (
    edit_apply_ops,
    edit_build_stages,
    edit_dropped,
    edit_offers,
    edit_reply_change,
    edit_spec_offers,
    engine,
)
from app.usecases.planning.run import plan_edit as pe


def patch_evaluate(mp, fake):
    """evaluate を使う段のすべてで差し替える。"""
    for module in (edit_apply_ops, edit_dropped, edit_offers, edit_reply_change, edit_spec_offers, pe):
        mp.setattr(module, "evaluate", fake)


CASES = {}


def case(fn):
    CASES[fn.__name__] = fn
    return fn


def turn(shown, text="", lang="ja", previous="", mutate=None):
    t = PlanTurn(
        plan_payload=shown.model_copy(deep=True),
        user_text=text,
        lang=lang,
        now=NOW,
        weather=fair(DAY, now=NOW),
        prev_assistant=previous,
    )
    if mutate:
        mutate(t)
    return t


def _tail(p):
    """枠の時刻・お昼・案の操作（action.value）・日の注意・保存する状態まで含める。"""
    q = p.question
    return dict(
        slots=[
            (s.activity_id, s.start, s.end, (s.lunch.spot_id, s.lunch.packed) if s.lunch else None) for s in p.slots
        ],
        actions=[(o.label, o.action.kind, o.action.value) for o in q.options] if q else None,
        day_checks=[(n.rule_id, n.what) for n in p.day_checks],
        state=p.plan_state.model_dump(mode="json"),
    )


def snap(p, t):
    """返答・状態・失敗の理由・選べる案（turn.edit の options も）・体験と枠の並びを取り出す。"""
    q = p.question
    return dict(
        note=p.change_note,
        status=p.edit_result["status"],
        changed=p.edit_result["changed"],
        applied=p.edit_result["applied"],
        not_applied=[(f["op"], f["reason"]) for f in p.edit_result["not_applied"]],
        options=[o.label for o in q.options] if q else None,
        acts=list(activities(p)),
        edit=(
            t.edit.status,
            t.edit.reason,
            t.edit.text,
            [(label, spec.dumps() if spec else None) for label, spec in t.edit.options],
        ),
        **_tail(p),
    )


def edit(shown, ops, **kw):
    t = turn(shown, **kw)
    return snap(pe.run_plan_edit(ops, t), t)


def op(name, **kw):
    return PlanEditOp(op=name, **kw)


@pytest.fixture(scope="module")
def a():
    """9:00 出発の 3 か所（丸池様・サケの遡上見学・あぽん西浜）にお昼が入った行程。"""
    return run(setup(540))


@pytest.fixture(scope="module")
def b():
    """13:00 出発で 1 か所だけの行程。"""
    return run(setup(780))


@pytest.fixture(scope="module")
def c():
    """15:00 出発で体験が 1 つも入らない行程（no_plan）。"""
    return run(setup(900))


@pytest.fixture(scope="module")
def d():
    """8:00 出発の行程。"""
    return run(setup(480))


# 計画データ・状態の入口


def test_no_shown_plan_raises():
    with pytest.raises(ValueError, match="A shown plan is required"):
        pe._run_plan_edit([op("fewer")], PlanTurn(user_text="", now=NOW, weather=fair(DAY, now=NOW)))


@case
def preferences_sort_facility_candidates(a, mp):
    def mutate(t):
        t.plan_payload.plan_state.preferences = ["quiet"]

    return edit(a, [op("add", kind="indoor")], mutate=mutate)


@case
def sea_closed_all_blocked(a, mp):
    patch_evaluate(mp, lambda *args, **kw: SimpleNamespace(block=True))
    return edit(a, [op("add", kind="sea")])


@case
def sea_closed_in_english(a, mp):
    patch_evaluate(mp, lambda *args, **kw: SimpleNamespace(block=True))
    return edit(a, [op("add", kind="sea")], lang="en")


# 操作が読めない・もう満たしている


@case
def unresolved_kind(a, mp):
    return edit(a, [op("add", kind="zzz")])


@case
def move_without_period(a, mp):
    return edit(a, [op("move", target="1")])


@case
def replace_without_replacement(a, mp):
    return edit(a, [op("replace", target="1", with_="zzz")])


@case
def lunch_unresolved_name(a, mp):
    return edit(a, [op("set_lunch", target="zzzz")])


@case
def add_unresolved_target(a, mp):
    return edit(a, [op("add", target="zzz")])


@case
def keep_only_unresolved(a, mp):
    return edit(a, [op("keep_only", target="zzz")])


@case
def extend_evening_with_target_and_time(a, mp):
    return edit(a, [op("extend_evening", target="ACT-0214", time="20:00")])


@case
def extend_evening_with_add_tries_one_more(a, mp):
    return edit(a, [op("add", target="ACT-0214"), op("extend_evening")])


@case
def time_failure_falls_back_to_reader_ops(a, mp):
    return edit(a, [op("extend_evening", target="ACT-0809", time="zzz")], text="帰りが遅くなってもいい")


# 時刻の変更


@case
def start_time_rejected_by_condition(a, mp):
    return edit(a, [op("set_start", time="16:00")])


@case
def condition_action_raises_value_error(a, mp):
    def boom(*args, **kw):
        raise ValueError("boom")

    mp.setattr(edit_apply_ops, "apply_action", boom)
    return edit(a, [op("set_start", time="11:00")])


@case
def end_time_too_early_keeps_plan(a, mp):
    return edit(a, [op("set_end", time="10:00")])


@case
def end_time_too_early_keeps_plan_in_english(a, mp):
    return edit(a, [op("set_end", time="10:00")], lang="en")


@case
def end_time_too_early_with_pinned_stop(a, mp):
    def pinned(t):
        t.plan_payload.plan_state.pinned = {"morning": "ACT-0214"}

    return edit(a, [op("set_end", time="10:00")], mutate=pinned)


@case
def start_time_too_late_keeps_plan(a, mp):
    return edit(a, [op("set_start", time="15:00")])


# 施設属性の依頼


@case
def replace_by_the_sea_when_single_stop(b, mp):
    return edit(b, [op("replace", kind="sea", target="1")])


@case
def add_by_the_sea_text(a, mp):
    return edit(a, [], text="海の近くを入れて")


@case
def replace_waterfall_target_protected(a, mp):
    return edit(a, [op("replace", kind="waterfall", target="1")])


# 1 か所だけのときの「減らす」・お昼の組み直し


@case
def single_fewer_without_shorter_replacement(b, mp):
    from app.catalog import activity_store

    fixed = replace(D.activities["ACT-1001"], dmin=D.activities["ACT-1001"].dmax)
    data = replace(D, activities={**D.activities, fixed.id: fixed})
    mp.setattr(activity_store, "get_planning_data", lambda *args, **kw: data)

    def dismiss_others(t):
        t.plan_payload.plan_state.dismissed = [Dismissed(id=x) for x in D.activities if x != "ACT-1001"]

    return edit(b, [op("fewer")], mutate=dismiss_others)


@case
def lunch_searched_again_when_first_build_loses_it(a, mp):
    real = engine.plan
    calls = []

    def first_without_lunch(*args, **kw):
        plan = real(*args, **kw)
        calls.append(1)
        if len(calls) == 1:
            plan = plan.model_copy(deep=True)
            plan.slots = [s for s in plan.slots if not s.lunch]
        return plan

    mp.setattr(engine, "plan", first_without_lunch)
    return edit(a, [op("fewer")])


# 案の数・同意つきの追加・お昼の案（on_route を差し替えて届かせる）


@case
def add_with_three_options_shows_two(a, mp):
    return edit(a, [op("add", target="ACT-0604")])


@case
def more_twice_with_consent(b, mp):
    return edit(b, [op("more", count=2), op("extend_evening")])


@case
def lunch_options_stop_at_two(a, mp):
    mp.setattr(edit_build_stages, "on_route", lambda *args, **kw: True)
    return edit(a, [op("set_lunch")])


@case
def scenic_lunch_takes_first_option(a, mp):
    mp.setattr(edit_build_stages, "on_route", lambda *args, **kw: True)
    return edit(a, [op("set_lunch")], text="景色のいいお昼にして")


@case
def lunch_search_extra_when_plan_has_no_lunch(b, mp):
    mp.setattr(edit_build_stages, "on_route", lambda *args, **kw: True)
    return edit(b, [op("set_lunch")])


# run_edit（ボタンの操作を適用する側）


def applied(shown, spec, lang="ja"):
    out = pe.run_edit(spec, shown.plan_state, shown, NOW, fair(DAY, now=NOW), D, lang)
    q = out.payload.question
    return dict(
        status=out.status,
        reason=out.reason,
        text=out.text,
        options=[(label, spec.dumps() if spec else None) for label, spec in out.options],
        question=[o.label for o in q.options] if q else None,
        acts=list(activities(out.payload)),
        **_tail(out.payload),
    )


@case
def run_edit_morning_move_when_start_is_afternoon(b, mp):
    return applied(b, EditSpec(op="move", target="ACT-1001", when="morning"))


@case
def run_edit_closed_activity_gives_rule_reason(a, mp):
    return applied(a, EditSpec(op="add", target="ACT-0811"))


@case
def run_edit_unknown_activity(a, mp):
    return applied(a, EditSpec(op="add", target="ACT-9999"))


@case
def run_edit_add_to_empty_plan_with_travel_note(c, mp):
    return applied(c, EditSpec(op="add", target="ACT-0214"))


@case
def run_edit_add_one_replacement_not_verified(d, mp):
    return applied(d, EditSpec(op="add_one", target="ACT-0106"))


# BEGIN EXPECTED
EXPECTED = {
    "preferences_sort_facility_candidates": {
        "note": "今の時間と移動の条件では、追加できる余地がありません。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("add", "no_matching_place")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("offered", "ops", "今の時間と移動の条件では、追加できる余地がありません。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "preferences": ["quiet"],
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "add", "target": None, "reason": "no_matching_place"}],
                    "reply": "今の時間と移動の条件では、追加できる余地がありません。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "add", "target": null, "reason": "no_matching_place"}], '
                    '"reply": "今の時間と移動の条件では、追加できる余地がありません。", "changed": false, "text": "今の時間と移動の条件では、追加できる余地がありません。"}',
                }
            ],
        },
    },
    "sea_closed_all_blocked": {
        "note": "海の近くの場所は、この時期・この日は季節や営業の条件で入れられません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("add", "sea_closed")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "海の近くの場所は、この時期・この日は季節や営業の条件で入れられません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。",
            [],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "add", "reason": "sea_closed"}],
                    "reply": "海の近くの場所は、この時期・この日は季節や営業の条件で入れられません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "add", "reason": "sea_closed"}], "reply": '
                    '"海の近くの場所は、この時期・この日は季節や営業の条件で入れられません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。", "changed": false, "text": '
                    '"海の近くの場所は、この時期・この日は季節や営業の条件で入れられません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。"}',
                }
            ],
        },
    },
    "sea_closed_in_english": {
        "note": "Places by the sea are closed for the season or not open on this day. No other verified option fits, including a later return or another area; the "
        "current plan stays.",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("add", "sea_closed")],
        "options": ["Keep as is"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "Places by the sea are closed for the season or not open on this day. No other verified option fits, including a later return or another area; the "
            "current plan stays.",
            [],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("Keep as is", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "add", "reason": "sea_closed"}],
                    "reply": "Places by the sea are closed for the season or not open on this day. No other verified option fits, including a later return "
                    "or another area; the current plan stays.",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "add", "reason": "sea_closed"}], "reply": "Places by the sea '
                    "are closed for the season or not open on this day. No other verified option fits, including a later return or another area; "
                    'the current plan stays.", "changed": false, "text": "Places by the sea are closed for the season or not open on this day. '
                    'No other verified option fits, including a later return or another area; the current plan stays."}',
                }
            ],
        },
    },
    "unresolved_kind": {
        "note": "どの場所のことか読み取れませんでした。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("add", "unresolved_kind")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("offered", "ops", "どの場所のことか読み取れませんでした。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "add", "reason": "unresolved_kind"}],
                    "reply": "どの場所のことか読み取れませんでした。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "add", "reason": "unresolved_kind"}], "reply": '
                    '"どの場所のことか読み取れませんでした。", "changed": false, "text": "どの場所のことか読み取れませんでした。"}',
                }
            ],
        },
    },
    "move_without_period": {
        "note": "いつ（午前・午後・夕方）に移すかを教えてください。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("move", "missing_period")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("offered", "ops", "いつ（午前・午後・夕方）に移すかを教えてください。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "move", "reason": "missing_period"}],
                    "reply": "いつ（午前・午後・夕方）に移すかを教えてください。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "move", "reason": "missing_period"}], "reply": '
                    '"いつ（午前・午後・夕方）に移すかを教えてください。", "changed": false, "text": "いつ（午前・午後・夕方）に移すかを教えてください。"}',
                }
            ],
        },
    },
    "replace_without_replacement": {
        "note": "どの場所のことか読み取れませんでした。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("replace", "unresolved_replacement")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("offered", "ops", "どの場所のことか読み取れませんでした。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "replace", "reason": "unresolved_replacement"}],
                    "reply": "どの場所のことか読み取れませんでした。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "replace", "reason": "unresolved_replacement"}], "reply": '
                    '"どの場所のことか読み取れませんでした。", "changed": false, "text": "どの場所のことか読み取れませんでした。"}',
                }
            ],
        },
    },
    "lunch_unresolved_name": {
        "note": "どの場所のことか読み取れませんでした。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("set_lunch", "unresolved_lunch")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("offered", "ops", "どの場所のことか読み取れませんでした。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "set_lunch", "reason": "unresolved_lunch"}],
                    "reply": "どの場所のことか読み取れませんでした。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "set_lunch", "reason": "unresolved_lunch"}], "reply": '
                    '"どの場所のことか読み取れませんでした。", "changed": false, "text": "どの場所のことか読み取れませんでした。"}',
                }
            ],
        },
    },
    "add_unresolved_target": {
        "note": "どの場所のことか読み取れませんでした。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("add", "unresolved_target")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("offered", "ops", "どの場所のことか読み取れませんでした。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "add", "reason": "unresolved_target"}],
                    "reply": "どの場所のことか読み取れませんでした。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "add", "reason": "unresolved_target"}], "reply": '
                    '"どの場所のことか読み取れませんでした。", "changed": false, "text": "どの場所のことか読み取れませんでした。"}',
                }
            ],
        },
    },
    "keep_only_unresolved": {
        "note": "どの場所のことか読み取れませんでした。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("keep_only", "unresolved_target")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("offered", "ops", "どの場所のことか読み取れませんでした。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "keep_only", "reason": "unresolved_target"}],
                    "reply": "どの場所のことか読み取れませんでした。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "keep_only", "reason": "unresolved_target"}], "reply": '
                    '"どの場所のことか読み取れませんでした。", "changed": false, "text": "どの場所のことか読み取れませんでした。"}',
                }
            ],
        },
    },
    "extend_evening_with_target_and_time": {
        "note": "帰りを20:00までにしました。",
        "status": "applied",
        "changed": True,
        "applied": ["extend_evening"],
        "not_applied": [],
        "options": None,
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("applied", "ops", "帰りを20:00までにしました。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": None,
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": [],
                "include": {"ACT-0214": "any"},
                "evening_until": 1200,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": "LUNCH-0005",
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": 1200, "status": "confirmed"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "applied",
                    "applied": ["extend_evening"],
                    "not_applied": [],
                    "reply": "帰りを20:00までにしました。",
                    "changed": True,
                }
            ],
            "history": [
                {"seq": 1, "kind": "set_condition", "target": "end_time", "reason": None, "change": "1200"},
                {
                    "seq": 2,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "applied",
                    "change": '{"status": "applied", "applied": ["extend_evening"], '
                    '"not_applied": [], "reply": "帰りを20:00までにしました。", '
                    '"changed": true, "text": "帰りを20:00までにしました。"}',
                },
            ],
        },
    },
    "extend_evening_with_add_tries_one_more": {
        "note": "丸池様・牛渡川 周辺散策はもうプランに入っています（9:50〜10:35）。旧青山本邸（1時間）を足せます（帰着 17:15）。入れますか？",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("extend_evening", "unchanged"), ("add", "unchanged")],
        "options": ["旧青山本邸を足す"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "丸池様・牛渡川 周辺散策はもうプランに入っています（9:50〜10:35）。旧青山本邸（1時間）を足せます（帰着 17:15）。入れますか？",
            [
                (
                    "旧青山本邸を足す",
                    '{"o":"extend","u":1035,"k":["ACT-0214","ACT-0905","ACT-0809","ACT-1001"],"c":{"morning":2,"afternoon":2}}',
                )
            ],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [
            (
                "旧青山本邸を足す",
                "edit",
                '{"o":"extend","u":1035,"k":["ACT-0214","ACT-0905","ACT-0809","ACT-1001"],"c":{"morning":2,"afternoon":2}}',
            )
        ],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [
                        {"op": "extend_evening", "reason": "unchanged"},
                        {"op": "add", "reason": "unchanged"},
                    ],
                    "reply": "丸池様・牛渡川 "
                    "周辺散策はもうプランに入っています（9:50〜10:35）。旧青山本邸（1時間）を足せます（帰着 "
                    "17:15）。入れますか？",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], '
                    '"not_applied": [{"op": "extend_evening", "reason": '
                    '"unchanged"}, {"op": "add", "reason": '
                    '"unchanged"}], "reply": "丸池様・牛渡川 '
                    "周辺散策はもうプランに入っています（9:50〜10:35）。旧青山本邸（1時間）を足せます（帰着 "
                    '17:15）。入れますか？", "changed": false, "text": "丸池様・牛渡川 '
                    "周辺散策はもうプランに入っています（9:50〜10:35）。旧青山本邸（1時間）を足せます（帰着 "
                    '17:15）。入れますか？"}',
                }
            ],
        },
    },
    "time_failure_falls_back_to_reader_ops": {
        "note": "帰りを21:30までにしました。行程も時刻もそのままです。",
        "status": "applied",
        "changed": True,
        "applied": ["extend_evening"],
        "not_applied": [],
        "options": None,
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("applied", "ops", "帰りを21:30までにしました。行程も時刻もそのままです。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": None,
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": [],
                "include": {},
                "evening_until": 1290,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": "LUNCH-0005",
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "applied",
                    "applied": ["extend_evening"],
                    "not_applied": [],
                    "reply": "帰りを21:30までにしました。行程も時刻もそのままです。",
                    "changed": True,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "applied",
                    "change": '{"status": "applied", "applied": '
                    '["extend_evening"], "not_applied": [], "reply": '
                    '"帰りを21:30までにしました。行程も時刻もそのままです。", "changed": true, "text": '
                    '"帰りを21:30までにしました。行程も時刻もそのままです。"}',
                }
            ],
        },
    },
    "start_time_rejected_by_condition": {
        "note": "新しい時刻が読み取れないか、今と同じ時刻でした。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("set_start", "unresolved_or_unchanged_time")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("offered", "ops", "新しい時刻が読み取れないか、今と同じ時刻でした。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "set_start", "reason": "unresolved_or_unchanged_time"}],
                    "reply": "新しい時刻が読み取れないか、今と同じ時刻でした。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": '
                    '[{"op": "set_start", "reason": '
                    '"unresolved_or_unchanged_time"}], "reply": '
                    '"新しい時刻が読み取れないか、今と同じ時刻でした。", "changed": false, "text": '
                    '"新しい時刻が読み取れないか、今と同じ時刻でした。"}',
                }
            ],
        },
    },
    "condition_action_raises_value_error": {
        "note": "新しい時刻が読み取れないか、今と同じ時刻でした。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("set_start", "unresolved_or_unchanged_time")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("offered", "ops", "新しい時刻が読み取れないか、今と同じ時刻でした。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "set_start", "reason": "unresolved_or_unchanged_time"}],
                    "reply": "新しい時刻が読み取れないか、今と同じ時刻でした。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": '
                    '[{"op": "set_start", "reason": '
                    '"unresolved_or_unchanged_time"}], "reply": '
                    '"新しい時刻が読み取れないか、今と同じ時刻でした。", "changed": false, "text": '
                    '"新しい時刻が読み取れないか、今と同じ時刻でした。"}',
                }
            ],
        },
    },
    "end_time_too_early_keeps_plan": {
        "note": "今の出発から10:00までには、移動を含めて丸池様 / サケの遡上・採捕見学（月光川水系） / "
        "あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("set_end", "no_feasible_plan")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "今の出発から10:00までには、移動を含めて丸池様 / サケの遡上・採捕見学（月光川水系） / "
            "あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。",
            [("このままで", None)],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "set_end", "reason": "no_feasible_plan"}],
                    "reply": "今の出発から10:00までには、移動を含めて丸池様 / サケの遡上・採捕見学（月光川水系） / "
                    "あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": '
                    '"set_end", "reason": "no_feasible_plan"}], "reply": '
                    '"今の出発から10:00までには、移動を含めて丸池様 / サケの遡上・採捕見学（月光川水系） / '
                    'あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。", '
                    '"changed": false, "text": "今の出発から10:00までには、移動を含めて丸池様 / '
                    "サケの遡上・採捕見学（月光川水系） / "
                    'あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。"}',
                }
            ],
        },
    },
    "end_time_too_early_keeps_plan_in_english": {
        "note": "Maruike-sama Pond and Ushiwatari River Walk / Gakko River Salmon Run and "
        "Harvest Viewing / Apon Nishihama Hot Spring Day Bath cannot fit before "
        "10:00, including travel from the current departure. No shorter itinerary "
        "was verified; the displayed plan stays.",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("set_end", "no_feasible_plan")],
        "options": ["Keep as is"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "Maruike-sama Pond and Ushiwatari River Walk / Gakko River Salmon Run and "
            "Harvest Viewing / Apon Nishihama Hot Spring Day Bath cannot fit before "
            "10:00, including travel from the current departure. No shorter itinerary "
            "was verified; the displayed plan stays.",
            [("Keep as is", None)],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("Keep as is", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "set_end", "reason": "no_feasible_plan"}],
                    "reply": "Maruike-sama Pond and Ushiwatari River Walk / Gakko "
                    "River Salmon Run and Harvest Viewing / Apon "
                    "Nishihama Hot Spring Day Bath cannot fit before "
                    "10:00, including travel from the current departure. "
                    "No shorter itinerary was verified; the displayed "
                    "plan stays.",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], '
                    '"not_applied": [{"op": "set_end", "reason": '
                    '"no_feasible_plan"}], "reply": "Maruike-sama '
                    "Pond and Ushiwatari River Walk / Gakko River "
                    "Salmon Run and Harvest Viewing / Apon Nishihama "
                    "Hot Spring Day Bath cannot fit before 10:00, "
                    "including travel from the current departure. No "
                    "shorter itinerary was verified; the displayed "
                    'plan stays.", "changed": false, "text": '
                    '"Maruike-sama Pond and Ushiwatari River Walk / '
                    "Gakko River Salmon Run and Harvest Viewing / "
                    "Apon Nishihama Hot Spring Day Bath cannot fit "
                    "before 10:00, including travel from the current "
                    "departure. No shorter itinerary was verified; "
                    'the displayed plan stays."}',
                }
            ],
        },
    },
    "end_time_too_early_with_pinned_stop": {
        "note": "今の出発から10:00までには、移動を含めて丸池様 / サケの遡上・採捕見学（月光川水系） / "
        "あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("set_end", "no_feasible_plan")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "今の出発から10:00までには、移動を含めて丸池様 / サケの遡上・採捕見学（月光川水系） / "
            "あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。",
            [("このままで", None)],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {"morning": "ACT-0214"},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "set_end", "reason": "no_feasible_plan"}],
                    "reply": "今の出発から10:00までには、移動を含めて丸池様 / サケの遡上・採捕見学（月光川水系） / "
                    "あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": '
                    '[{"op": "set_end", "reason": "no_feasible_plan"}], '
                    '"reply": "今の出発から10:00までには、移動を含めて丸池様 / '
                    "サケの遡上・採捕見学（月光川水系） / "
                    'あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。", '
                    '"changed": false, "text": "今の出発から10:00までには、移動を含めて丸池様 '
                    "/ サケの遡上・採捕見学（月光川水系） / "
                    'あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。"}',
                }
            ],
        },
    },
    "start_time_too_late_keeps_plan": {
        "note": "指定の時間と条件では体験を組めません。表示中のプランのまま、「このままで」を選べます。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("set_start", "no_feasible_plan")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "指定の時間と条件では体験を組めません。表示中のプランのまま、「このままで」を選べます。",
            [("このままで", None)],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "set_start", "reason": "no_feasible_plan"}],
                    "reply": "指定の時間と条件では体験を組めません。表示中のプランのまま、「このままで」を選べます。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": '
                    '[{"op": "set_start", "reason": "no_feasible_plan"}], '
                    '"reply": "指定の時間と条件では体験を組めません。表示中のプランのまま、「このままで」を選べます。", '
                    '"changed": false, "text": '
                    '"指定の時間と条件では体験を組めません。表示中のプランのまま、「このままで」を選べます。"}',
                }
            ],
        },
    },
    "replace_by_the_sea_when_single_stop": {
        "note": "海の近くの場所は、この時間では移動が合いません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("replace", "no_feasible_plan")],
        "options": ["このままで"],
        "acts": ["ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "海の近くの場所は、この時間では移動が合いません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。",
            [],
        ),
        "slots": [("ACT-1001", "13:50", "15:50", None)],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 780, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "replace", "reason": "no_feasible_plan"}],
                    "reply": "海の近くの場所は、この時間では移動が合いません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": '
                    '[{"op": "replace", "reason": "no_feasible_plan"}], '
                    '"reply": '
                    '"海の近くの場所は、この時間では移動が合いません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。", '
                    '"changed": false, "text": '
                    '"海の近くの場所は、この時間では移動が合いません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。"}',
                }
            ],
        },
    },
    "add_by_the_sea_text": {
        "note": "水辺の体験は、この時期・この時間では季節の閉鎖や営業・移動の条件で入れられないため、足していません。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("more", "time_window_or_gate")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "水辺の体験は、この時期・この時間では季節の閉鎖や営業・移動の条件で入れられないため、足していません。",
            [("このままで", None)],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "more", "reason": "time_window_or_gate"}],
                    "reply": "水辺の体験は、この時期・この時間では季節の閉鎖や営業・移動の条件で入れられないため、足していません。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "more", '
                    '"reason": "time_window_or_gate"}], "reply": '
                    '"水辺の体験は、この時期・この時間では季節の閉鎖や営業・移動の条件で入れられないため、足していません。", "changed": '
                    'false, "text": '
                    '"水辺の体験は、この時期・この時間では季節の閉鎖や営業・移動の条件で入れられないため、足していません。"}',
                }
            ],
        },
    },
    "replace_waterfall_target_protected": {
        "note": "丸池様の代わりに入る体験が、今の時間には見つかりませんでした。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("replace", "no_matching_place")],
        "options": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": ("offered", "ops", "丸池様の代わりに入る体験が、今の時間には見つかりませんでした。", []),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "replace", "target": "ACT-0214", "reason": "no_matching_place"}],
                    "reply": "丸池様の代わりに入る体験が、今の時間には見つかりませんでした。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": "replace", "target": "ACT-0214", "reason": '
                    '"no_matching_place"}], "reply": "丸池様の代わりに入る体験が、今の時間には見つかりませんでした。", "changed": false, "text": '
                    '"丸池様の代わりに入る体験が、今の時間には見つかりませんでした。"}',
                }
            ],
        },
    },
    "single_fewer_without_shorter_replacement": {
        "note": "今は1か所だけです。この時間に入る短い代案がないため、出発時刻や地域を変える方法があります。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("fewer", "single_stop")],
        "options": ["このままで"],
        "acts": ["ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "今は1か所だけです。この時間に入る短い代案がないため、出発時刻や地域を変える方法があります。",
            [],
        ),
        "slots": [("ACT-1001", "13:50", "15:50", None)],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 780, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [
                {"id": "ACT-0101", "reason": "none"},
                {"id": "ACT-0102", "reason": "none"},
                {"id": "ACT-0104", "reason": "none"},
                {"id": "ACT-0106", "reason": "none"},
                {"id": "ACT-0111", "reason": "none"},
                {"id": "ACT-0121", "reason": "none"},
                {"id": "ACT-0131", "reason": "none"},
                {"id": "ACT-0132", "reason": "none"},
                {"id": "ACT-0141", "reason": "none"},
                {"id": "ACT-0151", "reason": "none"},
                {"id": "ACT-0203", "reason": "none"},
                {"id": "ACT-0204", "reason": "none"},
                {"id": "ACT-0205", "reason": "none"},
                {"id": "ACT-0211", "reason": "none"},
                {"id": "ACT-0213", "reason": "none"},
                {"id": "ACT-0214", "reason": "none"},
                {"id": "ACT-0216", "reason": "none"},
                {"id": "ACT-0301", "reason": "none"},
                {"id": "ACT-0302", "reason": "none"},
                {"id": "ACT-0303", "reason": "none"},
                {"id": "ACT-0304", "reason": "none"},
                {"id": "ACT-0306", "reason": "none"},
                {"id": "ACT-0307", "reason": "none"},
                {"id": "ACT-0308", "reason": "none"},
                {"id": "ACT-0311", "reason": "none"},
                {"id": "ACT-0405", "reason": "none"},
                {"id": "ACT-0406", "reason": "none"},
                {"id": "ACT-0407", "reason": "none"},
                {"id": "ACT-0411", "reason": "none"},
                {"id": "ACT-0501", "reason": "none"},
                {"id": "ACT-0502", "reason": "none"},
                {"id": "ACT-0505", "reason": "none"},
                {"id": "ACT-0506", "reason": "none"},
                {"id": "ACT-0507", "reason": "none"},
                {"id": "ACT-0508", "reason": "none"},
                {"id": "ACT-0509", "reason": "none"},
                {"id": "ACT-0510", "reason": "none"},
                {"id": "ACT-0601", "reason": "none"},
                {"id": "ACT-0602", "reason": "none"},
                {"id": "ACT-0603", "reason": "none"},
                {"id": "ACT-0604", "reason": "none"},
                {"id": "ACT-0605", "reason": "none"},
                {"id": "ACT-0606", "reason": "none"},
                {"id": "ACT-0701", "reason": "none"},
                {"id": "ACT-0702", "reason": "none"},
                {"id": "ACT-0703", "reason": "none"},
                {"id": "ACT-0704", "reason": "none"},
                {"id": "ACT-0705", "reason": "none"},
                {"id": "ACT-0706", "reason": "none"},
                {"id": "ACT-0707", "reason": "none"},
                {"id": "ACT-0802", "reason": "none"},
                {"id": "ACT-0803", "reason": "none"},
                {"id": "ACT-0804", "reason": "none"},
                {"id": "ACT-0805", "reason": "none"},
                {"id": "ACT-0808", "reason": "none"},
                {"id": "ACT-0809", "reason": "none"},
                {"id": "ACT-0811", "reason": "none"},
                {"id": "ACT-0901", "reason": "none"},
                {"id": "ACT-0902", "reason": "none"},
                {"id": "ACT-0903", "reason": "none"},
                {"id": "ACT-0904", "reason": "none"},
                {"id": "ACT-0905", "reason": "none"},
                {"id": "ACT-0907", "reason": "none"},
                {"id": "ACT-1002", "reason": "none"},
                {"id": "ACT-1004", "reason": "none"},
                {"id": "ACT-1005", "reason": "none"},
                {"id": "ACT-1006", "reason": "none"},
                {"id": "ACT-1008", "reason": "none"},
                {"id": "ACT-1009", "reason": "none"},
                {"id": "ACT-1013", "reason": "none"},
                {"id": "ACT-1101", "reason": "none"},
                {"id": "ACT-1102", "reason": "none"},
                {"id": "ACT-1103", "reason": "none"},
                {"id": "ACT-1104", "reason": "none"},
            ],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "fewer", "reason": "single_stop"}],
                    "reply": "今は1か所だけです。この時間に入る短い代案がないため、出発時刻や地域を変える方法があります。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], '
                    '"not_applied": [{"op": "fewer", "reason": '
                    '"single_stop"}], "reply": '
                    '"今は1か所だけです。この時間に入る短い代案がないため、出発時刻や地域を変える方法があります。", '
                    '"changed": false, "text": '
                    '"今は1か所だけです。この時間に入る短い代案がないため、出発時刻や地域を変える方法があります。"}',
                }
            ],
        },
    },
    "lunch_searched_again_when_first_build_loses_it": {
        "note": "あぽん西浜を外しました。帰着は13:40です。お昼は鳥海温泉 遊楽里（日帰りプラン）のままです。",
        "status": "applied",
        "changed": True,
        "applied": ["fewer"],
        "not_applied": [],
        "options": None,
        "acts": ["ACT-0214", "ACT-0905"],
        "edit": (
            "applied",
            "ops",
            "あぽん西浜を外しました。帰着は13:40です。お昼は鳥海温泉 遊楽里（日帰りプラン）のままです。",
            [],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
        ],
        "actions": None,
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": [],
                "include": {"ACT-0214": "any", "ACT-0905": "any"},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {"morning": 2, "afternoon": 0},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 30,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [{"automatic": True, "id": "ACT-1001", "reason": "none"}],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "applied",
                    "applied": ["fewer"],
                    "not_applied": [],
                    "reply": "あぽん西浜を外しました。帰着は13:40です。お昼は鳥海温泉 "
                    "遊楽里（日帰りプラン）のままです。",
                    "changed": True,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "applied",
                    "change": '{"status": "applied", "applied": '
                    '["fewer"], "not_applied": [], "reply": '
                    '"あぽん西浜を外しました。帰着は13:40です。お昼は鳥海温泉 '
                    '遊楽里（日帰りプラン）のままです。", "changed": true, '
                    '"text": "あぽん西浜を外しました。帰着は13:40です。お昼は鳥海温泉 '
                    '遊楽里（日帰りプラン）のままです。"}',
                }
            ],
        },
    },
    "add_with_three_options_shows_two": {
        "note": "今の時間（9:00〜16:44）では、仁賀保高原のレンタサイクルは入りません。終わりを18:10まで延ばせば入れられます。「延ばす」か「サケの遡上・採捕見学（月光川水系）を仁賀保高原のレンタサイクルに替える」なら選べます。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("add", "time_window_or_gate")],
        "options": [
            "延ばす",
            "サケの遡上・採捕見学（月光川水系）を仁賀保高原のレンタサイクルに替える",
            "あぽん西浜を旧青山本邸に替える",
            "このままで",
        ],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "今の時間（9:00〜16:44）では、仁賀保高原のレンタサイクルは入りません。終わりを18:10まで延ばせば入れられます。「延ばす」か「サケの遡上・採捕見学（月光川水系）を仁賀保高原のレンタサイクルに替える」なら選べます。",
            [
                (
                    "延ばす",
                    '{"o":"extend","t":"ACT-0604","u":1090,"k":["ACT-0214","ACT-0905","ACT-0604","ACT-1001"],"c":{"morning":2,"afternoon":2}}',
                ),
                (
                    "サケの遡上・採捕見学（月光川水系）を仁賀保高原のレンタサイクルに替える",
                    '{"o":"replace","t":"ACT-0905","x":"ACT-0604"}',
                ),
                ("あぽん西浜を旧青山本邸に替える", '{"o":"replace","t":"ACT-1001","x":"ACT-0809"}'),
                ("このままで", None),
            ],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [
            (
                "延ばす",
                "edit",
                '{"o":"extend","t":"ACT-0604","u":1090,"k":["ACT-0214","ACT-0905","ACT-0604","ACT-1001"],"c":{"morning":2,"afternoon":2}}',
            ),
            (
                "サケの遡上・採捕見学（月光川水系）を仁賀保高原のレンタサイクルに替える",
                "edit",
                '{"o":"replace","t":"ACT-0905","x":"ACT-0604"}',
            ),
            ("あぽん西浜を旧青山本邸に替える", "edit", '{"o":"replace","t":"ACT-1001","x":"ACT-0809"}'),
            ("このままで", "skip_question", None),
        ],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "add", "reason": "time_window_or_gate"}],
                    "reply": "今の時間（9:00〜16:44）では、仁賀保高原のレンタサイクルは入りません。終わりを18:10まで延ばせば入れられます。「延ばす」か「サケの遡上・採捕見学（月光川水系）を仁賀保高原のレンタサイクルに替える」なら選べます。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": '
                    '[{"op": "add", "reason": "time_window_or_gate"}], '
                    '"reply": '
                    '"今の時間（9:00〜16:44）では、仁賀保高原のレンタサイクルは入りません。終わりを18:10まで延ばせば入れられます。「延ばす」か「サケの遡上・採捕見学（月光川水系）を仁賀保高原のレンタサイクルに替える」なら選べます。", '
                    '"changed": false, "text": '
                    '"今の時間（9:00〜16:44）では、仁賀保高原のレンタサイクルは入りません。終わりを18:10まで延ばせば入れられます。「延ばす」か「サケの遡上・採捕見学（月光川水系）を仁賀保高原のレンタサイクルに替える」なら選べます。"}',
                }
            ],
        },
    },
    "more_twice_with_consent": {
        "note": "帰りを17:40ごろまで延ばして、あぽん西浜（屋内・日の入り後）を夕方に移し、午後に丸池様を入れました。日の入り（16:44）後に利用できる屋内施設がこの近くにほかに無いため、足せたのは1か所です。",
        "status": "partial",
        "changed": True,
        "applied": ["extend_evening", "more:1"],
        "not_applied": [("more", "time_window_or_gate")],
        "options": None,
        "acts": ["ACT-0214", "ACT-1001"],
        "edit": (
            "applied",
            "ops",
            "帰りを17:40ごろまで延ばして、あぽん西浜（屋内・日の入り後）を夕方に移し、午後に丸池様を入れました。日の入り（16:44）後に利用できる屋内施設がこの近くにほかに無いため、足せたのは1か所です。",
            [],
        ),
        "slots": [("ACT-0214", "13:50", "14:35", None), ("ACT-1001", "14:50", "16:50", None)],
        "actions": None,
        "day_checks": [
            ("DAY-CHECK-BEAR", "クマの出没は日によって変わります"),
            (
                "PLAN-EVENING",
                "日の入り（16:44）のあとは、屋内の施設だけにしています。帰りは暗い道の運転になるので、時間に余裕を。",
            ),
        ],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": [],
                "include": {"ACT-1001": "any"},
                "evening_until": 1060,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {"morning": 0, "afternoon": 2},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 780, "status": "confirmed"},
                "end_time": {"value": 1060, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "partial",
                    "applied": ["extend_evening", "more:1"],
                    "not_applied": [{"op": "more", "reason": "time_window_or_gate"}],
                    "reply": "帰りを17:40ごろまで延ばして、あぽん西浜（屋内・日の入り後）を夕方に移し、午後に丸池様を入れました。日の入り（16:44）後に利用できる屋内施設がこの近くにほかに無いため、足せたのは1か所です。",
                    "changed": True,
                }
            ],
            "history": [
                {"seq": 1, "kind": "set_condition", "target": "count_total", "reason": None, "change": "+1"},
                {"seq": 2, "kind": "set_condition", "target": "count_total", "reason": None, "change": "+1"},
                {
                    "seq": 3,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "partial",
                    "change": '{"status": "partial", "applied": ["extend_evening", "more:1"], '
                    '"not_applied": [{"op": "more", "reason": "time_window_or_gate"}], '
                    '"reply": '
                    '"帰りを17:40ごろまで延ばして、あぽん西浜（屋内・日の入り後）を夕方に移し、午後に丸池様を入れました。日の入り（16:44）後に利用できる屋内施設がこの近くにほかに無いため、足せたのは1か所です。", '
                    '"changed": true, "text": '
                    '"帰りを17:40ごろまで延ばして、あぽん西浜（屋内・日の入り後）を夕方に移し、午後に丸池様を入れました。日の入り（16:44）後に利用できる屋内施設がこの近くにほかに無いため、足せたのは1か所です。"}',
                },
            ],
        },
    },
    "lunch_options_stop_at_two": {
        "note": "お昼は鳥海温泉 遊楽里（日帰りプラン）のままです（温泉と個室休憩を食事と組み合わせた日帰りプランでひと息つけます）。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("set_lunch", "unchanged")],
        "options": ["遊楽里 7階「ラ・メール」", "サンセット十六羅漢の食堂"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "お昼は鳥海温泉 遊楽里（日帰りプラン）のままです（温泉と個室休憩を食事と組み合わせた日帰りプランでひと息つけます）。",
            [
                ("遊楽里 7階「ラ・メール」", '{"o":"lunch","t":"LUNCH-0010"}'),
                ("サンセット十六羅漢の食堂", '{"o":"lunch","t":"LUNCH-0009"}'),
            ],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [
            ("遊楽里 7階「ラ・メール」", "edit", '{"o":"lunch","t":"LUNCH-0010"}'),
            ("サンセット十六羅漢の食堂", "edit", '{"o":"lunch","t":"LUNCH-0009"}'),
        ],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "set_lunch", "reason": "unchanged"}],
                    "reply": "お昼は鳥海温泉 遊楽里（日帰りプラン）のままです（温泉と個室休憩を食事と組み合わせた日帰りプランでひと息つけます）。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], "not_applied": [{"op": '
                    '"set_lunch", "reason": "unchanged"}], "reply": "お昼は鳥海温泉 '
                    '遊楽里（日帰りプラン）のままです（温泉と個室休憩を食事と組み合わせた日帰りプランでひと息つけます）。", "changed": '
                    'false, "text": "お昼は鳥海温泉 '
                    '遊楽里（日帰りプラン）のままです（温泉と個室休憩を食事と組み合わせた日帰りプランでひと息つけます）。"}',
                }
            ],
        },
    },
    "scenic_lunch_takes_first_option": {
        "note": "お昼は移動と営業時間に合う道の駅象潟「ねむの丘」に替えました。",
        "status": "applied",
        "changed": True,
        "applied": ["set_lunch"],
        "not_applied": [],
        "options": ["道の駅象潟「ねむの丘」", "稲倉山荘（鉾立）"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "edit": (
            "applied",
            "ops",
            "お昼は移動と営業時間に合う道の駅象潟「ねむの丘」に替えました。",
            [
                ("道の駅象潟「ねむの丘」", '{"o":"lunch","t":"LUNCH-0001"}'),
                ("稲倉山荘（鉾立）", '{"o":"lunch","t":"LUNCH-0003"}'),
            ],
        ),
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "12:05", "13:05", ("LUNCH-0001", False)),
            ("ACT-1001", "13:25", "15:25", None),
        ],
        "actions": [
            ("道の駅象潟「ねむの丘」", "edit", '{"o":"lunch","t":"LUNCH-0001"}'),
            ("稲倉山荘（鉾立）", "edit", '{"o":"lunch","t":"LUNCH-0003"}'),
        ],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": [],
                "include": {"ACT-0214": "any", "ACT-0905": "any", "ACT-1001": "any"},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": "LUNCH-0001",
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 30,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "applied",
                    "applied": ["set_lunch"],
                    "not_applied": [],
                    "reply": "お昼は移動と営業時間に合う道の駅象潟「ねむの丘」に替えました。",
                    "changed": True,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "applied",
                    "change": '{"status": "applied", "applied": ["set_lunch"], '
                    '"not_applied": [], "reply": '
                    '"お昼は移動と営業時間に合う道の駅象潟「ねむの丘」に替えました。", "changed": true, '
                    '"text": "お昼は移動と営業時間に合う道の駅象潟「ねむの丘」に替えました。"}',
                }
            ],
        },
    },
    "lunch_search_extra_when_plan_has_no_lunch": {
        "note": "この時間に寄れるお昼の場所がないため、お弁当を持っていく案があります。この近くで体験と結びついたお昼の場所はほかに見つかりませんでした（お弁当を持っていく案もあります）。",
        "status": "offered",
        "changed": False,
        "applied": [],
        "not_applied": [("set_lunch", "unchanged")],
        "options": ["お弁当を持っていく"],
        "acts": ["ACT-1001"],
        "edit": (
            "offered",
            "ops",
            "この時間に寄れるお昼の場所がないため、お弁当を持っていく案があります。この近くで体験と結びついたお昼の場所はほかに見つかりませんでした（お弁当を持っていく案もあります）。",
            [("お弁当を持っていく", '{"o":"lunch","t":"packed"}')],
        ),
        "slots": [("ACT-1001", "13:50", "15:50", None)],
        "actions": [("お弁当を持っていく", "edit", '{"o":"lunch","t":"packed"}')],
        "day_checks": [],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 780, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [
                {
                    "status": "offered",
                    "applied": [],
                    "not_applied": [{"op": "set_lunch", "reason": "unchanged"}],
                    "reply": "この時間に寄れるお昼の場所がないため、お弁当を持っていく案があります。この近くで体験と結びついたお昼の場所はほかに見つかりませんでした（お弁当を持っていく案もあります）。",
                    "changed": False,
                }
            ],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "ops",
                    "reason": "offered",
                    "change": '{"status": "offered", "applied": [], '
                    '"not_applied": [{"op": "set_lunch", "reason": '
                    '"unchanged"}], "reply": '
                    '"この時間に寄れるお昼の場所がないため、お弁当を持っていく案があります。この近くで体験と結びついたお昼の場所はほかに見つかりませんでした（お弁当を持っていく案もあります）。", '
                    '"changed": false, "text": '
                    '"この時間に寄れるお昼の場所がないため、お弁当を持っていく案があります。この近くで体験と結びついたお昼の場所はほかに見つかりませんでした（お弁当を持っていく案もあります）。"}',
                }
            ],
        },
    },
    "run_edit_morning_move_when_start_is_afternoon": {
        "status": "refused",
        "reason": "time_window",
        "text": "出発が13:00なので、午前の時間がありません。",
        "options": [("このままで", None)],
        "question": ["このままで"],
        "acts": ["ACT-1001"],
        "slots": [("ACT-1001", "13:50", "15:50", None)],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 780, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "move:ACT-1001",
                    "reason": "refused",
                    "change": '{"reason": "time_window", "options": '
                    '["このままで"], "text": '
                    '"出発が13:00なので、午前の時間がありません。"}',
                }
            ],
        },
    },
    "run_edit_closed_activity_gives_rule_reason": {
        "status": "refused",
        "reason": "closed",
        "text": "土日だけの営業です。",
        "options": [("このままで", None)],
        "question": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "add:ACT-0811",
                    "reason": "refused",
                    "change": '{"reason": "closed", "options": ["このままで"], "text": "土日だけの営業です。"}',
                }
            ],
        },
    },
    "run_edit_unknown_activity": {
        "status": "refused",
        "reason": "not_found",
        "text": "その体験を見つけられませんでした。",
        "options": [("このままで", None)],
        "question": ["このままで"],
        "acts": ["ACT-0214", "ACT-0905", "ACT-1001"],
        "slots": [
            ("ACT-0214", "9:50", "10:35", None),
            ("ACT-0905", "10:45", "11:45", None),
            (None, "11:50", "12:50", ("LUNCH-0005", False)),
            ("ACT-1001", "13:00", "15:00", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [("DAY-CHECK-BEAR", "クマの出没は日によって変わります")],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 540, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "add:ACT-9999",
                    "reason": "refused",
                    "change": '{"reason": "not_found", "options": ["このままで"], "text": '
                    '"その体験を見つけられませんでした。"}',
                }
            ],
        },
    },
    "run_edit_add_to_empty_plan_with_travel_note": {
        "status": "offered",
        "reason": "travel",
        "text": "移動に50分かかるため入りません。終わりを17:30まで延ばせば、午後に丸池様を入れられます。延ばしますか？",
        "options": [
            ("延ばす", '{"o":"extend","t":"ACT-0214","u":1050,"k":["ACT-0214"],"c":{"morning":0,"afternoon":1}}'),
            ("このままで", None),
        ],
        "question": ["延ばす", "このままで"],
        "acts": [],
        "slots": [],
        "actions": [
            (
                "延ばす",
                "edit",
                '{"o":"extend","t":"ACT-0214","u":1050,"k":["ACT-0214"],"c":{"morning":0,"afternoon":1}}',
            ),
            ("このままで", "skip_question", None),
        ],
        "day_checks": [],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 900, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "add:ACT-0214",
                    "reason": "offered",
                    "change": '{"reason": "travel", "options": ["延ばす", '
                    '"このままで"], "text": '
                    '"移動に50分かかるため入りません。終わりを17:30まで延ばせば、午後に丸池様を入れられます。延ばしますか？"}',
                }
            ],
        },
    },
    "run_edit_add_one_replacement_not_verified": {
        "status": "refused",
        "reason": "time_window",
        "text": "今の時間（8:00〜16:44）では、元滝伏流水は入りません。",
        "options": [("このままで", None)],
        "question": ["このままで"],
        "acts": ["ACT-0106", "ACT-1002", "ACT-0216"],
        "slots": [
            ("ACT-0106", "8:45", "9:45", None),
            ("ACT-1002", "10:10", "11:40", None),
            (None, "11:40", "12:40", ("LUNCH-0001", False)),
            ("ACT-0216", "12:55", "15:55", None),
        ],
        "actions": [("このままで", "skip_question", None)],
        "day_checks": [
            ("CONS-05", "屋外のプログラムでは、ゴミの全量持ち帰りが原則です"),
            ("DAY-CHECK-BEAR", "クマの出没は日によって変わります"),
        ],
        "state": {
            "origin": {
                "kind": "station",
                "ref": "ORG-0006",
                "label": "道の駅おおうち「ぽぽろっこ」",
                "lat": 39.4430244,
                "lon": 140.0894962,
                "status": "confirmed",
                "return_trip": True,
            },
            "destination": None,
            "pending_date_choices": [],
            "day": {
                "edit_area": None,
                "edit_protected": None,
                "include": {},
                "evening_until": None,
                "want_tags": [],
                "addon": None,
                "pace": None,
                "counts": {},
                "period_tags": {},
                "lunch_position": None,
                "lunch_near": None,
                "lunch_spot": None,
                "lunch_packed": False,
                "lunch_skip": False,
                "lunch_search_extra": 0,
            },
            "intake": False,
            "version": 1,
            "child_count": None,
            "conditions": {
                "visit_date": {"value": "2026-10-29", "status": "confirmed"},
                "party_size": {"value": 3, "status": "confirmed"},
                "youngest": {"value": "none", "status": "default"},
                "has_75plus": {"value": False, "status": "default"},
                "has_car": {"value": True, "status": "confirmed"},
                "pets": {"value": False, "status": "default"},
                "wheelchair": {"value": False, "status": "default"},
                "effort": {"value": "normal", "status": "default"},
                "start_time": {"value": 480, "status": "confirmed"},
                "end_time": {"value": None, "status": "default"},
            },
            "interests": {"onsen": {"mean": 2.0, "n": 1.0, "status": "confirmed", "avoid": False, "evidence": None}},
            "values": {},
            "chosen_values": [],
            "weather_mode": "auto",
            "dismissed": [],
            "pinned": {},
            "focus": None,
            "difficulty_cap": None,
            "excluded_areas": [],
            "prompted_avoid": [],
            "prompted_time": False,
            "asked": [],
            "peak_first": None,
            "avoid_previous": None,
            "previous_activities": [],
            "learned": {},
            "weather_sig": "d6029b85855d",
            "edits": [],
            "history": [
                {
                    "seq": 1,
                    "kind": "edit",
                    "target": "add_one:ACT-0106",
                    "reason": "refused",
                    "change": '{"reason": "time_window", "options": ["このままで"], '
                    '"text": "今の時間（8:00〜16:44）では、元滝伏流水は入りません。"}',
                }
            ],
        },
    },
}
# END EXPECTED


# 条件だけ受け取り、行程が変わらなかったとき、返答がそれを言う

EVENING_OPS = [
    [op("extend_evening")],
    [op("more"), op("extend_evening")],
    [op("fewer")],
    [op("set_lunch")],
    [op("add", kind="sea")],
]


@pytest.mark.parametrize(
    "ops, text", [([op("extend_evening")], ""), *((ops, "遅くなってもいい") for ops in EVENING_OPS)]
)
def test_evening_condition_without_plan_change_is_stated(d, ops, text):
    """行程が同じで夕方まで可だけが変わる直しは、applied のまま、受け取った条件と「行程はそのまま」を両方言い、次の「もっと」に使える。"""
    t = turn(d, text=text)
    result = pe.run_plan_edit(ops, t)
    same = [(s.activity_id, s.start, s.end) for s in result.slots] == [(s.activity_id, s.start, s.end) for s in d.slots]
    evening = result.plan_state.day.evening_until
    assert same and result.edit_result["changed"] and evening
    assert result.edit_result["status"] == "applied"
    assert f"帰りを{evening // 60}:{evening % 60:02}までにしました。" in result.change_note
    assert "そのままです" in result.change_note
    assert t.edit.text == result.change_note


def test_evening_condition_without_plan_change_in_english(d):
    t = turn(d, lang="en")
    result = pe.run_plan_edit([op("extend_evening")], t)
    assert result.edit_result["status"] == "applied"
    assert result.change_note.startswith("Set return to 21:30. The itinerary and times stay the same.")


def test_evening_condition_is_used_by_the_next_more(a):
    first = pe.run_plan_edit([op("extend_evening")], turn(a, text="遅くなってもいい"))
    assert first.plan_state.day.evening_until == 1290
    after = pe.run_plan_edit([op("more")], turn(first, text="もっと"))
    plain = pe.run_plan_edit([op("more")], turn(a, text="もっと"))
    assert len(activities(after)) > len(activities(plain))


@pytest.mark.parametrize("name", sorted(CASES))
def test_branch(name, request, monkeypatch):
    shown = request.getfixturevalue(CASES[name].__code__.co_varnames[0])
    assert CASES[name](shown, monkeypatch) == EXPECTED[name]
