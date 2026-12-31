"""プランの編集で、出発・終了時刻の変更が通らない場合の分岐を固定するテスト。
条件で断られる出発時刻、条件の適用が例外になる場合、終了が早すぎてプランを保つ場合（日本語・英語・固定した 1 か所あり）、出発が遅すぎる場合を、返答・状態・行程まで比べる。
いまの出力をそのまま期待値にした特性化テストで、意図した仕様の確認ではなく変化の検知が目的。"""

import pytest

from app.usecases.planning.run import edit_apply_ops
from tests.planning.edit_branch_harness import a, case_registry, edit, op

CASES, case = case_registry()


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


# BEGIN EXPECTED
EXPECTED = {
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
}
# END EXPECTED


@pytest.mark.parametrize("name", sorted(CASES))
def test_branch(name, request, monkeypatch):
    shown = request.getfixturevalue(CASES[name].__code__.co_varnames[0])
    assert CASES[name](shown, monkeypatch) == EXPECTED[name]
