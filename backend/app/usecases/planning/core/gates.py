"""判定（ゲート）。12編3.1の順に評価し、上の段で除外したら下の段は評価しない（docs/21 §4）。

規則は2種類（§4.1）:
  判定する規則（evaluator あり）: 条件をコードで評価し、除外・注意を出す。体験の gating_rule_ids に
    無くても全体に当てるもの（GLOBAL_RULES）と、載っている体験だけに当てるものがある
  添える規則（evaluator なし）: gating_rule_ids に載っていて月の条件が合えば、定型文を必ず添える

時刻つきの規則（営業時間・日没・14時入山・午後の暑さ）は、割り当てる枠の開始・終了で評価する
（placements）。置ける枠が1つも無ければ、その理由で除外する。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date as Date
from datetime import datetime, time, timedelta

from app.catalog.activity_store import PREF_CODE, PREF_KEY, Activity, Rule
from app.clients.jma_client import warnings_for
from app.usecases.i18n import arg_text, msg_text
from app.usecases.planning.core.dates import JST, hm, is_holiday, parse_hm
from app.usecases.planning.core.plan_context import (
    BAND_DEFAULT_MINUTES,
    EFFORT_CAPS,
    EFFORT_LABELS,
    Evaluated,
    Hit,
    PlanContext,
)
from app.usecases.planning.core.templates import T

# 体験の gating_rule_ids に無くても全体に当てる判定（§4.3 の表で対象が条件で決まるもの）
GLOBAL_RULES = (
    "GATE-VOL-2", "GATE-VOL-3", "GATE-VOL-4", "GATE-WX-1", "GATE-WX-2", "GATE-WX-3", "GATE-WX-4",
    "GATE-WX-7", "GATE-BEAR-1", "GATE-BEAR-3", "GATE-ROAD-1", "GATE-FAC-1", "GATE-DAY-1", "GATE-DAY-2",
    "GATE-LEAD-1", "GATE-LEAD-2", "GATE-CAP-1", "GATE-SOLO-4", "GATE-SOLO-2", "GATE-SOLO-3",
    "GATE-AGE-1", "GATE-AGE-3", "GATE-AGE-7", "GATE-MOBILITY-1", "GATE-MOBILITY-2",
    "GATE-MOBILITY-3", "GATE-MOBILITY-4",
)
# 添える規則のうち、参加者の条件で文が意味を持つもの（applies_when）。条件に合わなければ添えない
PARTICIPANT_CONDITIONS = {
    "GATE-SOLO-1": lambda c: c.party == 1,
    "GATE-SOLO-5": lambda c: c.party == 1,
    "GATE-AGE-2": lambda c: c.youngest in ("preschool", "elementary_low"),
    "GATE-AGE-5": lambda c: c.youngest != "none",
    "GATE-AGE-6": lambda c: c.youngest == "junior_high_plus",
}
GRADE_RANK = {"preschool": 0, "elementary_low": 1, "elementary_high": 4, "junior_high_plus": 7, "none": 99}
MIN_GRADE = {"elementary_1": 1, "elementary_3": 3, "elementary_4": 4, "junior_high_1": 7, "high_school_1": 10}
WINTER_MONTHS = (12, 1, 2, 3)
# ブルーラインの年度の開通日を持つ体験（ROAD-1 の「年度ごとの値」。終了日は推定値なので使わない）
BLUELINE_ACTIVITY = "ACT-0605"
ISLAND_AREA = "tobishima"  # 飛島（船でしか行けない）
ROAD1_SITE_WORDS = ("鉾立", "大平")
BICYCLE_SUBCATEGORIES = ("レンタサイクル", "E-Bike")
TAXI_AREA_WORDS = {"にかほ": ("にかほ市",), "酒田": ("酒田市",), "遊佐": ("遊佐町",), "矢島": ("由利本荘市",)}
# 例年の期間（basis: typical）の境目の「要確認」の幅（§4.4）。年度の実績と例年の値のずれ（09編の複数年の
# 開通・開設日など29件）は、遅れる側（開始が遅い・終了が早い）で最大7日・90パーセンタイル6.2日。
# 例年の値は「4月下旬」のような旬で書かれ、データは旬の初日などに置くので、旬の幅（10日）のずれは
# 表記だけで生じうる。両方を覆う10日にした（eval/stage2/hypotheses.py season、README §6.2）
TYPICAL_EDGE_DAYS = 10
TYPICAL_SHORT_DAYS = 28  # これ以下の短い例年の窓（行事など）は境目を見ず「例年の期間」の注意だけ


# ---------------------------------------------------------------------------
# 期間（open_windows）と営業日（closed_rule）
# ---------------------------------------------------------------------------


def facility_closed(f: dict) -> bool:
    """施設の休止・閉鎖（facilities.json の status は TrackedValue）。

    施設が休止しても、同じ場所の他の体験（大平山荘が休止でも大平からの登山）は成り立つので、
    場所ではなく `affects_activity_ids` に挙がった体験だけを外す。
    """
    st = f.get("status")
    value = st.get("value") if isinstance(st, dict) else st
    return value in ("suspended", "closed")


def _md(s: str) -> tuple[int, int]:
    p = s[-5:].split("-")
    return int(p[0]), int(p[1])


def _dated(s: str) -> Date | None:
    return Date.fromisoformat(s) if len(s) == 10 else None


def _md_range_contains(start: tuple[int, int], end: tuple[int, int], d: Date) -> bool:
    k = (d.month, d.day)
    return start <= k <= end if start <= end else (k >= start or k <= end)


def _typical_dates(w: dict, d: Date) -> tuple[Date, Date] | None:
    """例年の期間を、訪問日を含む（か最も近い）年の日付にする。2/29 は 2/28 に寄せる。"""
    (sm, sd), (em, ed) = _md(w["start"]), _md(w["end"])

    def mk(y: int, m: int, dd: int) -> Date:
        try:
            return Date(y, m, dd)
        except ValueError:
            return Date(y, m, 28)

    for y in (d.year - 1, d.year, d.year + 1):
        s = mk(y, sm, sd)
        e = mk(y if (em, ed) >= (sm, sd) else y + 1, em, ed)
        if s <= d <= e:
            return s, e
    return None


def _weekday_ok(w: dict, d: Date) -> bool:
    """weekdays_only は日曜=0。祝日は、日曜を含む窓では日曜と同じ扱い（例: 日曜・祝日の催行）。"""
    only = w.get("weekdays_only")
    if not only:
        return True
    sun0 = (d.weekday() + 1) % 7
    if is_holiday(d):
        return 0 in only
    return sun0 in only


def _anniversary(d: Date, year: int) -> Date:
    try:
        return d.replace(year=year)
    except ValueError:  # 2/29
        return d.replace(year=year, day=28)


def window_season_matches(s: Date, e: Date, d: Date) -> bool:
    """日付つきの窓 [s, e] が、訪問日 d と同じシーズンの窓か（その窓で d の可否を決めてよいか）。

    同じ年の窓（5/1〜11/3）は、d が同じ年なら同じシーズン（窓の外なら "out"）。
    年をまたぐ窓（スキー 2026-12-18〜2027-03-22）は開始の年のシーズンとみなし、d のシーズンは
    シーズン外の期間（3/22〜12/18）の真ん中を境に決める: 2026-12-10・2027-01-16 は 2026 年のシーズン、
    2027-12-20 は 2027 年のシーズン（日程が未公表）→ この窓では決めず、例年の窓に任せる。
    """
    if s.year == e.year:
        return s.year == d.year
    nxt = _anniversary(s, e.year)
    off = (nxt - e).days
    if off <= 0:  # 1年以上の窓
        return s.year <= d.year <= e.year
    mid = e + timedelta(days=off // 2)
    boundary = _anniversary(mid, d.year)
    season = d.year if d >= boundary else d.year - 1
    return season == s.year


def season_check(act: Activity, d: Date) -> tuple[str, str | None]:
    """期間の判定。("ok"|"typical_short"|"edge"|"out"|"unknown", 境目の文)。"""
    status, msg = season_check_msg(act, d)
    return status, msg_text(*msg) if msg else None


def season_check_msg(act: Activity, d: Date) -> tuple[str, tuple | None]:
    """season_check の本体。境目の文は (辞書の key, 値) で返す（render が言語に合わせて文にする）。

    年度の値（日付つきの窓）が訪問日の年を覆っていればそれだけを使い、境目の扱いはしない。
    無ければ例年の窓（year=null）を使い、TYPICAL_SHORT_DAYS より長い窓の境目 ±TYPICAL_EDGE_DAYS 日は "edge"（§4.4）。
    """
    windows = act.raw.get("open_windows") or []
    dated, typical = [], []
    for w in windows:
        s, e = _dated(w["start"]), _dated(w["end"])
        if s and e:
            dated.append((w, s, e))
        elif w.get("year") is None:
            typical.append(w)
    relevant = [x for x in dated if window_season_matches(x[1], x[2], d)]
    if relevant:
        for w, s, e in relevant:
            if s <= d <= e and _weekday_ok(w, d) and d.isoformat() not in (w.get("exceptions") or []):
                return "ok", None
        return "out", None
    if not typical:
        return "unknown", None
    edge = None
    for w in typical:
        rng = _typical_dates(w, d)
        if rng is None or not _weekday_ok(w, d) or d.isoformat() in (w.get("exceptions") or []):
            continue
        s, e = rng
        length = (e - s).days + 1
        if length >= 350:
            return "ok", None
        if length <= TYPICAL_SHORT_DAYS:
            return "typical_short", None
        if (d - s).days < TYPICAL_EDGE_DAYS:
            edge = ("what.edge_from", (("m", s.month), ("d", s.day)))
            continue
        if (e - d).days < TYPICAL_EDGE_DAYS:
            edge = ("what.edge_until", (("m", e.month), ("d", e.day)))
            continue
        return "ok", None
    return ("edge", edge) if edge else ("out", None)




def season_out_msg(act: Activity, d: Date) -> tuple | None:
    """期間の外の理由が曜日（weekdays_only）だけのとき、その文。期間そのものの外なら None。

    窓が訪問日を覆っているのに曜日で外れる（例: 天寿酒造は月〜金のみ・土曜に計画）。祝日は、日曜を含む
    窓では日曜と同じ扱い（_weekday_ok）なので、祝日で外れたときは「祝日は実施していません」と書く。
    """
    windows = act.raw.get("open_windows") or []
    dated = [(w, _dated(w["start"]), _dated(w["end"])) for w in windows]
    relevant = [(w, s, e) for w, s, e in dated if s and e and window_season_matches(s, e, d)]
    if relevant:
        covering = [w for w, s, e in relevant if s <= d <= e]
    else:
        covering = [w for w in windows if w.get("year") is None and not _dated(w["start"])
                    and _typical_dates(w, d) is not None]
    covering = [w for w in covering if d.isoformat() not in (w.get("exceptions") or [])]
    if not covering or any(_weekday_ok(w, d) for w in covering):
        return None
    only = sorted({i for w in covering for i in (w.get("weekdays_only") or [])})
    if not only:
        return None
    days = (("days", ("days", tuple(only), True)),)
    if is_holiday(d) and (d.weekday() + 1) % 7 in only:
        return "what.only_days_holiday", days
    return "what.only_days", days


def closed_text(act: Activity, d: Date) -> str | None:
    """休業日の理由の文（「月曜は休みです」など）。読めなければ None（定型の「この日は休業日です」）。"""
    msg = closed_msg(act, d)
    return arg_text(msg) if msg else None


def closed_msg(act: Activity, d: Date) -> tuple | None:
    """closed_text の本体（("msgs", (文, ...), 区切り) の組。i18n.arg_text が言語に合わせて文にする）。"""
    msgs = []
    for row in hours_rows(act, d):
        rule = row.get("closed_rule")
        if rule is None or not _closed_by_rule(rule, d):
            continue
        m = closed_rule_msg(rule, d)
        if m:
            msgs.append(m)
    msgs = list(dict.fromkeys(msgs))
    return ("msgs", tuple(msgs), "closed.sep") if msgs else None


def _days(days, sunday_first: bool = False) -> tuple:
    return ("days", tuple(days), sunday_first)


def closed_rule_msg(rule: dict, d: Date) -> tuple | None:
    wd = d.weekday()
    for r in rule.get("closed_ranges") or []:
        if _md_range_contains(_md(r["start"]), _md(r["end"]), d):
            (sm, sd), (em, ed) = _md(r["start"]), _md(r["end"])
            if (sm, sd) != (em, ed):
                return ("msg", "closed.range", (("sm", sm), ("sd", sd), ("em", em), ("ed", ed)))
            return ("msg", "closed.day", (("sm", sm), ("sd", sd)))
    for x in rule.get("extra") or []:
        if d.month in (x.get("months") or range(1, 13)):
            months = x.get("months")
            pre = ("msg", "closed.months", (("months", ("msgs", tuple(str(m) for m in months), "sep.list")),)) \
                if months else ""
            if wd in (x.get("weekdays") or []):
                return ("msg", "closed.extra_days", (("pre", pre), ("days", _days(x["weekdays"]))))
            if x.get("holidays") and is_holiday(d):
                return ("msg", "closed.extra_holidays", (("pre", pre),))
    only = rule.get("open_weekdays_only")
    if only is not None and wd not in only:
        return ("msg", "closed.only", (("days", _days(only)),)) if only else None
    shift = rule.get("holiday_shift") == "next_weekday"
    note = ("t", "closed.shift_note") if shift else ""
    if wd in (rule.get("weekdays") or []):
        return ("msg", "closed.weekdays", (("days", _days(rule["weekdays"])), ("note", note)))
    nth = [n for n in rule.get("nth_weekdays") or [] if n["weekday"] == wd and n["nth"] == _nth_weekday(d)]
    if nth:
        alln = ("msgs", tuple(("msg", "closed.nth_item", (("n", ("ord", n["nth"])), ("wd", ("wd", n["weekday"]))))
                              for n in rule.get("nth_weekdays") or []), "sep.list")
        return ("msg", "closed.nth", (("alln", alln), ("note", note)))
    if shift:
        return ("t", "closed.shifted")
    return None


def _nth_weekday(d: Date) -> int:
    return (d.day - 1) // 7 + 1


def _closed_by_rule(rule: dict, d: Date) -> bool:
    """closed_rule（曜日は月曜=0）で、その日が休業日か。"""
    wd = d.weekday()
    hol = is_holiday(d)
    for r in rule.get("closed_ranges") or []:
        if _md_range_contains(_md(r["start"]), _md(r["end"]), d):
            return True
    for x in rule.get("extra") or []:
        if d.month in (x.get("months") or range(1, 13)) and (
            wd in (x.get("weekdays") or []) or (x.get("holidays") and hol)
        ):
            return True
    only = rule.get("open_weekdays_only")
    if only is not None and wd not in only:
        return True
    weekly = set(rule.get("weekdays") or [])
    nth = [(n["weekday"], n["nth"]) for n in rule.get("nth_weekdays") or []]
    shift = rule.get("holiday_shift") == "next_weekday"

    def scheduled(x: Date) -> bool:
        return x.weekday() in weekly or (x.weekday(), _nth_weekday(x)) in nth

    if scheduled(d):
        if not (shift and hol):
            return True
    if shift and not hol:
        # 祝日に当たった休業日は、次の祝日でない日に移る
        x = d - timedelta(days=1)
        while is_holiday(x):
            if scheduled(x):
                return True
            x -= timedelta(days=1)
    return False


def hours_rows(act: Activity, d: Date) -> list[dict]:
    return [r for r in act.raw.get("operating_hours") or [] if not r.get("months") or d.month in r["months"]]


def hours_check(act: Activity, d: Date) -> tuple[bool, bool]:
    """(この日は休業か, 読めない休業日があるか)。行が複数あれば、どれか1つが開いていれば営業。"""
    rows = hours_rows(act, d)
    if not rows:
        return False, False
    unparsed = False
    open_any = False
    for r in rows:
        rule = r.get("closed_rule")
        if rule is None:
            if r.get("closed_days"):
                unparsed = True
            open_any = True
            continue
        if rule.get("unparsed"):
            unparsed = True
        if not _closed_by_rule(rule, d):
            open_any = True
    return (not open_any), unparsed


def required_minutes(act: Activity) -> int:
    return act.dmax or BAND_DEFAULT_MINUTES.get(act.band, 360)


def rain_ok(act: Activity) -> bool:
    """雨の日版に入れるもの: W0・W1、または W2 かつ L1（§5.3）。自転車（レンタサイクル）は W2・L1 でも
    入れない（雨の中を自転車で回る提案にしないため。実装メモ §13）。"""
    if act.weather <= 1:
        return True
    # W2・L1 は「荒天時は短縮で対応」の短い散策だけ（D1・D2）。雨の中の3〜6時間の屋外（湧水めぐり等）は
    # 短縮で対応できず、それだけで1日が埋まってしまう（ライブ試験後の修正 §13.5）
    return act.weather == 2 and act.difficulty <= 1 and act.band <= 2 and \
        act.raw.get("subcategory") not in BICYCLE_SUBCATEGORIES


def lunch_ok(act: Activity) -> bool:
    """昼の枠に入れるもの: D1 の温泉・屋内（§5.2「食・温泉・屋内を優先」）。

    関心タグ food は農・牧場の屋外体験（乗馬など）も含むので、食は屋内・半屋内のものだけにする。
    """
    return act.band == 1 and (act.primary_tag == "onsen" or act.indoor_outdoor in ("indoor", "mixed"))


# ---------------------------------------------------------------------------
# 予約の締切（LEAD-1）と受付開始（LEAD-2）
# ---------------------------------------------------------------------------


def booking_deadline(act: Activity, d: Date) -> datetime | None:
    b = act.raw.get("booking") or {}
    if not b.get("required") or b.get("lead_time_days") is None:
        return None
    t = parse_hm(b.get("cutoff_time"))
    day = d - timedelta(days=int(b["lead_time_days"]))
    tt = time(t // 60, t % 60) if t is not None else time(23, 59, 59)
    return datetime.combine(day, tt, tzinfo=JST)


def booking_opens(act: Activity, d: Date) -> datetime | None:
    b = act.raw.get("booking") or {}
    if b.get("opens_at"):
        s = b["opens_at"]
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            return None
        return dt if dt.tzinfo else dt.replace(tzinfo=JST)
    if b.get("opens_days_before"):
        return datetime.combine(d - timedelta(days=int(b["opens_days_before"])), time(0, 0), tzinfo=JST)
    return None


def _dt_label(dt: datetime) -> str:
    """「10月4日」（締切が日の終わり）／「10月4日16時」／「5月8日10時30分」。"""
    if (dt.hour, dt.minute) == (23, 59):
        return f"{dt.month}月{dt.day}日"
    return f"{dt.month}月{dt.day}日{dt.hour}時{'' if dt.minute == 0 else f'{dt.minute}分'}"


# ---------------------------------------------------------------------------
# 車なし（§4.6）
# ---------------------------------------------------------------------------


def _in_season(svc: dict, d: Date) -> bool:
    if svc.get("year_round"):
        return True
    for s in svc.get("season") or []:
        if Date.fromisoformat(s["start"]) <= d <= Date.fromisoformat(s["end"]):
            return True
    return False


def service_usable(svc: dict, ctx: PlanContext) -> tuple[bool, list[str]]:
    """二次交通が訪問日に使えるか。(使えるか, 理由)。"""
    d = ctx.day
    if svc.get("status") != "operating":
        return False, ["運行状況を確認できない"]
    if not _in_season(svc, d):
        return False, ["運行期間の外"]
    if d.isoformat() in (svc.get("excluded_dates") or []):
        return False, ["運休日"]
    days = svc.get("operating_days")
    if days == "weekends_holidays" and not (d.weekday() >= 5 or ctx.holiday):
        return False, ["土日祝のみ運行"]
    if days == "specific" and d.isoformat() not in (svc.get("specific_dates") or []):
        return False, ["運行日でない"]
    b = svc.get("booking") or {}
    if b.get("min_passengers") and ctx.party < int(b["min_passengers"]):
        return False, [f"{b['min_passengers']}名以上で運行"]
    if b.get("required") and b.get("days_before") is not None:
        t = parse_hm(b.get("deadline_time")) or 23 * 60 + 59
        dl = datetime.combine(d - timedelta(days=int(b["days_before"])), time(t // 60, t % 60), tzinfo=JST)
        if ctx.now > dl:
            return False, ["予約の締切を過ぎた"]
    return True, []


def _svc_hit(svc: dict, act: Activity, site_id: str) -> Hit:
    """車なしで使える交通1件の注意。文は辞書の key と値（render が lang で文にする。データの名前・受付・運賃は
    日本語のまま。英語では引用符に入れる。設計書 field-experiment-design §7）。what・do・why は同じ日本語の文。"""
    b = svc.get("booking") or {}
    parts: list[tuple] = []
    walk = next((w for w in svc.get("walk_access") or [] if w.get("site_id") == site_id), None)
    name = ("name", ("q", svc["name"]))
    if svc["mode"] == "train" and walk:
        m = str(walk.get("minutes") or "")
        if m.startswith("0"):
            what = ("what.svc_station", (name,))
        elif re.match(r"^約?\d", m):
            what = ("what.svc_walk_min", (name, ("m", ("min", m))))
        else:
            what = ("what.svc_walk", (name, ("m", ("min", m))))
    else:
        what = ("what.svc_by", (name,))
    if b.get("required") and b.get("days_before") is not None:
        dl = b.get("deadline_time") or ""
        n = ("n", str(b["days_before"]))
        parts.append(("msg", "do.svc_book_by", (n, ("t", dl))) if dl else ("msg", "do.svc_book_days", (n,)))
    elif b.get("required"):
        parts.append(("msg", "do.svc_book", ()))
    if svc.get("phone"):
        parts.append(("msg", "do.phone", (("phone", ("tel", svc["phone"])),)))
    if svc.get("reception"):
        parts.append(("msg", "do.reception", (("text", ("q", svc["reception"])),)))
    do = (("text", ("msgs", tuple(parts), "sep.sentence")),) if parts else ()
    do_key = "text.plain" if parts else "do.timetable"
    fare = svc.get("fare_note") or ""
    return Hit(T["PLAN-ACCESS"], what=msg_text(*what), what_key=what[0], what_args=what[1],
               do=msg_text(do_key, do), do_key=do_key, do_args=do,
               why=fare, why_key="why.fare" if fare else None, why_args=(("text", ("q", fare)),) if fare else ())


def _taxi_hit(act: Activity, ctx: PlanContext, taxis: list[dict]) -> Hit:
    muni = {ctx.data.sites[s].municipality for s in act.site_ids if s in ctx.data.sites}
    picked = [t for t in taxis if any(
        w in t["name"] and set(m) & muni for w, m in TAXI_AREA_WORDS.items())] or taxis
    phones = tuple(("msg", "taxi.item", (("name", ("q", t["name"].replace("タクシー ", ""))),
                                         ("phone", ("tel", t["phone"]))))
                   for t in picked if t.get("phone"))
    fares = tuple(("msg", "fare.item", (("label", ("q", c["label"])), ("amount", f"{c['amount_jpy']:,}")))
                  for c in act.raw.get("additional_costs") or []
                  if "タクシー" in c.get("label", "") and c.get("amount_jpy"))
    # 文は辞書の key と値（render が lang で文にする。設計書 field-experiment-design §7）。do・why は同じ日本語の文
    do_args = (("phones", ("msgs", phones, "sep.slash")),) if phones else ()
    why_args = (("fares", ("msgs", fares, "sep.clause")),) if fares else ()
    r = T["PLAN-TAXI"]
    return Hit(r, do=msg_text("do.taxi", do_args, rule_do=r.do) if phones else None,
               do_key="do.taxi" if phones else None, do_args=do_args,
               # 運賃の参考が無ければ why は規則の文のまま（None：render が lang で規則の why を出す）
               why=msg_text("why.taxi_fares", why_args, rule_why=r.why) if fares else None,
               why_key="why.taxi_fares" if fares else None, why_args=why_args)


def access_without_car(act: Activity, ctx: PlanContext) -> list[Hit] | None:
    """車なしで使える手段の注意。None は手段が無い（除外）。

    乗合・シャトル・バス・船・レンタサイクルは、場所を運ぶと書かれ、運行状況・期間・運行日・
    締切・最少人数を満たすものだけ。鉄道は徒歩の場所（walk_access）に載るものだけ。
    一般のタクシーは道路で行ける場所（車で行ける体験）ならどこでも使えるが、必ず確認の注意を付ける。
    """
    site = act.first_site
    zone = ctx.data.sites[site].zone
    hits: list[Hit] = []
    if zone == "island":
        # 島へは船が使えることが先（島の中のレンタサイクルだけでは行けない）
        ferries = [f for f in ctx.data.services if f["mode"] == "ferry" and site in (f.get("serves_site_ids") or [])]
        if not any(service_usable(f, ctx)[0] for f in ferries):
            return None
    for svc in ctx.data.services:
        if svc["mode"] == "taxi":
            continue
        if svc["mode"] == "train":
            if not any(w.get("site_id") == site for w in svc.get("walk_access") or []):
                continue
        elif site not in (svc.get("serves_site_ids") or []):
            continue
        ok, _ = service_usable(svc, ctx)
        if not ok:
            continue
        hits.append(_svc_hit(svc, act, site))
        if svc.get("operating_days_confirmed") is False:
            args = (("name", ("q", svc["name"])),)
            hits.append(Hit(T["PLAN-ACCESS-DAYS"], what=msg_text("what.svc_days", args),
                            what_key="what.svc_days", what_args=args))
    if hits:
        return hits
    road = any(m in act.access_modes for m in ("car", "rental_car", "taxi"))
    if zone != "island" and road:
        taxis = [s for s in ctx.data.services if s["mode"] == "taxi" and service_usable(s, ctx)[0]]
        if taxis:
            return [_taxi_hit(act, ctx, taxis)]
    return None


# ---------------------------------------------------------------------------
# 判定の本体
# ---------------------------------------------------------------------------


def _months_ok(rule: Rule, ctx: PlanContext) -> bool:
    if rule.params.get("months_basis") == "now":
        visit = rule.params.get("visit_months")
        return (rule.months is None or ctx.now.month in rule.months) and (
            not visit or ctx.day.month in visit)
    return rule.months is None or ctx.day.month in rule.months


def _sites(act: Activity, ctx: PlanContext):
    return [ctx.data.sites[s] for s in act.site_ids if s in ctx.data.sites]


def blueline_closed(ctx: PlanContext) -> bool:
    """ブルーラインの冬期閉鎖中か。閉鎖の始まりは例年の早い方の境目（11月1日）、
    開通は年度の実績（basis=actual の開始日）があればそれ、無ければ例年の遅い方（4月30日）。"""
    d = ctx.day
    if d.month >= 11:
        return True
    if d.month > 4:
        return False
    act = ctx.data.activities.get(BLUELINE_ACTIVITY)
    for w in (act.raw.get("open_windows") or []) if act else []:
        s = _dated(w["start"])
        if s and w.get("basis") == "actual" and s.year == d.year:
            return d < s
    return True


def island_sites(act: Activity, ctx: PlanContext) -> list[str]:
    """体験の場所のうち、船でしか行けない島（地域 tobishima・zone island）の場所 ID。"""
    return [s.id for s in _sites(act, ctx) if s.area == ISLAND_AREA or s.zone == "island"]


def on_island(act: Activity, ctx: PlanContext) -> bool:
    return bool(island_sites(act, ctx))


def ferry_operating(act: Activity, ctx: PlanContext) -> bool:
    """島へ渡る定期航路が、訪問日に運航していると確認できるか（status=operating かつ期間内・運休日でない）。

    車の有無に関係なく見る（車なしの予約締切・人数は access_without_car が別に見る）。
    """
    isl = set(island_sites(act, ctx))
    for f in ctx.data.services:
        if f.get("mode") != "ferry" or not isl & set(f.get("serves_site_ids") or []):
            continue
        if f.get("status") == "operating" and _in_season(f, ctx.day) and \
                ctx.day.isoformat() not in (f.get("excluded_dates") or []):
            return True
    return False


def road1_applies(act: Activity, ctx: PlanContext) -> bool:
    return any(
        s.area == "hokodate_blueline" or any(w in s.name for w in ROAD1_SITE_WORDS) for s in _sites(act, ctx)
    )


def _participant_rules_ok(rule_id: str, ctx: PlanContext) -> bool:
    f = PARTICIPANT_CONDITIONS.get(rule_id)
    return f is None or f(ctx)


def attached_rules(act: Activity, ctx: PlanContext) -> list[Rule]:
    """添える規則（evaluator なし）のうち、月・参加者の条件が合うもの。"""
    out = []
    for rid in act.rule_ids:
        r = ctx.data.rules[rid]
        if r.evaluator is None and _months_ok(r, ctx) and _participant_rules_ok(rid, ctx):
            out.append(r)
    return out


def bear_notices(act: Activity, ctx: PlanContext, outdoor: bool) -> tuple[Hit | None, list[Hit]]:
    data = ctx.data
    notices: list[Hit] = []
    sites = _sites(act, ctx)
    # BEAR-1: 入山禁止地域（notices.json の entry_restriction が発表中）
    for n in data.notices:
        if n.get("type") == "entry_restriction" and n.get("status") in ("active", "announced", "in_effect"):
            if set(n.get("site_ids") or []) & set(act.site_ids) or "*" in (n.get("site_ids") or []):
                return Hit(data.rules["GATE-BEAR-1"], block=True), []
    if not outdoor:
        return None, []
    mountainous = any(s.zone in ("foothill", "mountain", "summit") for s in sites)
    for rid in ("GATE-BEAR-2", "GATE-BEAR-5"):
        r = data.rules[rid]
        if rid in act.rule_ids and _months_ok(r, ctx):
            notices.append(Hit(r))
    # BEAR-3: 秋田県の出没警報の期間内（警戒）
    if mountainous and any(s.prefecture == "秋田県" for s in sites):
        for n in data.notices:
            p = n.get("period") or {}
            if n.get("type") == "bear_warning" and n.get("status") == "active" and p.get("start") and p.get("end"):
                if Date.fromisoformat(p["start"]) <= ctx.day <= Date.fromisoformat(p["end"]):
                    r = data.rules["GATE-BEAR-3"]
                    args = (("title", ("q", n["title"])), ("start", p["start"]), ("end", p["end"]),
                            ("issuer", ("q", n.get("issuer", ""))))
                    notices.append(Hit(r, why=msg_text("why.bear_warning", args, rule_why=r.why),
                                       why_key="why.bear_warning", why_args=args))
                    break
    # 情報不足: クマの情報の確認日が古い（§4.5。30日［仮説］）
    if mountainous and 4 <= ctx.day.month <= 11:
        checked = [n.get("checked_at") for n in data.notices if str(n.get("type", "")).startswith("bear")]
        latest = max((Date.fromisoformat(c) for c in checked if c), default=None)
        stale = data.rules["GATE-BEAR-2"].params.get("stale_days", 30)
        if latest is None or (ctx.now.date() - latest).days >= stale:
            notices.append(Hit(T["PLAN-BEAR-STALE"]))
    return None, notices


@dataclass
class _Gate:
    """evaluate の各ゲートが共有する 1 件分の入力と、ここまでに集めた注意（notices）。"""

    act: Activity
    ctx: PlanContext
    rain_mode: bool
    ev: Evaluated
    notices: list[Hit] = field(default_factory=list)
    attached: list = field(default_factory=list)
    placements: dict[tuple[int, int], list[Hit]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.data = self.ctx.data
        self.R = self.data.rules
        self.sites = _sites(self.act, self.ctx)
        self.zones = {s.zone for s in self.sites}
        self.site = self.data.site_of(self.act)
        self.outdoor = self.act.indoor_outdoor != "indoor"

    def stage_attached(self, stage: int) -> None:
        """体験に添える規則のうち、この段（①〜⑧）のものを注意に足す。"""
        self.notices.extend(Hit(r) for r in self.attached if r.stage == stage)


def _gate_candidate(g: _Gate) -> Hit | None:
    """候補の抽出（§3.2 #3）：宿泊、有効期限切れ。"""
    act, ctx = g.act, g.ctx
    if act.band >= 5:
        return Hit(T["PLAN-STAY"], block=True)
    if act.valid_until and ctx.day > Date.fromisoformat(act.valid_until):
        return Hit(T["PLAN-EXPIRED"], block=True, why=f"有効期限は{act.valid_until}です",
                         why_key="why.expired", why_args=(("d", act.valid_until),))
    return None


