"""組んだプランの再判定

gates.py とは別に書いた検査器で、gates の関数は使わず、データと条件から直接もう一度確かめる。
違反があればその組を捨てて次点を採る（assemble）。安全の不変条件のテストでも使う。
確かめるのは、時刻（重なり・移動の間隔・昼）、件数と重複、今日の計画の窓、入れてはいけない体験、必ず付く注意。
"""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import cast

from app.catalog.activity_store import Activity, PlanningData, Site
from app.schemas.plan import PlanPayload, PlanState
from app.schemas.weather import WeatherContext
from app.usecases.i18n import english_rule_text
from app.usecases.planning.core import gates
from app.usecases.planning.core.assemble import (
    Assembled,
    AssembleResult,
    Evaluator,
    Item,
    assemble,
    is_usable,
    mode_for,
)
from app.usecases.planning.core.dates import is_holiday, parse_hm
from app.usecases.planning.core.origin import return_point
from app.usecases.planning.core.plan_context import SLOT_NAMES, PlanContext
from app.usecases.planning.core.travel import origin_minutes, round5, travel_minutes

JST = timezone(timedelta(hours=9))
_DEFAULT_MIN = {1: 60, 2: 180, 3: 360, 4: 360}
_EFFORT = {"easy": (2, 1), "normal": (3, 2), "hard": (5, 4)}
_GRADE = {"preschool": 0, "elementary_low": 1, "elementary_high": 4, "junior_high_plus": 7, "none": 99}
_MIN_GRADE = {"elementary_1": 1, "elementary_3": 3, "elementary_4": 4, "junior_high_1": 7, "high_school_1": 10}
_WARN_TYPES = ("大雨", "暴風", "大雪", "暴風雪", "波浪")


def _participant_ok(rule_id: str, ctx) -> bool:
    """添える規則のうち、参加者の条件があるもの（gate_rules.json の applies_when）に合うか"""
    if rule_id in ("GATE-SOLO-1", "GATE-SOLO-5"):
        return ctx.party == 1
    if rule_id == "GATE-AGE-2":
        return ctx.youngest in ("preschool", "elementary_low")
    if rule_id == "GATE-AGE-5":
        return ctx.youngest != "none"
    if rule_id == "GATE-AGE-6":
        return ctx.youngest == "junior_high_plus"
    return True


def required_rule_ids(act, ctx) -> set[str]:
    """この体験のカードに必ず付く規則 ID"""
    out = set()
    for rid in act.rule_ids:
        r = ctx.data.rules[rid]
        if r.evaluator is not None or not _participant_ok(rid, ctx):
            continue
        if r.params.get("months_basis") == "now":
            if (r.months and ctx.now.month not in r.months) or (
                r.params.get("visit_months") and ctx.day.month not in r.params["visit_months"]
            ):
                continue
        elif r.months and ctx.day.month not in r.months:
            continue
        out.add(rid)
    if "GATE-AGE-4" in act.rule_ids and ctx.has_car:
        out.add("GATE-AGE-4")
    for rid in ("GATE-BEAR-2", "GATE-BEAR-5"):
        r = ctx.data.rules[rid]
        if rid in act.rule_ids and (not r.months or ctx.day.month in r.months) and act.indoor_outdoor != "indoor":
            out.add(rid)
    wc = (act.raw.get("accessibility") or {}).get("wheelchair", "unknown")
    if ctx.wheelchair and wc == "unknown":
        out.add("GATE-MOBILITY-2")
    if any(
        ctx.data.sites[s].area == "tobishima" or ctx.data.sites[s].zone == "island"
        for s in act.site_ids
        if s in ctx.data.sites
    ):
        out.add("GATE-FERRY-1")  # 島は船でしか行けない（体験の規則に無くても付ける）
    return out


