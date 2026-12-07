"""T1 判定する規則ごとの正しさ（docs/21 §9.1）。GATE-VOL-2 は独立のテストを持つ（12編 3.2 の誤り対策）。

各テストは evaluate()（1件の判定）を直接呼ぶ。気象は作り物、現在時刻は固定。
"""
from __future__ import annotations

import dataclasses
from datetime import date as Date
from datetime import datetime, timedelta

from planning_fakes import NOW, fair, rain, state, unknown, volcano, warning_all

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.gates import evaluate, season_check
from app.usecases.planning.core.plan_context import PlanContext

D = get_planning_data()


def ev(aid: str, day: Date, w=None, now: datetime = NOW, rain_mode: bool = False, data=D, act=None, **cond):
    st = state(day, **cond)
    ctx = PlanContext.build(data, st, now, w if w is not None else fair(day, now=now))
    return evaluate(act or data.activities[aid], ctx, rain_mode=rain_mode)


def blocked_by(e) -> str | None:
    return e.block.rule.id if e.block else None


def notice_ids(e) -> set[str]:
    ids = {h.rule.id for h in e.notices}
    for hits in e.placements.values():
        ids |= {h.rule.id for h in hits}
    return ids


# --- ③ 火山 -----------------------------------------------------------------

AUG = Date(2027, 8, 20)
OCT = Date(2026, 10, 14)


def test_gate_vol_2_level2_removes_summit_mountain_and_hiking_keeps_foothill():
    """独立のテスト: レベル2で山上（summit・mountain）と登山を除外し、山麓は残す。"""
    w = volcano(AUG, level=2)
    assert blocked_by(ev("ACT-0104", AUG, w, effort="hard")) == "GATE-VOL-2"  # 御浜（summit）
    assert blocked_by(ev("ACT-0407", AUG, w)) == "GATE-VOL-2"  # 竜ヶ原湿原（mountain）
    # ブルーライン・鉾立ビジターセンターは有効期限（2027-03-31）の内側の日で見る
    w = volcano(OCT, level=2)
    assert blocked_by(ev("ACT-0605", OCT, w)) == "GATE-VOL-2"  # ブルーライン（mountain）
    assert blocked_by(ev("ACT-0904", OCT, w)) == "GATE-VOL-2"  # 鉾立ビジターセンター（mountain・屋内でも）
    assert blocked_by(ev("ACT-0605", OCT, volcano(OCT, level=1))) is None
    # 山麓・海辺・町は残す（レベル3からではなく、2で山上を止める）
    for aid in ("ACT-0205", "ACT-0106", "ACT-0214", "ACT-0216", "ACT-1001"):
        assert blocked_by(ev(aid, AUG, w)) is None, aid
    # レベル1では山上も残る
    assert blocked_by(ev("ACT-0407", AUG, volcano(AUG, level=1))) is None


def test_gate_vol_3_and_4():
    assert blocked_by(ev("ACT-0407", AUG, volcano(AUG, level=3))) == "GATE-VOL-3"
    assert blocked_by(ev("ACT-0205", AUG, volcano(AUG, level=3))) is None
    w4 = volcano(AUG, level=4)
    for aid in ("ACT-0205", "ACT-1001", "ACT-0809"):
        assert blocked_by(ev(aid, AUG, w4)) == "GATE-VOL-4"


def test_volcano_unknown_adds_check_on_mountain_only():
    e = ev("ACT-0407", AUG, unknown())
    assert e.block is None and "PLAN-VOL-UNKNOWN" in notice_ids(e)
    assert "PLAN-VOL-UNKNOWN" not in notice_ids(ev("ACT-0214", AUG, unknown()))


# --- ④ 気象 -----------------------------------------------------------------


def _today(day: Date) -> datetime:
    return datetime(day.year, day.month, day.day, 7, 0, tzinfo=JST)