def _gate_attached_1_2(g: _Gate) -> Hit | None:
    """① 事業者適格性・② 法規制（添える規則のみ）。"""
    g.stage_attached(1)
    g.stage_attached(2)
    return None


def _gate_volcano(g: _Gate) -> Hit | None:
    """③ 火山。"""
    act, ctx, R, zones, notices = g.act, g.ctx, g.R, g.zones, g.notices
    level = ctx.volcano_level()
    if level is not None and level >= 2:
        high = bool(zones & {"summit", "mountain"}) or act.category == "hiking_mountaineering"
        if level >= 4:
            return Hit(R["GATE-VOL-4"], block=True)
        if level >= 3 and high:
            return Hit(R["GATE-VOL-3"], block=True)
        if high:
            return Hit(R["GATE-VOL-2"], block=True)
    if level is None and zones & {"summit", "mountain"}:
        notices.append(Hit(T["PLAN-VOL-UNKNOWN"]))
    g.stage_attached(3)
    return None


def _gate_weather(g: _Gate) -> Hit | None:
    """④ 気象・積雪・クマ。"""
    act, ctx, R, sites, zones, site, outdoor, rain_mode, notices = g.act, g.ctx, g.R, g.sites, g.zones, g.site, g.outdoor, g.rain_mode, g.notices
    if ctx.warnings_apply and ctx.weather is not None:
        ws = [w for s in {x.municipality for x in sites} for w in warnings_for(ctx.weather, s)]
        if any(w.level == "special" for w in ws):
            return Hit(R["GATE-WX-1"], block=True)
        p2 = R["GATE-WX-2"].params
        if any(w.level == "warning" and w.kind in p2["types"] for w in ws) and outdoor and (
            act.difficulty >= 2 or act.weather >= 3 or act.category == "water"
        ):
            return Hit(R["GATE-WX-2"], block=True)
        adv = any(w.level in ("advisory", "warning") and w.kind in R["GATE-WX-3"].params["types"] for w in ws)
        if adv and act.difficulty >= 4:
            return Hit(R["GATE-WX-3"], block=True)
        if adv and 2 <= act.difficulty <= 3:
            notices.append(Hit(R["GATE-WX-4"]))
    if ctx.warnings_apply and not ctx.warnings_known and (
        zones & {"summit", "mountain"} or (outdoor and act.weather >= 3)
    ):
        notices.append(Hit(T["PLAN-WX-UNKNOWN"], link_id=f"jma_warning_{PREF_KEY.get(site.prefecture, '')}"))
    if rain_mode:
        if not rain_ok(act):
            key = {"snow": "what.rain_mode_snow", "likely": "what.rain_mode_likely", "asked": "what.rain_mode_asked"}.get(
                ctx.rain_basis(PREF_CODE.get(site.prefecture, "")))
            if key:  # 予報の文が雨でないとき（雪・くもり・利用者の指定）は、「雨の予報のため」と言わない
                return Hit(T["PLAN-RAIN-MODE"], block=True, what=msg_text(key), what_key=key)
            return Hit(T["PLAN-RAIN-MODE"], block=True)
        if act.weather == 2:
            notices.append(Hit(T["PLAN-RAIN"]))
    if "GATE-SNOW-5" in act.rule_ids and ctx.day.month in R["GATE-SNOW-5"].params.get("months", []):
        return Hit(R["GATE-SNOW-5"], block=True)
    if "GATE-SNOW-7" in act.rule_ids and act.self_guided and ctx.day.month in R["GATE-SNOW-7"].params.get("months", []):
        return Hit(R["GATE-SNOW-7"], block=True)
    bear_block, bear_notes = bear_notices(act, ctx, outdoor)
    if bear_block:
        return bear_block
    notices.extend(bear_notes)
    g.stage_attached(4)
    return None