def _window_ok(act, d: Date) -> bool:
    """期間の再判定（年度の値があればそれ。無ければ例年で、長い窓の境目 TYPICAL_EDGE_DAYS 日以内は不可）"""
    ws = act.raw.get("open_windows") or []
    full = [w for w in ws if len(w["start"]) == 10 and len(w["end"]) == 10]
    rel = [w for w in full if int(w["start"][:4]) <= d.year <= int(w["end"][:4])]
    if rel:
        return any(
            Date.fromisoformat(w["start"]) <= d <= Date.fromisoformat(w["end"])
            and d.isoformat() not in (w.get("exceptions") or [])
            for w in rel
        )
    for w in ws:
        if w.get("year") is not None or len(w["start"]) == 10:
            continue
        sm, sd = map(int, w["start"][-5:].split("-"))
        em, ed = map(int, w["end"][-5:].split("-"))
        for y in (d.year - 1, d.year):
            try:
                s = Date(y, sm, sd)
                e = Date(y + (1 if (em, ed) < (sm, sd) else 0), em, ed)
            # 存在しない日付（2/29 など）の年は飛ばす
            except ValueError:
                continue
            if not (s <= d <= e):
                continue
            n = (e - s).days + 1
            if (
                n >= 350
                or n <= 28
                or ((d - s).days >= gates.TYPICAL_EDGE_DAYS and (e - d).days >= gates.TYPICAL_EDGE_DAYS)
            ):
                return True
    return False


def _weekly_closed(act, d: Date, holiday: bool) -> bool:
    rows = [r for r in act.raw.get("operating_hours") or [] if not r.get("months") or d.month in r["months"]]
    if not rows:
        return False
    for r in rows:
        cr = r.get("closed_rule")
        if cr is None:
            return False
        closed = d.weekday() in (cr.get("weekdays") or []) and not (holiday and cr.get("holiday_shift"))
        for rg in cr.get("closed_ranges") or []:
            s, e = tuple(map(int, rg["start"].split("-"))), tuple(map(int, rg["end"].split("-")))
            k = (d.month, d.day)
            if (s <= k <= e) if s <= e else (k >= s or k <= e):
                closed = True
        if not closed:
            return False
    return True


def hours_fit(act, d: Date, start: int, end_limit: int, need: int) -> bool:
    """営業時間（開店・閉店の時刻があるもの）に、置いた時間帯が必要な長さだけ入るか"""

    def mins(x):
        try:
            hh, mm = map(int, str(x).strip()[:5].split(":"))
            return hh * 60 + mm
        except (ValueError, AttributeError):
            return None

    rows = [r for r in act.raw.get("operating_hours") or [] if not r.get("months") or d.month in r["months"]]
    rows = [(mins(r.get("open")), mins(r.get("close"))) for r in rows]
    rows = [(o, c) for o, c in rows if o is not None and c is not None]
    if not rows:
        return True
    return any(min(end_limit, c) - max(start, o) >= need for o, c in rows)


def _spot_ok(spot, ctx, begin, end):
    """昼の場所の営業の再検査（gates とは別の実装で、共有するのは境目の日数の定数だけ）"""
    if spot.open_windows and not _window_ok(SimpleNamespace(raw={"open_windows": spot.open_windows}), ctx.day):
        return False
    rule, d = spot.closed_rule or {}, ctx.day

    # 定休（曜日・第n曜日）に当たる日か
    def scheduled(x):
        return x.weekday() in (rule.get("weekdays") or []) or any(
            x.weekday() == n["weekday"] and (x.day - 1) // 7 + 1 == n["nth"] for n in rule.get("nth_weekdays") or []
        )

    # 休業の期間（年をまたぐ指定を含む）
    for row in rule.get("closed_ranges") or []:
        a, b = tuple(map(int, row["start"].split("-"))), tuple(map(int, row["end"].split("-")))
        md = (d.month, d.day)
        if a <= md <= b if a <= b else md >= a or md <= b:
            return False
    if rule.get("open_weekdays_only") is not None and d.weekday() not in rule["open_weekdays_only"]:
        return False
    for row in rule.get("extra") or []:
        if d.month in (row.get("months") or range(1, 13)) and (
            d.weekday() in (row.get("weekdays") or []) or (row.get("holidays") and is_holiday(d))
        ):
            return False
    # 定休が祝日に当たると翌平日に休む指定。直前の連続する祝日に定休があれば今日が休み
    shift = rule.get("holiday_shift") == "next_weekday"
    if scheduled(d) and not (shift and is_holiday(d)):
        return False
    if shift and not is_holiday(d):
        previous = d - timedelta(days=1)
        while is_holiday(previous):
            if scheduled(previous):
                return False
            previous -= timedelta(days=1)
    # 営業時間に、置いた時間帯がすべて入るか
    if spot.hours:
        rows = [r for r in spot.hours if not r.get("months") or d.month in r["months"]]

        def minutes(s):
            h, m = map(int, s.split(":"))
            return h * 60 + m

        if not any(minutes(r["open"]) <= begin and end <= minutes(r["close"]) for r in rows):
            return False
    return True