def test_gate_wx_1_special_warning_blocks_everything():
    day = AUG
    w = warning_all(day, level="special", now=_today(day))
    for aid in ("ACT-0214", "ACT-1001", "ACT-0809"):
        assert blocked_by(ev(aid, day, w, now=_today(day))) == "GATE-WX-1"


def test_gate_wx_2_warning_blocks_outdoor_l2_w3_water_only():
    day = AUG
    now = _today(day)
    w = warning_all(day, now=now)
    assert blocked_by(ev("ACT-0205", day, w, now=now)) == "GATE-WX-2"  # L2 の屋外
    assert blocked_by(ev("ACT-0301", day, w, now=now)) == "GATE-WX-2"  # 水上
    assert blocked_by(ev("ACT-0214", day, w, now=now)) is None  # L1・W2 の短い散策
    assert blocked_by(ev("ACT-1001", day, w, now=now)) is None  # 屋内


def test_warnings_apply_only_to_today_and_tomorrow():
    day = AUG
    now = _today(day) - timedelta(days=5)
    assert blocked_by(ev("ACT-0205", day, warning_all(day, now=now), now=now)) is None


def test_gate_wx_3_and_4_advisory():
    day = AUG
    now = _today(day)
    w = warning_all(day, level="advisory", now=now)
    assert blocked_by(ev("ACT-0104", day, w, now=now, effort="hard")) == "GATE-WX-3"
    e = ev("ACT-0205", day, w, now=now)
    assert e.block is None and "GATE-WX-4" in notice_ids(e)


def test_warnings_unknown_adds_check_for_today():
    day = OCT
    now = _today(day)
    e = ev("ACT-0605", day, unknown(now=now), now=now)  # 山上（mountain）
    assert e.block is None and "PLAN-WX-UNKNOWN" in notice_ids(e)
    later = _today(day) - timedelta(days=5)  # 5日先の計画には当てない（当日に確認）
    assert "PLAN-WX-UNKNOWN" not in notice_ids(ev("ACT-0605", day, unknown(now=later), now=later))


def test_gate_wx_7_heat_only_in_the_afternoon():
    day = AUG
    e = ev("ACT-0216", day, fair(day, temp=32.0))  # 九十九島（町・foothill以外）は対象外
    assert "GATE-WX-7" not in notice_ids(e)
    e = ev("ACT-0214", day, fair(day, temp=32.0))  # 丸池様（foothill）
    assert "GATE-WX-7" in {h.rule.id for h in e.placements[(2, 1)]}
    assert "GATE-WX-7" not in {h.rule.id for h in e.placements[(0, 1)]}
    e = ev("ACT-0214", day, fair(day, temp=24.0))
    assert "GATE-WX-7" not in notice_ids(e)


def test_gate_wx_7_thresholds_follow_the_wbgt_guideline():
    """気温の参考値（環境省 熱中症予防情報サイト・運動に関する指針）: 31℃以上＝暑さ指数28以上（厳重警戒）、
    35℃以上＝暑さ指数31以上（運動は原則中止）。30℃（警戒）は付けない。"""
    day = AUG
    rule = D.rules["GATE-WX-7"]
    assert rule.params["tmax_c"] == 31 and rule.params["tmax_c_danger"] == 35

    def heat(temp):
        e = ev("ACT-0214", day, fair(day, temp=temp))  # 丸池様（foothill・屋外）
        return [h for h in e.placements[(2, 1)] if h.rule.id == "GATE-WX-7"]

    assert heat(30.9) == []
    (h,) = heat(31.0)
    assert h.what is None and h.do is None  # 定型文のまま
    (h,) = heat(34.9)
    assert h.what is None
    (h,) = heat(35.0)
    assert "35℃以上" in h.what and "屋内" in h.do and "原則中止" in h.why
    assert h.rule.level == "caution"