def _gate_road_facility(g: _Gate) -> Hit | None:
    """⑤ 道路・航路・施設。"""
    act, ctx, R, data, notices = g.act, g.ctx, g.R, g.data, g.notices
    if road1_applies(act, ctx) and blueline_closed(ctx):
        return Hit(R["GATE-ROAD-1"], block=True)
    if on_island(act, ctx):
        # 飛島は船でしか行けない。体験の gating_rule_ids に関係なく航路の規則を当てる（§13.5）
        if ctx.day.month in R["GATE-FERRY-2"].params.get("months", []):
            return Hit(R["GATE-FERRY-2"], block=True)
        if not ferry_operating(act, ctx):
            return Hit(T["PLAN-FERRY-UNCONFIRMED"], block=True)
        if "GATE-FERRY-1" not in act.rule_ids:
            notices.append(Hit(R["GATE-FERRY-1"]))
    elif "GATE-FERRY-2" in act.rule_ids and ctx.day.month in R["GATE-FERRY-2"].params.get("months", []):
        return Hit(R["GATE-FERRY-2"], block=True)
    if act.status == "suspended" or any(
        facility_closed(f) and act.id in (f.get("affects_activity_ids") or []) for f in data.facilities
    ):
        return Hit(R["GATE-FAC-1"], block=True)
    if "GATE-FAC-2" in act.rule_ids and R["GATE-FAC-2"].params.get("facility", "") in act.title:
        for c in R["GATE-FAC-2"].params.get("closed", []):
            if "months" in c and ctx.day.month in c["months"] and (
                ctx.day.weekday() >= 5 or ctx.holiday):
                return Hit(R["GATE-FAC-2"], block=True)
            if "from" in c and _md_range_contains(_md(c["from"]), _md(c["to"]), ctx.day) and ctx.day.weekday() == 1:
                return Hit(R["GATE-FAC-2"], block=True)
    g.stage_attached(5)
    return None