def _check_timeline(plan: Assembled, ctx: PlanContext, v: list[str]) -> None:
    """時刻の検査：件数・お昼の数、行ごとの重なり・移動の間隔・お昼の窓（違反は v に足す）"""
    # 時刻の順に並べ、体験の件数とお昼の数を確かめる
    rows = sorted(plan.items, key=lambda it: (it.begin if it.begin is not None else -1, it.start))
    previous_end, located = ctx.start, None
    activities = [it for it in rows if it.act]
    if (
        not 1
        <= len(activities)
        <= 4
        + int(
            bool(
                ctx.day_shape.addon
                and any(it.act is not None and it.act.id == ctx.day_shape.addon for it in activities)
            )
        )
    ):
        v.append("activity count must be 1..4")
    packed_owner = any(
        it.act is not None
        and it.act.band in (3, 4)
        and it.begin is not None
        and it.end is not None
        and it.begin <= 720
        and it.end >= 780
        for it in activities
    )
    lunch_rows = [it for it in rows if getattr(it, "kind", None) == "lunch"]
    if ctx.start < 720 and ctx.end >= 810 and not ctx.day_shape.lunch_skip and len(lunch_rows) != 1:
        v.append("lunch required")
    # 行ごとの時刻・昼の場所・弁当・重なりを確かめる
    for it in rows:
        if it.begin is None or it.end is None:
            v.append("missing timeline")
            continue
        if getattr(it, "spot", None) and not _spot_ok(it.spot, ctx, it.begin, it.end):
            v.append("closed lunch spot")
        if getattr(it, "packed", False):
            if not 690 <= it.begin <= 810 or it.end - it.begin != 60:
                v.append("packed lunch outside lunch window")
            if not packed_owner:
                v.append("packed lunch without long activity")
            continue
        if it.begin < previous_end or it.begin < ctx.start or it.end > ctx.end or it.end <= it.begin:
            v.append("overlap or outside day")
        previous_end = it.end
        spot = getattr(it, "spot", None)
        site = it.act.first_site if it.act else spot.site_id if spot else None
        # 前の行（無ければ出発点）からの移動と、帰りの移動が時間に収まるか
        if site:
            if located:
                prev, prev_site = located
                minutes, _ = travel_minutes(ctx.data, prev_site, site)
                if it.begin < cast(int, prev.end) + round5(minutes):  # prev は上で end が None でないと確かめた行
                    v.append("missing travel time")
            elif ctx.origin:
                minutes, _ = origin_minutes(ctx.data, ctx.origin, site)
                if it.begin < ctx.start + round5(minutes):
                    v.append("missing origin travel time")
            if return_point(ctx):
                minutes, _ = origin_minutes(ctx.data, return_point(ctx), site)
                if it.end + round5(minutes) > ctx.end:
                    v.append("return exceeds day")
            located = it, site
        if getattr(it, "kind", None) == "lunch":
            if not 690 <= it.begin <= 810 or it.end - it.begin != 60:
                v.append("lunch outside 11:30–14:30")


def _evening_violation(a: Activity, ctx: PlanContext, start: int, end_slot: int) -> bool:
    """ベースの終わり（延長前）より後に及ぶ体験が、夕方以後の条件を満たさないか"""
    d = ctx.day
    rows = [r for r in a.raw.get("operating_hours") or [] if not r.get("months") or d.month in r["months"]]
    fits = False
    for row in rows:
        opened, closed = parse_hm(row.get("open")), parse_hm(row.get("close"))
        admission = parse_hm(row.get("last_admission"))
        if row.get("last_admission") and admission is None:
            continue
        if (
            opened is not None
            and closed is not None
            and opened <= start
            and end_slot <= closed
            and (admission is None or start <= admission)
        ):
            fits = True
    return (
        ctx.day_shape.evening_until is None
        or a.indoor_outdoor != "indoor"
        or not a.site_ids
        or any(ctx.data.sites[s].zone not in ("town", "coast") for s in a.site_ids)
        or not fits
    )


def _check_time_fit(
    a: Activity, ctx: PlanContext, tag: str, start: int, end_slot: int, need: int, v: list[str]
) -> None:
    """体験の時間：夕方以後・所要・営業時間"""
    if end_slot > ctx.base_end and _evening_violation(a, ctx, start, end_slot):
        v.append(f"{tag}: 夕方以後の条件を満たさない")
    if start + need > end_slot:
        v.append(f"{tag}: insufficient duration")
    if not hours_fit(a, ctx.day, start, end_slot, need):
        v.append(f"{tag}: 営業時間の外")