def test_rain_mode_keeps_w0_w1_and_w2_l1_only():
    day = AUG
    assert blocked_by(ev("ACT-0205", day, rain(day), rain_mode=True)) == "PLAN-RAIN-MODE"  # W2・L2
    e = ev("ACT-0214", day, rain(day), rain_mode=True)  # W2・L1
    assert e.block is None and "PLAN-RAIN" in notice_ids(e)
    assert blocked_by(ev("ACT-1001", day, rain(day), rain_mode=True)) is None  # W0


def test_gate_snow_5_and_7():
    jul = Date(2027, 7, 20)
    assert blocked_by(ev("ACT-0104", jul, effort="hard")) == "GATE-SNOW-5"
    assert blocked_by(ev("ACT-0104", AUG, effort="hard")) is None
    assert blocked_by(ev("ACT-0205", Date(2027, 1, 16))) == "GATE-SNOW-7"


# --- ④ クマ -----------------------------------------------------------------


def test_gate_bear_1_entry_ban_from_notices():
    ban = {"id": "NTC-X", "site_ids": ["SITE-0004"], "type": "entry_restriction", "status": "active"}
    data = dataclasses.replace(D, notices=[*D.notices, ban])
    day = Date(2026, 10, 18)
    assert blocked_by(ev("ACT-0205", day, data=data)) == "GATE-BEAR-1"
    assert blocked_by(ev("ACT-0205", day)) is None  # 発表なし（not_announced）なら除外しない


def test_gate_bear_2_by_month_and_bear_3_in_warning_period():
    assert "GATE-BEAR-2" in notice_ids(ev("ACT-0106", Date(2027, 7, 1)))
    assert "GATE-BEAR-2" not in notice_ids(ev("ACT-0106", Date(2027, 1, 16)))
    # 10/18 は出没注意報（bear_advisory）と強化期間（bear_campaign）だけで、警報ではない → BEAR-3 は出ない
    assert "GATE-BEAR-3" not in notice_ids(ev("ACT-0205", Date(2026, 10, 18)))
    # 出没警報（bear_warning）の期間内なら出る（期間と出典を why に添える）
    warn = {"id": "NTC-TEST", "site_ids": ["*"], "type": "bear_warning", "status": "active",
            "title": "ツキノワグマ出没警報（テスト）", "issuer": "秋田県", "checked_at": "2026-10-12",
            "period": {"start": "2026-10-01", "end": "2026-10-31"}}
    dw = dataclasses.replace(D, notices=[*D.notices, warn])
    e = ev("ACT-0205", Date(2026, 10, 18), data=dw)
    bear3 = [h for h in e.notices if h.rule.id == "GATE-BEAR-3"]
    assert bear3 and "2026-10-31" in bear3[0].why
    assert "GATE-BEAR-3" not in notice_ids(ev("ACT-0205", Date(2026, 11, 2), data=dw))  # 期間の外
    assert "GATE-BEAR-3" not in notice_ids(ev("ACT-0214", Date(2026, 10, 18), data=dw))  # 山形県は対象外


# --- ⑤ 道路・航路・施設 --------------------------------------------------------


def test_gate_road_1_blueline_winter_closure():
    assert blocked_by(ev("ACT-0605", Date(2026, 11, 10))) == "GATE-ROAD-1"
    assert blocked_by(ev("ACT-0101", Date(2027, 4, 20), effort="hard")) == "GATE-ROAD-1"
    assert blocked_by(ev("ACT-0605", Date(2027, 4, 20))) == "PLAN-EXPIRED"  # 令和8年度の値は3月末まで
    assert blocked_by(ev("ACT-0605", Date(2026, 10, 20))) is None
    # 大平発着（遊佐の地域にある）も対象
    assert blocked_by(ev("ACT-0132", Date(2027, 3, 1), effort="hard")) == "GATE-ROAD-1"


def test_gate_ferry_2_winter_daytrip():
    act = dataclasses.replace(D.activities["ACT-0902"], band=2, dmax=120)
    assert blocked_by(ev("", Date(2026, 10, 18), act=act)) == "GATE-FERRY-2"