def _gate_time(g: _Gate) -> Hit | None:
    """⑥ 時間：期間・休業日・時刻。置ける枠は g.placements に残す。"""
    act, ctx, notices = g.act, g.ctx, g.notices
    season, edge = season_check_msg(act, ctx.day)
    if season == "out":
        wmsg = season_out_msg(act, ctx.day)
        wtxt = msg_text(*wmsg) if wmsg else None
        return Hit(T["PLAN-SEASON"], block=True, what=wtxt,
                         do=msg_text("do.season_days") if wtxt else None,
                         what_key=wmsg[0] if wmsg else None, what_args=wmsg[1] if wmsg else (),
                         do_key="do.season_days" if wtxt else None)
    if season == "unknown":
        return Hit(T["PLAN-SEASON-UNKNOWN"], block=True)
    if season == "edge":
        return Hit(T["PLAN-SEASON-EDGE"], block=True, what=msg_text(*edge), what_key=edge[0],
                         what_args=edge[1])
    if season == "typical_short":
        notices.append(Hit(T["PLAN-SEASON-TYPICAL"]))
    closed, unparsed = hours_check(act, ctx.day)
    if closed:
        cmsg = closed_msg(act, ctx.day)
        return Hit(T["PLAN-HOURS-CLOSED"], block=True, what=arg_text(cmsg) if cmsg else None,
                         what_key="what.closed" if cmsg else None, what_args=(("text", cmsg),) if cmsg else ())
    if unparsed:
        rows = hours_rows(act, ctx.day)
        txt = "／".join(dict.fromkeys(
            (r.get("closed_rule") or {}).get("unparsed") or "、".join(r.get("closed_days") or [])
            for r in rows if (r.get("closed_rule") or {}).get("unparsed") or (
                r.get("closed_rule") is None and r.get("closed_days"))))
        notices.append(Hit(T["PLAN-HOURS-UNPARSED"], why=txt, why_key="why.unparsed",
                           why_args=(("text", ("q", txt)),)))
    placements = _time_placements(act, ctx)
    if isinstance(placements, Hit):
        return placements
    g.placements = placements
    g.stage_attached(6)
    return None