def _check_status(a: Activity, ctx: PlanContext, tag: str, v: list[str]) -> None:
    """体験そのものの状態：宿泊・外した・苦手・休止・有効期限・期間・休業日"""
    d = ctx.day
    if a.band >= 5:
        v.append(f"{tag}: 宿泊を伴う")
    if a.id in ctx.dismissed:
        v.append(f"{tag}: 外した体験")
    if a.primary_tag in ctx.avoid:
        v.append(f"{tag}: 苦手な関心")
    if a.status == "suspended":
        v.append(f"{tag}: 休止中")
    if a.valid_until and d > Date.fromisoformat(a.valid_until):
        v.append(f"{tag}: 有効期限切れ")
    if not _window_ok(a, d):
        v.append(f"{tag}: 期間外（または例年の境目）")
    if _weekly_closed(a, d, ctx.holiday):
        v.append(f"{tag}: 休業日")


def _check_hazards(
    plan: Assembled,
    a: Activity,
    ctx: PlanContext,
    tag: str,
    sites: list[Site],
    outdoor: bool,
    level: int | None,
    warnings_apply: bool,
    v: list[str],
) -> None:
    """火山・警報・雨の日版・島の船と冬の島（level は噴火警戒レベル、warnings_apply は警報を見る日か）"""
    d, w = ctx.day, ctx.weather
    zones = {s.zone for s in sites}
    if level is not None and level >= 2 and (zones & {"summit", "mountain"} or a.category == "hiking_mountaineering"):
        v.append(f"{tag}: 噴火警戒レベル{level}で山上・登山")
    if level is not None and level >= 4:
        v.append(f"{tag}: 噴火警戒レベル{level}")
    if warnings_apply and w is not None:
        mine = [x for x in w.warnings if x.municipality in {s.municipality for s in sites}]
        if any(x.level == "special" for x in mine):
            v.append(f"{tag}: 特別警報")
        if (
            outdoor
            and any(x.level == "warning" and x.kind in _WARN_TYPES for x in mine)
            and (a.difficulty >= 2 or a.weather >= 3 or a.category == "water")
        ):
            v.append(f"{tag}: 警報の中の屋外の山歩き・水上")
        if a.difficulty >= 4 and any(x.kind in _WARN_TYPES for x in mine):
            v.append(f"{tag}: 注意報の中の高山帯")
    if (
        plan.mode
        if getattr(plan, "area", None) not in ctx.data.areas or ctx.data.site_of(a).area == plan.area
        else mode_for(ctx, ctx.data.site_of(a).area)
    ) == "rain" and not (a.weather <= 1 or (a.weather == 2 and a.difficulty <= 1 and a.band <= 2)):
        v.append(f"{tag}: 雨の日版に天気の影響の大きい体験")
    island = any(s.zone == "island" or s.area == "tobishima" for s in sites)
    if island and not any(
        f["mode"] == "ferry"
        and f.get("status") == "operating"
        and set(a.site_ids) & set(f.get("serves_site_ids") or [])
        and (
            f.get("year_round")
            or any(Date.fromisoformat(x["start"]) <= d <= Date.fromisoformat(x["end"]) for x in f.get("season") or [])
        )
        for f in ctx.data.services
    ):
        v.append(f"{tag}: 島へ渡る船の運航を確認できない")
    if island and d.month in (10, 11, 12, 1, 2, 3):
        v.append(f"{tag}: 冬の飛島日帰り（島の体験）")


