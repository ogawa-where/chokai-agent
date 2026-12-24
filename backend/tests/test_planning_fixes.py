"""ライブ試験後の修正（docs/21 §13.5）の回帰テスト。

1. 飛島は船でしか行けない（体験の規則に関係なく航路で判定）
2. 車椅子: 屋外で可否が不明なものは除外、屋内は注意
3. 一番弱い人に合わせる（75歳以上・未就学 → 体力「らく」を推定）
4. 曜日・休業日の除外理由
5. 雨の日版が湧水めぐり1件にならない
6. 午前が「自由時間」のプランより、点が同じで午前が埋まったプランを採る
"""
from __future__ import annotations

import dataclasses
from datetime import date as Date
from datetime import timedelta

from planning_fakes import NOW, fair, rain, state

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Interest, PlanAction
from app.usecases.planning.core.assemble import assemble
from app.usecases.planning.core.gates import evaluate
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.verify import verify_plan
from app.usecases.planning.run.engine import plan

D = get_planning_data()
TOBISHIMA_SITES = {s.id for s in D.sites.values() if s.area == "tobishima"}
TOBISHIMA_ACTS = [a.id for a in D.activities.values() if set(a.site_ids) & TOBISHIMA_SITES]


def ev(aid: str, day: Date, w=None, rain_mode: bool = False, data=D, act=None, **cond):
    ctx = PlanContext.build(data, state(day, **cond), NOW, w if w is not None else fair(day))
    return evaluate(act or data.activities[aid], ctx, rain_mode=rain_mode)


def blocked_by(e) -> str | None:
    return e.block.rule.id if e.block else None


def notice_ids(e) -> set[str]:
    ids = {h.rule.id for h in e.notices}
    for hits in e.placements.values():
        ids |= {h.rule.id for h in hits}
    return ids


def liked(st, *tags):
    for t in tags:
        st.interests[t] = Interest(mean=2.0, n=2.0, status="confirmed")
    return st


def only_area(st, area: str):
    st.excluded_areas = [a for a in D.areas if a != area]
    return st


# --- 1. 飛島 ----------------------------------------------------------------


def _with_ferry(start: str, end: str, status: str = "operating"):
    """航路が運航中（期間 start〜end）のデータ。"""
    svcs = []
    for s in D.services:
        if s["mode"] == "ferry":
            s = {**s, "status": status, "season": [{"year": int(start[:4]), "start": start, "end": end}]}
        svcs.append(s)
    return dataclasses.replace(D, services=svcs)


def test_tobishima_activities_found():
    assert TOBISHIMA_ACTS and "ACT-0602" in TOBISHIMA_ACTS
    # 飛島の場所はどの体験でも代表点（最初の場所）。2番目以降に飛島を含む体験は無い
    for aid in TOBISHIMA_ACTS:
        assert D.activities[aid].site_ids[0] in TOBISHIMA_SITES


def test_tobishima_ferry2_applies_without_rule_id_with_or_without_car():
    act = D.activities["ACT-0602"]  # レンタサイクル（gating_rule_ids に FERRY-2 が無い）
    assert "GATE-FERRY-2" not in act.rule_ids
    for car in (True, False):
        assert blocked_by(ev("ACT-0602", Date(2026, 10, 20), has_car=car)) == "GATE-FERRY-2"
        assert blocked_by(ev("ACT-0602", Date(2027, 2, 10), has_car=car)) == "GATE-FERRY-2"


def test_tobishima_blocked_when_ferry_not_confirmed():
    # 9月: FERRY-2 の月ではないが、航路の運航（status=unconfirmed、期間は 8/31 まで）を確認できない
    for car in (True, False):
        e = ev("ACT-0602", Date(2026, 9, 10), has_car=car)
        assert blocked_by(e) == "PLAN-FERRY-UNCONFIRMED"
        r = e.block.rule
        assert r.level == "stop" and r.check_link_id == "tobishima_ferry"
        assert "飛島への定期航路の運航をデータで確認できません" in r.what
        assert "酒田市定期航路事業所" in r.do
    # 運航中でも、期間の外なら同じ
    data = _with_ferry("2027-05-01", "2027-08-31")
    assert blocked_by(ev("ACT-0602", Date(2027, 9, 10), data=data)) == "PLAN-FERRY-UNCONFIRMED"
    # 期間内でも status が operating でなければ同じ（実データの状態）
    data = _with_ferry("2027-05-01", "2027-09-30", status="unconfirmed")
    assert blocked_by(ev("ACT-0602", Date(2027, 9, 10), data=data)) == "PLAN-FERRY-UNCONFIRMED"


def test_tobishima_ok_when_ferry_operating_and_ferry1_attached():
    data = _with_ferry("2027-05-01", "2027-09-30")
    day = Date(2027, 9, 10)
    act = dataclasses.replace(data.activities["ACT-0602"],
                              rule_ids=tuple(r for r in data.activities["ACT-0602"].rule_ids if r != "GATE-FERRY-1"))
    e = ev("ACT-0602", day, data=data, act=act)
    assert e.block is None
    assert "GATE-FERRY-1" in notice_ids(e)  # 体験の規則に無くても航路の注意は付く


