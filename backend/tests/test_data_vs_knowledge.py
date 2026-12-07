"""activities_seed.json と導出元の Markdown（08・09・10編）の突き合わせ（eval/stage2/data_audit.md）。

- 曜日の数え方：open_windows[].weekdays_only は日曜=0、operating_hours[].closed_rule は月曜=0
- 監査で直した値：データの値が、正本の編のその行から読める値と同じであること（行は引用文で探す）
"""
from __future__ import annotations

import json
import re

import pytest

from app.core.settings import get_settings

WD_MON0 = "月火水木金土日"


def _acts() -> dict[str, dict]:
    p = get_settings().knowledge_data_dir / "activities_seed.json"
    return {a["id"]: a for a in json.loads(p.read_text(encoding="utf-8"))["activities"]}


def _book(num: str) -> str:
    kd = get_settings().knowledge_dir
    return next(kd.glob(f"{num}_*.md")).read_text(encoding="utf-8")


def _line(num: str, *needles: str) -> str:
    """その編で、全ての語を含む最初の行。無ければ失敗（本文が変わったら見直す合図）。"""
    for ln in _book(num).splitlines():
        if all(n in ln for n in needles):
            return ln
    pytest.fail(f"{num}編に {needles} を含む行が無い")


def _yen(s: str) -> int:
    return int(s.replace(",", "").replace("円", ""))


# ---- 曜日の数え方 ----

def test_closed_rule_weekdays_match_closed_days_text_monday0():
    """closed_days の「◯曜」（毎週の休み）が closed_rule.weekdays（月曜=0）と一致する。"""
    for a in _acts().values():
        for r in a.get("operating_hours") or []:
            rule = r.get("closed_rule")
            if not rule:
                continue
            want = set()
            for t in r.get("closed_days") or []:
                m = re.match(r"^([月火水木金土日])曜", t)
                if m:
                    want.add(WD_MON0.index(m.group(1)))
            assert want <= set(rule.get("weekdays") or []), (a["id"], r.get("closed_days"), rule)
            for nw in rule.get("nth_weekdays") or []:
                assert 0 <= nw["weekday"] <= 6


def test_nth_monday_rules_use_monday0():
    for a in _acts().values():
        for r in a.get("operating_hours") or []:
            text = "".join(r.get("closed_days") or [])
            rule = r.get("closed_rule") or {}
            for m in re.finditer(r"第(\d)([月火水木金土日])曜", text):
                assert {"weekday": WD_MON0.index(m.group(2)), "nth": int(m.group(1))} in rule.get(
                    "nth_weekdays", []), (a["id"], text)


def test_weekdays_only_is_sunday0():
    acts = _acts()
    # ACT-0302 は「日曜および祝日」→ [0]。ACT-0411 は月〜金 → [1..5]
    assert acts["ACT-0302"]["open_windows"][0]["weekdays_only"] == [0]
    assert acts["ACT-0411"]["open_windows"][0]["weekdays_only"] == [1, 2, 3, 4, 5]
    for a in acts.values():
        for w in a.get("open_windows") or []:
            for d in w.get("weekdays_only") or []:
                assert 0 <= d <= 6, a["id"]


# ---- 監査で直した値（eval/stage2/data_audit.md の A） ----

def test_0205_shared_taxi_fare_is_post_revision_10():
    ln = _line("10", "象潟駅 → 中島台", "獅子ヶ鼻湿原")
    cells = [c.strip().strip("*") for c in ln.split("|")]
    # | コース | 〜2026-07-31 | 改定後（2026-08-01〜） | 通常タクシー |
    after = _yen(cells[3])
    cost = next(c for c in _acts()["ACT-0205"]["additional_costs"] if "象潟駅→中島台" in c["label"])
    assert cost["amount_jpy"] == after == 2200


def test_0303_notes_match_09_dates():
    ln = _line("09", "小砂川 DE カヌー＆サップ", "8月1日")
    assert "7月18日" in ln and "除きました" in ln  # 09編は7月18日の回を表から除いている
    a = _acts()["ACT-0303"]
    assert "7月18日を含む3日" not in a["notes"]
    assert [w["start"] for w in a["open_windows"]] == ["2026-08-01", "2026-08-08"]


def test_0701_winter_hours_from_09():
    ln = _line("09", "土田牧場（にかほ市）")
    m = re.search(r"1〜2月 (\d+:\d\d)〜(\d+:\d\d)", ln)
    row = next(r for r in _acts()["ACT-0701"]["operating_hours"] if r.get("months") == [1, 2])
    assert (row["open"], row["close"]) == (m.group(1).zfill(5), m.group(2).zfill(5))
    assert "仮置き" not in row["season"]


def test_0804_performance_times_from_09():
    ln = _line("09", "杉沢比山", "遊佐町公式で確定")
    times = re.findall(r"(\d+:\d\d)〜(\d+:\d\d)", ln)
    assert ("19:00", "21:30") in times and ("19:00", "22:30") in times
    a = _acts()["ACT-0804"]
    row = a["operating_hours"][0]
    assert row["open"] == "19:00" and row["close"] == max(t[1] for t in times)
    assert a["duration_minutes_min"] == 150  # 19:00〜21:30（6日・20日）
    assert a["duration_minutes_max"] == 240  # 18:30〜22:30（15日、お頭舞から）
    assert "報道例" not in row["season"]


def test_0808_no_fixed_typical_date():
    ln = _line("09", "十六羅漢まつり", "月日固定として扱わないこと")
    assert ln
    assert all(w["basis"] != "typical" for w in _acts()["ACT-0808"]["open_windows"])