def _check_party(it: Item, a: Activity, ctx: PlanContext, tag: str, outdoor: bool, v: list[str]) -> None:
    """同行者・本人の条件：体力・急な道・L5・1人の雪・年齢・ペット・車椅子・車なし"""
    d = ctx.day
    fcap, lcap = _EFFORT[ctx.effort]
    chosen_preference = bool(ctx.preferences) and a.id in set(ctx.day_shape.edit_protected or [])
    if (a.fitness > fcap or a.difficulty > lcap) and not chosen_preference:
        v.append(f"{tag}: 体力の上限を超える")
    if ctx.difficulty_cap is not None and a.difficulty > ctx.difficulty_cap:
        v.append(f"{tag}: 急な道を避ける設定に反する")
    if a.difficulty >= 5:
        v.append(f"{tag}: L5")
    if ctx.party == 1 and outdoor and (d.month in (12, 1, 2, 3) or a.category == "snow"):
        v.append(f"{tag}: 1人で積雪期の屋外")
    age = a.raw.get("age_policy") or {}
    if age.get("min_school_grade") in _MIN_GRADE and _GRADE[ctx.youngest] < _MIN_GRADE[age["min_school_grade"]]:
        v.append(f"{tag}: 対象学年に届かない")
    if age.get("min_age") and ctx.youngest != "none":
        v.append(f"{tag}: 年齢下限")
    if age.get("max_age") and ctx.has_75plus:
        v.append(f"{tag}: 年齢上限")
    if ctx.pets and a.raw.get("pets") not in ("allowed", "leashed_only"):
        v.append(f"{tag}: ペット同伴を確認できない")
    wc = (a.raw.get("accessibility") or {}).get("wheelchair", "unknown")
    if ctx.wheelchair and wc == "not_accessible":
        v.append(f"{tag}: 車椅子に非対応")
    if ctx.wheelchair and wc == "unknown" and outdoor:
        v.append(f"{tag}: 車椅子で回れるか確認できない屋外")
    if not ctx.has_car and not it.access:
        v.append(f"{tag}: 車なしの手段が無い")


def _check_booking_and_rules(
    it: Item, a: Activity, ctx: PlanContext, tag: str, sites: list[Site], start: int, need: int, v: list[str]
) -> None:
    """予約の締切・定員・ブルーライン・規則（GATE-*）・必須の注意"""
    d = ctx.day
    b = a.raw.get("booking") or {}
    if b.get("required") and b.get("lead_time_days") is not None:
        hh, mm = map(int, (b.get("cutoff_time") or "23:59").split(":")[:2])
        dl = datetime(d.year, d.month, d.day, hh, mm, tzinfo=JST) - timedelta(days=int(b["lead_time_days"]))
        if ctx.now > dl:
            v.append(f"{tag}: 予約の締切を過ぎている")
    cap = a.raw.get("capacity") or {}
    if cap.get("max_participants") and ctx.party > cap["max_participants"]:
        v.append(f"{tag}: 定員超え")
    if cap.get("min_participants_to_run") and ctx.party < cap["min_participants_to_run"]:
        v.append(f"{tag}: 最少催行に届かない")
    names = " ".join(s.name for s in sites)
    if ("鉾立" in names or "大平" in names or any(s.area == "hokodate_blueline" for s in sites)) and (
        d.month in (11, 12, 1, 2, 3) or (d.month == 4 and d.day < 24)
    ):
        v.append(f"{tag}: ブルーラインの冬期閉鎖中")
    if "GATE-FERRY-2" in a.rule_ids and d.month in (10, 11, 12, 1, 2, 3):
        v.append(f"{tag}: 冬の飛島日帰り")
    if "GATE-DAY-5" in a.rule_ids:
        p5 = ctx.data.rules["GATE-DAY-5"].params
        dl5 = [int(x) for x in str(p5.get("deadline", "14:00")).split(":")[:2]]
        de5 = [int(x) for x in str(p5.get("descend_by", "16:00")).split(":")[:2]]
        if it.start != 0 or start > dl5[0] * 60 + dl5[1] or start + need > de5[0] * 60 + de5[1]:
            v.append(f"{tag}: 14時入山の場所を午後に")
    if "GATE-DAY-3" in a.rule_ids:
        v.append(f"{tag}: 山頂日帰りを9時発で")
    ids = {h.rule.id for h in it.hits}
    missing = required_rule_ids(a, ctx) - ids
    if missing:
        v.append(f"{tag}: 必須の注意が無い {sorted(missing)}")