def _gate_booking(g: _Gate) -> Hit | None:
    """⑦ 予約・定員。"""
    act, ctx, R, notices = g.act, g.ctx, g.R, g.notices
    b = act.raw.get("booking") or {}
    dl = booking_deadline(act, ctx.day)
    if dl is not None and ctx.now > dl:
        return Hit(R["GATE-LEAD-1"], block=True, why=f"{R['GATE-LEAD-1'].why}（締切 {_dt_label(dl)}）",
                         why_key="why.deadline", why_args=(("d", ("dt", dl)),))
    cap = act.raw.get("capacity") or {}
    if cap.get("max_participants") and ctx.party > int(cap["max_participants"]):
        return Hit(R["GATE-CAP-1"], block=True)
    if cap.get("min_participants_to_run") and ctx.party < int(cap["min_participants_to_run"]):
        return Hit(R["GATE-SOLO-4"], block=True)
    opens = booking_opens(act, ctx.day)
    if opens is not None and ctx.now < opens:
        notices.append(Hit(R["GATE-LEAD-2"], what=f"予約の受付は{_dt_label(opens)}からです",
                           what_key="what.booking_opens", what_args=(("d", ("dt", opens)),)))
    if b.get("required"):
        # 締切の文は辞書の key で lang に合わせ、予約の注記（データの原文）は英語では引用符に入れる（最終レビュー I1・§7.1）
        bnote = b.get("note") or ""
        notices.append(Hit(
            T["PLAN-BOOKING"],
            what=f"予約が必要です。締切は{_dt_label(dl)}までです" if dl else None,
            what_key="what.booking_deadline" if dl else None,
            what_args=(("d", ("dt", dl)),) if dl else (),
            why=bnote, why_key="text.plain" if bnote else None,
            why_args=(("text", ("q", bnote)),) if bnote else (),
        ))
    g.stage_attached(7)
    return None