def test_0904_hours_settled_in_08_09():
    ln = _line("08", "秋田県営 鉾立ビジターセンター", "9:00〜16:30")
    assert "採らない" in ln
    row = _acts()["ACT-0904"]["operating_hours"][0]
    assert (row["open"], row["close"]) == ("09:00", "16:30")
    assert "割れている" not in row["season"]


def test_1002_open_on_third_monday_in_july_august():
    from datetime import date

    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.core.gates import hours_check

    for book, needles in (("08", ("眺海の湯", "7・8月は営業")), ("09", ("ねむの丘", "7・8月を除く毎月第3月曜")),
                          ("10", ("7・8月を除く毎月第3月曜",))):
        assert _line(book, *needles)
    act = get_planning_data().activities["ACT-1002"]
    assert hours_check(act, date(2026, 8, 17))[0] is False  # 8月の第3月曜（祝日でない）
    assert hours_check(act, date(2026, 7, 20))[0] is False   # 7月の第3月曜（海の日）
    assert hours_check(act, date(2026, 6, 15))[0] is True    # 6月の第3月曜は休み
    assert hours_check(act, date(2026, 11, 16))[0] is True


def test_1006_option_prices_from_05():
    ln = _line("05", "鉾立山荘", "布団1組1泊")
    want = {
        "布団": _yen(re.search(r"布団1組1泊([\d,]+円)", ln).group(1)),
        "毛布": _yen(re.search(r"毛布1枚1泊([\d,]+円)", ln).group(1)),
        "ガス栓": _yen(re.search(r"ガス栓([\d,]+円)", ln).group(1)),
        "シャワー": _yen(re.search(r"シャワー([\d,]+円)", ln).group(1)),
    }
    a = _acts()["ACT-1006"]
    got = {k: next(c["amount_jpy"] for c in a["additional_costs"] if c["label"].startswith(k)) for k in want}
    assert got == want
    assert a["price"]["amount_jpy"] == _yen(re.search(r"1泊([\d,]+円)", ln).group(1))
    assert "未確認" not in a["price"]["note"]


def test_1101_fitness_is_f5_per_12():
    ln = _line("12", "| F5 |", "SEA TO SUMMIT")
    assert ln
    assert _acts()["ACT-1101"]["fitness"] == "F5"


def test_1104_guardian_covers_under_15():
    ln = _line("12", "遊佐鳥海観光協会の募集型企画旅行", "15歳未満は保護者同行")
    assert ln
    ap = _acts()["ACT-1104"]["age_policy"]
    # guardian_required_under は「この学年未満は同伴」（ACT-0304: 小学生は同伴 → junior_high_1）。
    # 15歳未満は中学生を含むので high_school_1
    assert ap["guardian_required_under"] == "high_school_1"
    assert ap["consent_form_required_under_18"] is True


# ---- 編どうしの食い違いの解消（data_audit.md の B と法体の滝。2026-10-12） ----

def test_0213_difficulty_l2_matches_08():
    ln = _line("08", "| 法体の滝・玉田渓谷 |")
    assert "**L2**" in ln and "L1〜L2" not in ln
    a = _acts()["ACT-0213"]
    assert (a["difficulty"], a["gear_level"]) == ("L2", "G2_trekking")


def test_hut_capacities_from_council_in_08_09():
    assert "**63名**" in _line("08", "| 祓川ヒュッテ（秋田県営祓川山荘） |")
    assert "63名" in _line("09", "| 祓川ヒュッテ（秋田県営祓川山荘） | 約1,200m")
    assert "40名" in _line("09", "| 鉾立山荘 | 約1,150m")
    acts = _acts()
    assert acts["ACT-1005"]["capacity"]["max_participants"] == 63
    assert acts["ACT-1006"]["capacity"]["max_participants"] == 40


def test_canoe_park_hours_agree_08_09_10():
    for book, needles in (("08", ("竹嶋潟カヌーパーク（金浦B&G海洋センター） | にかほ市",)),
                          ("09", ("| 竹嶋潟カヌーパーク（金浦B&G海洋センター） |",)),
                          ("10", ("**竹嶋潟カヌーパーク** |",))):
        ln = _line(book, *needles)
        assert "9:00〜17:00" in ln and "9:00〜16:00（17:00）（CSV素材・未検証）" not in ln, book
    row = _acts()["ACT-0301"]["operating_hours"][0]
    assert (row["open"], row["close"]) == ("09:00", "17:00")


def test_island_breeze_period_agrees_09_10_data():
    assert _line("09", "| 2026年5月18日〜7月21日 | 代船「アイランドブリーズ号」")
    assert "5月18日〜7月21日" in _line("10", "代船の変遷（2026年）")
    p = get_settings().knowledge_data_dir / "access_services.json"
    assert "アイランドブリーズ号 5/18〜7/31、" not in p.read_text(encoding="utf-8")


def test_tsuchida_and_shirai_closed_days_settled_in_09():
    assert "年中無休" in _line("09", "土田牧場（にかほ市）")
    ln = _line("09", "| 四季の森 しらい自然館 |")
    assert "8:30〜17:30" in ln and "毎週水曜" in ln and "未検証" not in ln.split("|")[3]
    assert "| **65名**" in _line("10", "| 四季の森 しらい自然館 | 遊佐町白井新田字見晴野21")
    assert "宿泊定員65名" in _line("10", "**四季の森 しらい自然館**（遊佐町白井新田")