def test_gate_fac_1_suspended_and_fac_2_raptor_center():
    act = dataclasses.replace(D.activities["ACT-0214"], status="suspended")
    assert blocked_by(ev("", AUG, act=act)) == "GATE-FAC-1"
    assert blocked_by(ev("ACT-0903", Date(2027, 1, 16))) == "GATE-FAC-2"  # 1月の土曜
    assert blocked_by(ev("ACT-0903", Date(2026, 12, 15))) == "GATE-FAC-2"  # 12月の火曜
    assert blocked_by(ev("ACT-0903", Date(2026, 12, 16))) is None  # 12月の水曜
    # 規則が載っていても、猛禽類保護センターでなければ当てない（旧青山本邸の1月の土曜）
    assert blocked_by(ev("ACT-0809", Date(2027, 1, 16))) is None


# --- ⑥ 期間・休業日・時刻 -----------------------------------------------------


def test_season_typical_boundary_is_excluded_with_text():
    a = D.activities["ACT-0101"]  # 例年 7/1〜10/10
    assert season_check(a, Date(2027, 7, 5))[0] == "edge"
    assert "例年は7月1日ごろから" in season_check(a, Date(2027, 7, 5))[1]
    assert "例年は10月10日ごろまで" in season_check(a, Date(2027, 10, 1))[1]
    assert season_check(a, Date(2027, 8, 10))[0] == "ok"
    assert season_check(a, Date(2027, 11, 10))[0] == "out"
    e = ev("ACT-0205", Date(2026, 11, 25))  # 例年 5/1〜11/30 の終わり際
    assert blocked_by(e) == "PLAN-SEASON-EDGE" and "11月30日ごろまで" in e.block.what


def test_season_typical_edge_is_ten_days():
    """境目の幅は10日（§4.4。09編の年度の値と例年の値のずれは遅れる側で最大7日、旬の表記の幅10日を覆う）。"""
    from app.usecases.planning.core.gates import TYPICAL_EDGE_DAYS

    assert TYPICAL_EDGE_DAYS == 10
    a = D.activities["ACT-0101"]  # 例年 7/1〜10/10
    assert season_check(a, Date(2027, 7, 10))[0] == "edge"
    assert season_check(a, Date(2027, 7, 11))[0] == "ok"
    assert season_check(a, Date(2027, 9, 30))[0] == "ok"
    assert season_check(a, Date(2027, 10, 1))[0] == "edge"
    # ブルーライン（例年 4/21〜）: 直近5年の全線開通 4/24〜4/28 は境目の中（2027 は年度の値が無い）
    bl = D.activities["ACT-0605"]
    assert season_check(bl, Date(2027, 4, 28))[0] == "edge"
    assert season_check(bl, Date(2027, 5, 1))[0] == "ok"


def test_season_dated_window_overrides_typical_and_unknown_year():
    a = D.activities["ACT-0605"]  # 2026 年の実績 4/24〜11/3 があれば例年の境目は見ない
    assert season_check(a, Date(2026, 10, 30))[0] == "ok"
    a = D.activities["ACT-0501"]  # スキー場: 2025-26 の実績と 2026-27 の予定（2026-12-18〜2027-03-22）
    assert season_check(a, Date(2027, 1, 16))[0] == "ok"
    assert season_check(a, Date(2026, 12, 10))[0] == "out"  # 2026-27 の営業開始前
    assert season_check(a, Date(2028, 1, 15))[0] == "unknown"  # 2027-28 は未公表
    a = D.activities["ACT-0509"]  # スノーモビル: 令和8年度 2026-12-02〜2027-03-31
    assert season_check(a, Date(2027, 1, 16))[0] == "ok"
    assert season_check(a, Date(2026, 11, 20))[0] == "out"