def _gate_party(g: _Gate) -> Hit | None:
    """⑧ 参加者・体力・車なし。"""
    act, ctx, R, sites, site, outdoor, notices, ev = g.act, g.ctx, g.R, g.sites, g.site, g.outdoor, g.notices, g.ev
    if act.difficulty >= 5 and ctx.party == 1:
        return Hit(R["GATE-SOLO-2"], block=True)
    if ctx.party == 1 and outdoor and (ctx.day.month in WINTER_MONTHS or act.category == "snow"):
        return Hit(R["GATE-SOLO-3"], block=True)
    age = act.raw.get("age_policy") or {}
    if age.get("min_school_grade") in MIN_GRADE and GRADE_RANK[ctx.youngest] < MIN_GRADE[age["min_school_grade"]]:
        return Hit(R["GATE-AGE-1"], block=True)
    if "kids" in ctx.preferences and ctx.youngest == "none" and age:
        return Hit(R["GATE-AGE-3"], block=True)
    if age.get("min_age") and age["min_age"] >= 20 and ctx.youngest != "none":
        return Hit(R["GATE-AGE-3"], block=True)
    if age.get("max_age") and age["max_age"] <= 75 and ctx.has_75plus:
        return Hit(R["GATE-AGE-7"], block=True)
    if "GATE-AGE-4" in act.rule_ids and ctx.has_car:
        notices.append(Hit(R["GATE-AGE-4"]))
    wc = (act.raw.get("accessibility") or {}).get("wheelchair", "unknown")
    if ctx.wheelchair and wc == "not_accessible":
        return Hit(R["GATE-MOBILITY-1"], block=True)
    if ctx.wheelchair and wc == "unknown":
        # 12編 GATE-MOBILITY-2 は WARN だが、屋外・半屋外は除外する（§13.5。確認できない体験だけの
        # プランは誤解を生み、LLM が「車椅子で回れる」と言い切ってしまうため）。屋内は注意のまま
        if act.indoor_outdoor != "indoor":
            return Hit(T["PLAN-WHEELCHAIR-UNKNOWN"], block=True)
        notices.append(Hit(R["GATE-MOBILITY-2"]))
    if ctx.wheelchair and wc == "partial":
        # 車椅子の注記はデータの原文。英語では引用符に入れる（最終レビュー I1・§7.1）
        wnote = (act.raw.get("accessibility") or {}).get("note") or ""
        notices.append(Hit(T["PLAN-WHEELCHAIR-PARTIAL"], why=wnote, why_key="text.plain" if wnote else None,
                           why_args=(("text", ("q", wnote)),) if wnote else ()))
    pets = act.raw.get("pets", "unknown")
    if ctx.pets and pets == "prohibited":
        r3 = R["GATE-MOBILITY-3"]
        if any(w in site.name for w in r3.params.get("sites", [])):
            return Hit(r3, block=True)
        return Hit(T["PLAN-PETS"], block=True)
    if ctx.pets and pets not in ("allowed", "leashed_only"):
        return Hit(R["GATE-MOBILITY-4"], block=True)
    if act.difficulty >= 5:
        return Hit(T["PLAN-L5"], block=True)
    fcap, lcap = EFFORT_CAPS[ctx.effort]
    chosen_preference = bool(ctx.preferences) and act.id in (set(ctx.day_shape.edit_protected or []))
    if (act.fitness > fcap or act.difficulty > lcap) and not chosen_preference:
        return Hit(T["PLAN-EFFORT"], block=True, why=f"今の目安は「{EFFORT_LABELS[ctx.effort]}」です",
                         why_key="why.effort_now", why_args=(("label", ("t", f"effort.{ctx.effort}")),))
    if ctx.difficulty_cap is not None and act.difficulty > ctx.difficulty_cap:
        return Hit(T["PLAN-STEEP"], block=True)
    if not ctx.has_car:
        acc = access_without_car(act, ctx)
        if acc is None:
            return Hit(T["PLAN-NOCAR"], block=True)
        ev.access = acc
    g.stage_attached(8)
    return None


