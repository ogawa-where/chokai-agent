"""ボタンの操作（EditSpec）を適用する `run_edit` の分岐を固定するテスト。
午後出発のプランの午前への移動、閉まっている体験の追加、存在しない体験、体験が入らないプランへの追加（移動の注記つき）、1 つ足しても検証を通らない場合を、結果の状態・理由・文面・行程まで比べる。
いまの出力をそのまま期待値にした特性化テストで、意図した仕様の確認ではなく変化の検知が目的。"""

import pytest

from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import EditSpec
from app.usecases.planning.run import plan_edit as pe
from tests.planning.edit_branch_harness import _tail, a, b, c, case_registry, d
from tests.support.edit_engine_inputs import DAY, NOW
from tests.support.planning_fakes import D, fair

CASES, case = case_registry()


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


@pytest.mark.parametrize("name", sorted(CASES))
def test_branch(name, request, monkeypatch):
    shown = request.getfixturevalue(CASES[name].__code__.co_varnames[0])
    assert CASES[name](shown, monkeypatch) == EXPECTED[name]