def test_tobishima_area_hint_plan_has_no_tobishima_and_explains():
    day = Date(2026, 10, 20)
    for car in (True, False):
        p = plan(only_area(state(day, has_car=car), "tobishima"), NOW, fair(day))
        assert not [s for s in p.slots if s.activity_id in TOBISHIMA_ACTS]
        # 地域を飛島に絞ったので、入れなかった理由は飛島の体験が先に出る
        assert p.excluded and p.excluded[0].activity_id in TOBISHIMA_ACTS
        assert p.excluded[0].reason.rule_id == "GATE-FERRY-2"
        assert any("飛島" in n for n in p.notes)


def test_no_tobishima_in_any_plan_sep_to_mar():
    day = Date(2026, 9, 1)
    while day <= Date(2027, 3, 31):
        for car in (True, False):
            p = plan(only_area(state(day, has_car=car), "tobishima"), NOW, fair(day))
            assert not [s for s in p.slots if s.activity_id in TOBISHIMA_ACTS], (day, car)
        day += timedelta(days=9)


# --- 2. 車椅子 ---------------------------------------------------------------


def test_wheelchair_unknown_outdoor_blocked_indoor_caution():
    day = Date(2026, 10, 12)
    e = ev("ACT-0106", day, wheelchair=True)  # 元滝（屋外・unknown）
    assert blocked_by(e) == "PLAN-WHEELCHAIR-UNKNOWN"
    assert e.block.rule.level == "stop" and "車椅子で回れるかをデータで確認できません" in e.block.rule.what
    e = ev("ACT-1002", day, wheelchair=True)  # ねむの丘の温泉（屋内・unknown）
    assert e.block is None and "GATE-MOBILITY-2" in notice_ids(e)
    assert blocked_by(ev("ACT-0205", day, wheelchair=True)) == "GATE-MOBILITY-1"  # not_accessible
    e = ev("ACT-0216", day, wheelchair=True)  # 九十九島（partial）
    assert e.block is None and "PLAN-WHEELCHAIR-PARTIAL" in notice_ids(e)
    # 車椅子でなければ何も変わらない
    assert ev("ACT-0106", day).block is None


def test_wheelchair_plan_has_no_unverified_outdoor():
    for day in (Date(2026, 10, 12), Date(2026, 10, 17), Date(2026, 10, 24)):
        p = plan(state(day, wheelchair=True), NOW, fair(day))
        for s in p.slots:
            if not s.activity_id:
                continue
            a = D.activities[s.activity_id]
            wc = (a.raw.get("accessibility") or {}).get("wheelchair", "unknown")
            assert wc != "not_accessible"
            assert not (wc == "unknown" and a.indoor_outdoor != "indoor"), (day, a.id)
            if wc == "unknown":
                ids = {n.rule_id for n in s.notices} | {i for n in s.notices for i in n.merged_rule_ids} | {
                    n.rule_id for n in p.day_checks if s.no in n.applies_to}
                assert "GATE-MOBILITY-2" in ids, (day, a.id)


# --- 3. 一番弱い人に合わせる ---------------------------------------------------


def _effort(p):
    a = next(x for x in p.assumptions if x.key == "effort")
    return p.plan_state.conditions.effort, a


def test_weakest_member_sets_easy_inferred():
    day = Date(2026, 10, 13)
    for cond in ({"has_75plus": True}, {"youngest": "preschool"}):
        p = plan(state(day, **cond), NOW, fair(day))
        e, a = _effort(p)
        assert (e.value, e.status) == ("easy", "inferred"), cond
        assert a.inferred and a.value_label.startswith("らく")
        for s in p.slots:
            if s.activity_id:
                act = D.activities[s.activity_id]
                assert act.fitness <= 2 and act.difficulty <= 1


def test_weakest_member_never_overrides_user_effort():
    day = Date(2026, 10, 13)
    p = plan(state(day, has_75plus=True, effort="normal"), NOW, fair(day))
    e, a = _effort(p)
    assert (e.value, e.status) == ("normal", "confirmed") and not a.inferred


def test_weakest_member_no_effect_without_weak_member():
    day = Date(2026, 10, 13)
    e, _ = _effort(plan(state(day, youngest="elementary_low"), NOW, fair(day)))
    assert (e.value, e.status) == ("normal", "default")


def test_weakest_member_reverts_when_condition_removed():
    day = Date(2026, 10, 13)
    p1 = plan(state(day, has_75plus=True), NOW, fair(day))
    assert p1.plan_state.conditions.effort.value == "easy"
    p2 = plan(p1.plan_state, NOW, fair(day), PlanAction(kind="set_condition", key="has_75plus", value=False))
    e, _ = _effort(p2)
    assert (e.value, e.status) == ("normal", "default")


# --- 4. 曜日・休業日の除外理由 -----------------------------------------------------