def test_weekdays_only_uses_sunday_zero():
    a = D.activities["ACT-0411"]  # 月〜金（日曜=0 の 1〜5）
    assert season_check(a, Date(2026, 10, 20))[0] == "ok"  # 火曜
    assert season_check(a, Date(2026, 10, 18))[0] == "out"  # 日曜
    assert season_check(a, Date(2026, 10, 12))[0] == "out"  # 祝日の月曜


def test_hours_closed_rule_monday_zero_and_holiday_shift():
    # 旧青山本邸: 月曜休（祝日の場合は翌日）
    assert blocked_by(ev("ACT-0809", Date(2026, 10, 19))) == "PLAN-HOURS-CLOSED"  # 月曜
    assert blocked_by(ev("ACT-0809", Date(2026, 10, 12))) is None  # 祝日の月曜は開館
    assert blocked_by(ev("ACT-0809", Date(2026, 10, 13))) == "PLAN-HOURS-CLOSED"  # 翌日の火曜
    assert blocked_by(ev("ACT-0809", Date(2026, 12, 30))) == "PLAN-HOURS-CLOSED"  # 年末年始
    # あぽん西浜: 第2月曜休（読めない部分は確認の注意）
    assert blocked_by(ev("ACT-1001", Date(2026, 11, 9))) == "PLAN-HOURS-CLOSED"
    e = ev("ACT-1001", Date(2026, 11, 10))
    assert e.block is None and "PLAN-HOURS-UNPARSED" in notice_ids(e)


def test_hours_time_of_day():
    e = ev("ACT-0905", Date(2026, 10, 25))  # サケの採捕は午前中（8:00〜12:00）
    assert list(e.placements) == [(0, 1)]
    e = ev("ACT-0804", Date(2027, 8, 15))  # 杉沢比山は夜（19:00〜）
    assert blocked_by(e) == "PLAN-HOURS-TIME"


def test_gate_day_1_daylight_end():
    e = ev("ACT-0216", Date(2026, 11, 20))  # 日の入り 16:30 ごろ。午後に3時間
    assert "GATE-DAY-1" in {h.rule.id for h in e.placements[(2, 1)]}
    assert "GATE-DAY-1" not in {h.rule.id for h in e.placements[(0, 1)]}


def test_gate_day_3_summit_daytrip_and_day_5_entry_deadline():
    assert blocked_by(ev("ACT-0101", AUG, effort="hard")) == "GATE-DAY-3"
    e = ev("ACT-0205", Date(2026, 10, 18))
    assert list(e.placements) == [(0, 1)]  # 獅子ヶ鼻湿原は午前だけ（14時入山・16時下山）


# --- ⑦ 予約・定員 -------------------------------------------------------------


def test_gate_lead_1_cutoff_boundary():
    day = Date(2026, 10, 25)  # ジオガイド散策は2週間前まで → 10/11 中
    just_before = datetime(2026, 10, 11, 23, 59, 0, tzinfo=JST)
    just_after = datetime(2026, 10, 12, 0, 0, 1, tzinfo=JST)
    assert blocked_by(ev("ACT-0203", day, now=just_before)) is None
    e = ev("ACT-0203", day, now=just_after)
    assert blocked_by(e) == "GATE-LEAD-1" and "10月11日" in e.block.why


def test_gate_lead_2_booking_not_open_yet():
    e = ev("ACT-0132", AUG, effort="hard")  # 2か月前から受付
    hits = [h for h in e.notices if h.rule.id == "GATE-LEAD-2"]
    assert e.block is None and hits and "6月21日" in hits[0].what


def test_gate_cap_1_and_solo_4():
    assert blocked_by(ev("ACT-0141", Date(2027, 8, 1), effort="hard", party_size=5)) == "GATE-CAP-1"
    sunday = Date(2027, 7, 4)
    assert sunday.weekday() == 6
    assert blocked_by(ev("ACT-0302", sunday, party_size=2)) == "GATE-SOLO-4"
    assert blocked_by(ev("ACT-0302", sunday, party_size=3)) is None