# ①〜⑧ の順。上の段で除外したら、下の段は評価しない（最初に Hit を返したゲートで止まる）
_GATES = (
    _gate_attached_1_2,
    _gate_volcano,
    _gate_weather,
    _gate_road_facility,
    _gate_time,
    _gate_booking,
    _gate_party,
)


def evaluate(act: Activity, ctx: PlanContext, rain_mode: bool) -> Evaluated:
    """1件を12編3.1の順に判定する（候補の抽出 → ①〜⑧）。上の段で除外したら下の段は評価しない。"""
    ev = Evaluated(act=act)
    g = _Gate(act, ctx, rain_mode, ev)
    block = _gate_candidate(g)
    if block is None:
        g.attached = attached_rules(act, ctx)
        for gate in _GATES:
            block = gate(g)
            if block is not None:
                break
    if block is not None:
        ev.block = block
        return ev
    ev.notices = g.notices
    ev.placements = g.placements
    return ev


def _time_placements(act: Activity, ctx: PlanContext) -> dict[tuple[int, int], list[Hit]] | Hit:
    """枠の時刻で評価する規則（営業時間・DAY-1/2/3/5・WX-7）。置ける枠が無ければ理由の Hit。

    長さ0の枠（今日の過ぎた枠・出発より前・終了より後：ctx.passed）にかかる置き方はしない。
    枠の時刻は ctx.bounds（出発・終了時刻と今の時刻を織り込んだ境目。設計書 field-experiment-design §5.2）。
    """
    R = ctx.data.rules
    if "GATE-DAY-3" in act.rule_ids and ctx.start > ctx.sun.dawn:
        return Hit(R["GATE-DAY-3"], block=True)
    out = {}
    first_fail = None
    need = required_minutes(act)
    starts = {ctx.start, 780, ctx.sun.sunrise}
    starts.update(parse_hm(r.get("open")) for r in hours_rows(act, ctx.day))
    for begin in sorted(x for x in starts if x is not None and ctx.start <= x and x+need <= ctx.end):
        result = time_check(act, ctx, begin, begin+need)
        if isinstance(result, Hit):
            first_fail = first_fail or result
        else:
            period = 0 if begin < 720 else 2
            out[(period, min(3-period, 1+int(begin < 720 < begin+need)+int(begin < 780 < begin+need)))] = result
    return out or first_fail or Hit(T["PLAN-HOURS-TIME"], block=True)