def test_weekdays_only_reason():
    sat = Date(2026, 10, 17)
    e = ev("ACT-0411", sat)  # 天寿酒造（月〜金のみ）
    assert blocked_by(e) == "PLAN-SEASON"
    assert e.block.text_what == "この体験は平日（月〜金）のみです"
    # カヤック（日曜のみ・6/11〜9/20）: 窓の中の土曜は曜日の理由、窓の外は期間の外のまま
    e = ev("ACT-0302", Date(2027, 7, 10), party_size=2)
    assert blocked_by(e) == "PLAN-SEASON" and e.block.text_what == "この体験は日曜のみです"
    e = ev("ACT-0302", Date(2026, 10, 18))
    assert blocked_by(e) == "PLAN-SEASON" and e.block.text_what == "この日は、体験の期間の外です"


def test_weekdays_only_reason_in_payload():
    p = plan(liked(state(Date(2026, 10, 17)), "food"), NOW, fair(Date(2026, 10, 17)))
    x = next((x for x in p.excluded if x.activity_id == "ACT-0411"), None)
    assert x is not None and "平日（月〜金）のみ" in x.reason.text


def test_closed_weekday_reason():
    wed = Date(2026, 10, 14)
    e = ev("ACT-0707", wed)  # そば打ち（水曜休み）
    assert blocked_by(e) == "PLAN-HOURS-CLOSED" and e.block.text_what == "水曜は休みです"
    e = ev("ACT-0702", Date(2026, 10, 19))  # ポニー（月・火休み、祝日なら翌日）
    assert blocked_by(e) == "PLAN-HOURS-CLOSED" and e.block.text_what == "月・火曜（祝日の場合は翌日）は休みです"
    e = ev("ACT-0811", wed)  # 歴史民俗学習館（土日のみ開館）
    assert blocked_by(e) == "PLAN-HOURS-CLOSED" and e.block.text_what == "土日だけの営業です"
    e = ev("ACT-1001", Date(2026, 10, 26))  # あぽん西浜（第2・第4月曜休み）
    assert blocked_by(e) == "PLAN-HOURS-CLOSED" and e.block.text_what == "第2月曜・第4月曜は休みです"
    e = ev("ACT-0809", Date(2026, 10, 13))  # 旧青山本邸（月曜休み・祝日なら翌日）。10/12 は祝日
    assert blocked_by(e) == "PLAN-HOURS-CLOSED" and e.block.text_what == "祝日の翌日（振替の休み）です"


# --- 5. 雨の日版 -----------------------------------------------------------------


def test_rain_plan_uses_indoor_items_and_is_full():
    day = Date(2026, 10, 14)  # 水曜・雨
    p = plan(state(day), NOW, rain(day))
    assert p.mode == "rain"
    acts = [D.activities[s.activity_id] for s in p.slots if s.activity_id]
    assert acts and sum(a.dmax or 60 for a in acts) >= 150, [a.title for a in acts]
    assert any(a.weather <= 1 for a in acts)
    # 雨の中の3〜6時間の屋外（湧水めぐり）は入れない
    assert "ACT-0907" not in {a.id for a in acts}
    assert blocked_by(ev("ACT-0907", day, rain(day), rain_mode=True)) == "PLAN-RAIN-MODE"
    assert all(a.weather <= 1 or (a.weather == 2 and a.difficulty <= 1 and a.band <= 2) for a in acts)


# --- 6. 午前の自由時間 -------------------------------------------------------------


def test_morning_not_empty_when_equal_alternative_exists():
    day = Date(2026, 10, 17)
    st = liked(state(day, party_size=1, effort="hard"), "mountain")
    p = plan(st, NOW, fair(day))
    morning = [s for s in p.slots if s.slot == "morning"]
    assert morning and morning[0].kind == "activity", [(s.slot, s.title) for s in p.slots]


def test_morning_fill_keeps_score_and_verifies():
    day = Date(2026, 10, 17)
    st = liked(state(day, party_size=1, effort="hard"), "mountain")
    ctx = PlanContext.build(D, st, NOW, fair(day))
    res = assemble(ctx, {}, [], verify_plan)
    assert res.plan is not None and not verify_plan(res.plan, ctx)
    assert any(it.act for it in res.plan.items if it.start == 0)


def test_pets_with_no_plan_offers_no_pets_chip():
    """犬連れで1件も組めないとき、「ペットを連れずに」を出し、押すと組めるようになる。"""
    from app.schemas.plan import PlanAction
    from app.usecases.planning.run.engine import plan as plan_fn

    d = Date(2026, 10, 18)
    p = plan_fn(state(d, pets=True), NOW, fair(d))
    if any(s.kind == "activity" for s in p.slots):
        return  # 同伴できる体験がデータに増えたら、このテストの前提は成り立たない
    assert p.chips[0].id == "no_pets"
    p2 = plan_fn(p.plan_state, NOW, fair(d), PlanAction(kind="chip", chip_id="no_pets"))
    assert any(s.kind == "activity" for s in p2.slots)