# --- ⑧ 参加者 -----------------------------------------------------------------


def test_age_gates():
    jan = Date(2027, 1, 16)
    assert blocked_by(ev("ACT-0509", jan, youngest="preschool")) == "GATE-AGE-1"
    assert blocked_by(ev("ACT-0509", jan, youngest="elementary_low")) is None
    tue = Date(2026, 10, 20)
    assert blocked_by(ev("ACT-0411", tue, youngest="junior_high_plus")) == "GATE-AGE-3"
    e = ev("ACT-0411", tue)
    assert e.block is None and "GATE-AGE-4" in notice_ids(e)  # 車あり → 運転者は試飲不可
    assert "GATE-AGE-4" not in notice_ids(ev("ACT-0411", tue, has_car=False))
    raw = {**D.activities["ACT-0507"].raw,
           "open_windows": [{"year": None, "start": "01-01", "end": "12-31", "basis": "typical"}]}
    act = dataclasses.replace(D.activities["ACT-0507"], raw=raw)
    assert blocked_by(ev("", jan, act=act, has_75plus=True, party_size=4)) == "GATE-AGE-7"


def test_solo_gates():
    may = Date(2027, 5, 20)
    assert blocked_by(ev("ACT-0510", may, party_size=1, effort="hard")) == "GATE-SOLO-2"
    assert blocked_by(ev("ACT-0510", may, effort="hard")) == "PLAN-L5"  # L5 はどの体力でも出さない
    assert blocked_by(ev("ACT-0106", Date(2027, 1, 16), party_size=1)) == "GATE-SOLO-3"
    assert blocked_by(ev("ACT-0809", Date(2027, 1, 16), party_size=1)) is None  # 屋内は可


def test_mobility_gates():
    day = Date(2026, 10, 18)
    assert blocked_by(ev("ACT-0205", day, wheelchair=True)) == "GATE-MOBILITY-1"
    # 屋外で車椅子の可否が不明なものは除外（§13.5。12編の WARN からの逸脱）。屋内は注意のまま
    assert blocked_by(ev("ACT-0106", day, wheelchair=True)) == "PLAN-WHEELCHAIR-UNKNOWN"
    e = ev("ACT-0809", day, wheelchair=True)
    assert e.block is None and "GATE-MOBILITY-2" in notice_ids(e)
    assert blocked_by(ev("ACT-0205", day, pets=True)) == "GATE-MOBILITY-3"
    assert blocked_by(ev("ACT-0106", day, pets=True)) == "GATE-MOBILITY-4"
    assert blocked_by(ev("ACT-0213", day, pets=True)) is None  # リード着用で可
    assert blocked_by(ev("ACT-0903", day, pets=True)) == "PLAN-PETS"  # 禁止（獅子ヶ鼻以外。猛禽類保護センターは出典あり）
    assert blocked_by(ev("ACT-1001", day, pets=True)) == "GATE-MOBILITY-4"  # 出典が無いので不明扱い


def test_effort_caps_and_steep():
    assert blocked_by(ev("ACT-0104", AUG)) == "PLAN-EFFORT"  # 既定の「ふつう」で L4 は出ない
    assert blocked_by(ev("ACT-0104", AUG, effort="hard")) is None
    assert blocked_by(ev("ACT-0205", Date(2026, 10, 18), effort="easy")) == "PLAN-EFFORT"
    st = state(Date(2026, 10, 18))
    st.difficulty_cap = "L1"
    ctx = PlanContext.build(D, st, NOW, fair(Date(2026, 10, 18)))
    assert evaluate(D.activities["ACT-0205"], ctx, rain_mode=False).block.rule.id == "PLAN-STEEP"


# --- ⑧ 車なし（§4.6） ---------------------------------------------------------


