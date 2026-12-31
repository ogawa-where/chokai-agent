"""プランの編集で、「減らす」・追加の案の数・お昼の組み直しと案の出し方の分岐を固定するテスト。
1 か所だけのときの減らす、最初の組み直しでお昼を失ったときの再探索、案が 3 つあっても 2 つを見せること、同意つきの「もっと」、お昼の案の数と景色のお昼を比べる。
いまの出力をそのまま期待値にした特性化テストで、意図した仕様の確認ではなく変化の検知が目的。"""

from dataclasses import replace

import pytest

from app.schemas.plan import Dismissed
from app.usecases.planning.run import edit_build_stages, engine
from tests.planning.edit_branch_harness import a, b, case_registry, edit, op
from tests.support.planning_fakes import D

CASES, case = case_registry()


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


@case
def add_with_three_options_shows_two(a, mp):
    return edit(a, [op("add", target="ACT-0604")])


@case
def more_twice_with_consent(b, mp):
    return edit(b, [op("more", count=2), op("extend_evening")])


@case
def lunch_options_stop_at_two(a, mp):
    return edit(a, [op("set_lunch")])


@case
def scenic_lunch_takes_first_option(a, mp):
    mp.setattr(edit_build_stages, "on_route", lambda *args, **kw: True)
    return edit(a, [op("set_lunch")], text="景色のいいお昼にして")


@case
def lunch_search_extra_when_plan_has_no_lunch(b, mp):
    return edit(b, [op("set_lunch")])


# BEGIN EXPECTED
EXPECTED = {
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
}
# END EXPECTED


@pytest.mark.parametrize("name", sorted(CASES))
def test_branch(name, request, monkeypatch):
    shown = request.getfixturevalue(CASES[name].__code__.co_varnames[0])
    assert CASES[name](shown, monkeypatch) == EXPECTED[name]
