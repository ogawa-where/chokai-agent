"""プランの編集で、施設の種類（屋内・海・滝）を指定した追加・置き換えの分岐を固定するテスト。
好みの並べ替え、海が閉まっているとき（日本語・英語）、1 か所だけのプランでの置き換え、滝の対象の保護を、返答・状態・行程まで比べる。
いまの出力をそのまま期待値にした特性化テストで、意図した仕様の確認ではなく変化の検知が目的。"""

from types import SimpleNamespace

import pytest

from tests.planning.edit_branch_harness import a, b, case_registry, edit, op, patch_evaluate

CASES, case = case_registry()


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


@case
def replace_by_the_sea_when_single_stop(b, mp):
    return edit(b, [op("replace", kind="sea", target="1")])


@case
def add_by_the_sea_text(a, mp):
    return edit(a, [], text="海の近くを入れて")


@case
def replace_waterfall_target_protected(a, mp):
    return edit(a, [op("replace", kind="waterfall", target="1")])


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
}
# END EXPECTED


@pytest.mark.parametrize("name", sorted(CASES))
def test_branch(name, request, monkeypatch):
    shown = request.getfixturevalue(CASES[name].__code__.co_varnames[0])
    assert CASES[name](shown, monkeypatch) == EXPECTED[name]
