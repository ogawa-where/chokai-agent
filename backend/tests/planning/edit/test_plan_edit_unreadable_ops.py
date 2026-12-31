"""プランの編集で、操作が読み取れない・すでに満たしている場合の分岐を固定するテスト。
対象は `_run_plan_edit`（表示中のプランが無い、種類・対象・置き換え先・期間が解決できない、夕方延長と時刻・追加の組み合わせ）で、
どれもプランを変えずに返す理由と案を比べる。いまの出力をそのまま期待値にした特性化テストで、意図した仕様の確認ではなく変化の検知が目的。"""

import pytest

from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run import plan_edit as pe
from tests.planning.edit_branch_harness import a, case_registry, edit, op
from tests.support.edit_engine_inputs import DAY, NOW
from tests.support.planning_fakes import fair

CASES, case = case_registry()


def test_no_shown_plan_raises():
    with pytest.raises(ValueError, match="A shown plan is required"):
        pe._run_plan_edit([op("fewer")], PlanTurn(user_text="", now=NOW, weather=fair(DAY, now=NOW)))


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


# BEGIN EXPECTED
EXPECTED = {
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
}
# END EXPECTED


@pytest.mark.parametrize("name", sorted(CASES))
def test_branch(name, request, monkeypatch):
    shown = request.getfixturevalue(CASES[name].__code__.co_varnames[0])
    assert CASES[name](shown, monkeypatch) == EXPECTED[name]