def time_check(act: Activity, ctx: PlanContext, start: int, end_slot: int) -> list[Hit] | Hit:
    """開始 start（分）から end_slot までの間に置くときの、時刻の規則。不可なら理由の Hit（block）。

    1つの枠に2件を置くとき（D1b）は、2件目を「枠の開始＋1件目の所要」から評価する。
    1件目は「枠の開始〜枠の開始＋所要」の間で評価する（後ろの時間を2件目に渡すため）。
    """
    R = ctx.data.rules
    need = required_minutes(act)
    if end_slot - start < need:
        return Hit(T["PLAN-HOURS-TIME"], block=True)
    end = start + need
    rows = [r for r in hours_rows(act, ctx.day) if parse_hm(r.get("open")) is not None and parse_hm(r.get("close")) is not None]
    outdoor = act.indoor_outdoor != "indoor"
    zones = {s.zone for s in _sites(act, ctx)}
    fc = ctx.forecast(PREF_CODE.get(ctx.data.site_of(act).prefecture, ""))
    heat = R["GATE-WX-7"].params
    # 気温の参考値（環境省 熱中症予防情報サイトの運動に関する指針）: 31℃以上＝暑さ指数28以上（厳重警戒）、
    # 35℃以上＝暑さ指数31以上（運動は原則中止）。予報が無ければ7〜8月に31℃の文を添える
    hot = (fc.temp_max is not None and fc.temp_max >= heat.get("tmax_c", 31)) if fc else (
        ctx.day.month in heat.get("fallback_months", []))
    danger = bool(fc and fc.temp_max is not None and fc.temp_max >= heat.get("tmax_c_danger", 35))
    hits: list[Hit] = []
    if rows:
        fits = any(
            min(end_slot, parse_hm(r["close"])) - max(start, parse_hm(r["open"]))
            >= need
            for r in rows
        )
        if not fits:
            hrs = "、".join(f"{r['open']}〜{r['close']}" for r in rows)
            return Hit(T["PLAN-HOURS-TIME"], block=True, why=f"営業時間は{hrs}です", why_key="why.hours",
                       why_args=(("hrs", ("hours", tuple((r["open"], r["close"]) for r in rows))),))
    if "GATE-DAY-3" in act.rule_ids and start > ctx.sun.dawn:
        return Hit(R["GATE-DAY-3"], block=True)
    if "GATE-DAY-5" in act.rule_ids:
        p = R["GATE-DAY-5"].params
        if start >= 12 * 60 or start > parse_hm(p["deadline"]) or end > parse_hm(p.get("descend_by", "16:00")):
            return Hit(R["GATE-DAY-5"], block=True)
    if act.difficulty >= 2 and end > ctx.sun.dusk:
        return Hit(R["GATE-DAY-2"], block=True)
    if outdoor and start < ctx.sun.sunrise and "GATE-DAY-3" not in act.rule_ids:
        return Hit(T["PLAN-DAYLIGHT-START"], block=True)
    if outdoor and end > ctx.sun.sunset - 60:
        hits.append(Hit(R["GATE-DAY-1"], what=f"{R['GATE-DAY-1'].what}（日の入り {hm(ctx.sun.sunset)}）",
                        what_key="what.sunset", what_args=(("t", hm(ctx.sun.sunset)),)))
    if outdoor and hot and zones & set(R["GATE-WX-7"].params.get("zones", [])) and end > 13 * 60:
        dt = heat.get("danger_text") or {}
        # 35℃以上の文はデータ（params.danger_text）。英語は辞書の heat.danger_*（日本語はデータと同じ。テストで照合）
        hits.append(Hit(R["GATE-WX-7"], what=dt.get("what"), do=dt.get("do"), why=dt.get("why"),
                        what_key="heat.danger_what" if dt.get("what") else None,
                        do_key="heat.danger_do" if dt.get("do") else None,
                        why_key="heat.danger_why" if dt.get("why") else None) if danger
                    else Hit(R["GATE-WX-7"]))
    return hits


def evening_ok(act: Activity, ctx: PlanContext, start: int, end: int) -> bool:
    """夕方以後は、街・海辺の屋内で営業時間を確かめられる体験だけ。"""
    sites = _sites(act, ctx)
    if act.indoor_outdoor != "indoor" or not sites or any(s.zone not in ("town", "coast") for s in sites):
        return False
    for row in hours_rows(act, ctx.day):
        opened, closed = parse_hm(row.get("open")), parse_hm(row.get("close"))
        admission = parse_hm(row.get("last_admission"))
        if row.get("last_admission") and admission is None:
            continue
        if opened is not None and closed is not None and opened <= start and end <= closed and (
                admission is None or start <= admission):
            return True
    return False