def test_no_car_shared_taxi_rules():
    day = Date(2026, 10, 18)
    e = ev("ACT-0205", day, has_car=False)  # 象潟発着の乗合タクシー（2名以上・前日17時・運行日未記載）
    ids = [h.rule.id for h in e.access]
    assert ids == ["PLAN-ACCESS", "PLAN-ACCESS-DAYS"]
    assert "0184-74-3071" in e.access[0].do
    # 1人だと乗合は使えず、一般のタクシー（確認の注意つき）
    e = ev("ACT-0205", day, has_car=False, party_size=1)
    assert [h.rule.id for h in e.access] == ["PLAN-TAXI"] and "0184-74-3071" in e.access[0].do
    # 締切（前日17時）を過ぎたら乗合は使えない
    late = datetime(2026, 10, 17, 17, 1, tzinfo=JST)
    e = ev("ACT-0205", day, has_car=False, now=late)
    assert [h.rule.id for h in e.access] == ["PLAN-TAXI"]


def test_no_car_without_any_means_is_excluded():
    # 桑ノ木台（シャトル期間外・林道は一般車も不可）、飛島（航路は運航状況が未確認）
    assert blocked_by(ev("ACT-0406", Date(2027, 8, 10), has_car=False, effort="hard")) == "PLAN-NOCAR"
    # 飛島は車の有無に関係なく航路で判定する（§13.5）: 10月は FERRY-2、9月は運航を確認できない
    assert blocked_by(ev("ACT-0602", Date(2026, 10, 18), has_car=False)) == "GATE-FERRY-2"
    assert blocked_by(ev("ACT-0602", Date(2026, 9, 10), has_car=False)) == "PLAN-FERRY-UNCONFIRMED"


def test_no_car_train_walk_access():
    e = ev("ACT-0216", Date(2026, 10, 18), has_car=False)  # 象潟駅から徒歩約30分
    assert e.access and "象潟駅" in e.access[0].what and "約30分" in e.access[0].what


def test_taxi_note_carries_fare_from_additional_costs():
    e = ev("ACT-0205", Date(2026, 10, 18), has_car=False, party_size=1)
    assert "2,200円" in e.access[0].why  # 2026-08-01 改定後の運賃（10編 5.4。eval/stage2/data_audit.md）


def test_participant_conditional_rules_attach_only_when_relevant():
    day = Date(2026, 10, 18)
    assert "GATE-SOLO-5" not in notice_ids(ev("ACT-0205", day))
    assert "GATE-SOLO-5" in notice_ids(ev("ACT-0205", day, party_size=1))


# --- 年をまたぐ日付つきの窓（スキー 2026-12-18〜2027-03-22）は開始の年のシーズン -----------------


def test_cross_year_window_belongs_to_its_start_season():
    from app.usecases.planning.core.gates import window_season_matches

    data = get_planning_data()
    ski = data.activities["ACT-0501"]
    assert season_check(ski, Date(2027, 1, 16))[0] == "ok"
    assert season_check(ski, Date(2026, 12, 10))[0] == "out"  # 同じシーズンの窓があり、その前
    # 翌冬（2027-28）の日程は未公表 → 「期間外」にしない（例年の窓・要確認に任せる）
    assert season_check(ski, Date(2027, 12, 20))[0] != "out"
    assert season_check(data.activities["ACT-0509"], Date(2027, 12, 20))[0] != "out"
    s, e = Date(2026, 12, 18), Date(2027, 3, 22)
    assert window_season_matches(s, e, Date(2026, 12, 10))
    assert window_season_matches(s, e, Date(2027, 3, 30))  # シーズン直後は同じシーズン（窓の外 → out）
    assert not window_season_matches(s, e, Date(2027, 12, 20))
    assert not window_season_matches(s, e, Date(2026, 3, 1))  # 前の冬
    # 同じ年の窓は従来どおり年で見る
    assert window_season_matches(Date(2026, 5, 1), Date(2026, 11, 3), Date(2026, 12, 20))
    assert not window_season_matches(Date(2026, 5, 1), Date(2026, 11, 3), Date(2027, 6, 1))