def _check_activities(plan: Assembled, ctx: PlanContext, v: list[str]) -> None:
    """体験ごとの検査。重複・同じ代表点・主タグの数を数えながら、各グループの検査を順に呼ぶ"""
    d = ctx.day
    bounds = ctx.bounds
    seen, sites_seen, tag_count = set(), set(), {}
    level = None
    w = ctx.weather
    if w is not None and w.volcano_ok:
        level = w.volcano.level if w.volcano.level is not None else (2 if w.volcano.has_warning else None)
    warnings_apply = d <= ctx.now.date() + timedelta(days=1) and w is not None
    for it in plan.items:
        if it.act is None:
            continue
        a = it.act
        tag = f"{a.id}"
        if a.id in seen:
            v.append(f"{tag}: 2回使われている")
        seen.add(a.id)
        if a.site_ids[0] in sites_seen:
            v.append(f"{tag}: 同じ代表点の体験が2件")
        sites_seen.add(a.site_ids[0])
        tag_count[a.primary_tag] = tag_count.get(a.primary_tag, 0) + 1
        start = it.begin if it.begin is not None else bounds[it.start]
        end_slot = it.end if it.end is not None else bounds[it.start + it.span]
        need = a.dmax or _DEFAULT_MIN.get(a.band, 360)
        _check_time_fit(a, ctx, tag, start, end_slot, need, v)
        _check_status(a, ctx, tag, v)
        sites = [ctx.data.sites[s] for s in a.site_ids]
        outdoor = a.indoor_outdoor != "indoor"
        _check_hazards(plan, a, ctx, tag, sites, outdoor, level, warnings_apply, v)
        _check_party(it, a, ctx, tag, outdoor, v)
        _check_booking_and_rules(it, a, ctx, tag, sites, start, need, v)
    for t, n in tag_count.items():
        if n > 2:
            v.append(f"同じ主タグ {t} が{n}件")


def verify_plan(plan, ctx) -> list[str]:
    """assemble の組（Assembled）を検査し、違反の一覧を返す（空なら合格）"""
    v: list[str] = []
    if ctx.day_over:
        if plan.items:
            v.append("今日の行程の時間が過ぎているのに組んでいる")
        return v
    if ctx.bounds[3] > ctx.end:
        v.append("終わりが指定された窓より後")
    _check_timeline(plan, ctx, v)
    _check_activities(plan, ctx, v)
    return v


def verify_payload(payload: PlanPayload, ctx) -> list[str]:
    """出力（カード）に必須の注意が出ているか。たたんだ注意・共通の注意（day_checks）も数える"""
    v: list[str] = []
    if payload.status in ("need_date", "need_time", "need_experience", "need_question"):
        if payload.slots:
            v.append("日付・出発時刻を聞いているのに枠がある")
        if payload.status == "need_time" and not payload.time_chips:
            v.append("出発時刻を聞いているのに時刻のチップが無い")
        return v
    if payload.status == "day_over":
        if payload.slots:
            v.append("今日の行程が終わったのに枠がある")
        if ctx.day == ctx.now.date() and any(c.date <= ctx.now.date() for c in payload.date_chips):
            v.append("今日の行程が終わったのに、今日の日付チップがある")
        return v
    stays = sorted(
        (s for s in payload.slots if s.kind in ("activity", "lunch")),
        key=lambda s: (tuple(map(int, s.start.split(":"))), s.order_in_slot),
    )
    nos = [s.no for s in stays]
    if nos != list(range(1, len(nos) + 1)):
        v.append(f"カードの番号が続いていない: {nos}")
    common = {r for n in payload.day_checks for r in (n.rule_id, *n.merged_rule_ids)}
    for s in payload.slots:
        if s.kind != "activity":
            continue
        act = ctx.data.activities[s.activity_id]
        shown = {r for n in s.notices for r in (n.rule_id, *n.merged_rule_ids)} | common
        for rid in required_rule_ids(act, ctx):
            if rid not in shown:
                v.append(f"{act.id}: カードに {rid} が無い")
            r = ctx.data.rules[rid]
            texts = [n for n in [*s.notices, *payload.day_checks] if rid in (n.rule_id, *n.merged_rule_ids)]
            if texts and texts[0].what not in (
                r.what,
                english_rule_text((r.text_en or {}).get("what", "")),
            ):  # 英語のプランは英訳
                v.append(f"{act.id}: {rid} の文が定型文と違う")
        if not ctx.has_car and not s.access_notes:
            v.append(f"{act.id}: 車なしの手段がカードに無い")
    return v


def assemble_day(
    state: PlanState, now: datetime, weather: WeatherContext | None, data: PlanningData
) -> tuple[PlanContext, AssembleResult]:
    ctx = PlanContext.build(data, state, now, weather)
    pins = dict(state.pinned)
    # 聞き取りの試し組みでも、札で選んだ中心の体験を本番と同じように固定する
    if state.focus and state.focus in data.activities:
        act = data.activities[state.focus]
        ev = Evaluator(ctx).all(mode_for(ctx, data.site_of(act).area))[act.id]
        slot = next((s for s in (0, 2, 1) if any(k[0] == s for k in ev.placements)), None)
        if is_usable(ev, ctx) and slot is not None:
            pins[SLOT_NAMES[slot]] = act.id
    res = assemble(ctx, pins, list(state.excluded_areas), verify_plan)
    return ctx, res
