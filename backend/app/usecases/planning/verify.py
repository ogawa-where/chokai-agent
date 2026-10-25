"""組んだプランの再判定（docs/21 §3.2 #7・§9.1 T2）。

gates.py とは別に書いた検査器。gates の関数は使わず、データと条件から直接もう一度確かめる。
違反があればその組を捨てて次点を採る（assemble）。テスト（T2 安全の不変条件）でも使う。

確かめること:
  - 枠: 長さ0でない枠をちょうど1回ずつ覆う、長さ0の枠に置かない、所要が枠に収まる。枠の境目は ctx.bounds
    （出発＝9:00・出発時刻・今の遅い方、終了＝17:00・日の入り・終了時刻の早い方。設計書 2026-10-17 §5.2）を
    そのまま読む（境目の出所を1つにするため、ここで時刻を計算し直さない）
  - 1枠に2件（D1b）: 午前・午後だけ・2件まで・D1＋D1 か D1＋D2・同じ地域・所要の和が枠に収まり時刻が重ならない
    （2件目は「枠の開始＋1件目の所要」から）・営業時間はそれぞれの時刻で。1日を通して同じ主タグは2件まで・同じ代表点は1件
  - 今日の計画: 出発（今）より前に始めない・今日の行程が終わっていれば何も置かない
  - 入れてはいけない体験: 外した・苦手・宿泊・休止・期間外・有効期限切れ・火山・警報・雨の日版・体力・
    急な道・L5・1人・年齢・ペット・車椅子・車なし・予約の締切・定員・最少催行・冬期閉鎖・航路・14時入山・休業日
  - 必ず付く注意: 体験の添える規則（月・参加者の条件が合うもの）と、条件で必ず出る注意
"""
from __future__ import annotations

from datetime import date as Date
from datetime import datetime, timedelta, timezone

from app.schemas.plan import PlanPayload

JST = timezone(timedelta(hours=9))
_DEFAULT_MIN = {1: 60, 2: 180, 3: 360, 4: 360}
_EFFORT = {"easy": (2, 1), "normal": (3, 2), "hard": (5, 4)}
_GRADE = {"preschool": 0, "elementary_low": 1, "elementary_high": 4, "junior_high_plus": 7, "none": 99}
_MIN_GRADE = {"elementary_1": 1, "elementary_3": 3, "elementary_4": 4, "junior_high_1": 7, "high_school_1": 10}
_WARN_TYPES = ("大雨", "暴風", "大雪", "暴風雪", "波浪")


def _participant_ok(rule_id: str, ctx) -> bool:
    """添える規則のうち、参加者の条件があるもの（gate_rules.json の applies_when）。"""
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
    """この体験のカードに必ず付く規則 ID。"""
    out = set()
    for rid in act.rule_ids:
        r = ctx.data.rules[rid]
        if r.evaluator is not None or not _participant_ok(rid, ctx):
            continue
        if r.params.get("months_basis") == "now":
            if (r.months and ctx.now.month not in r.months) or (
                    r.params.get("visit_months") and ctx.day.month not in r.params["visit_months"]):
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
    if any(ctx.data.sites[s].area == "tobishima" or ctx.data.sites[s].zone == "island"
           for s in act.site_ids if s in ctx.data.sites):
        out.add("GATE-FERRY-1")  # 島は船でしか行けない（体験の規則に無くても付ける）
    return out


def _window_ok(act, d: Date) -> bool:
    """期間の再判定（年度の値があればそれ。無ければ例年で、長い窓の境目14日以内は不可）。"""
    ws = act.raw.get("open_windows") or []
    full = [w for w in ws if len(w["start"]) == 10 and len(w["end"]) == 10]
    rel = [w for w in full if int(w["start"][:4]) <= d.year <= int(w["end"][:4])]
    if rel:
        return any(Date.fromisoformat(w["start"]) <= d <= Date.fromisoformat(w["end"])
                   and d.isoformat() not in (w.get("exceptions") or []) for w in rel)
    for w in ws:
        if w.get("year") is not None or len(w["start"]) == 10:
            continue
        sm, sd = map(int, w["start"][-5:].split("-"))
        em, ed = map(int, w["end"][-5:].split("-"))
        for y in (d.year - 1, d.year):
            try:
                s = Date(y, sm, sd)
                e = Date(y + (1 if (em, ed) < (sm, sd) else 0), em, ed)
            except ValueError:
                continue
            if not (s <= d <= e):
                continue
            n = (e - s).days + 1
            if n >= 350 or n <= 28 or ((d - s).days >= 14 and (e - d).days >= 14):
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


def _hours_fit(act, d: Date, start: int, end_limit: int, need: int) -> bool:
    """営業時間（開店・閉店の時刻があるもの）と、置いた時間帯が重なるか。"""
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


def verify_plan(plan, ctx) -> list[str]:
    """assemble の組（Assembled）を検査し、違反の一覧を返す（空なら合格）。"""
    v: list[str] = []
    d = ctx.day
    bounds = ctx.bounds  # 枠の境目の唯一の出所（§5.2）
    passed = ctx.passed  # 長さ0の枠
    if ctx.day_over:
        if plan.items:
            v.append("今日の行程の時間が過ぎているのに組んでいる")
        return v
    if bounds[3] > ctx.day_end:
        v.append("終わりが 17:00 と日の入りの早い方より後")
    covered: list[int] = []
    seen: set[str] = set()
    sites_seen: set[str] = set()
    tag_count: dict[str, int] = {}
    # 枠ごとの並び（1枠に2件のときの時刻）
    by_slot: dict[int, list] = {}
    for it in plan.items:
        by_slot.setdefault(it.start, []).append(it)
    begin_of: dict[int, tuple[int, int]] = {}  # id(item) → (開始, その体験に使える終わり)
    for s, its in by_slot.items():
        its = sorted(its, key=lambda x: getattr(x, "order", 1))
        acts = [x for x in its if x.act is not None]
        if len(its) > 2:
            v.append(f"枠{s}に3件以上")
        if len(its) == 2:
            a1, a2 = its[0].act, its[1].act
            if s not in (0, 2):
                v.append(f"枠{s}（昼）に2件")
            if len(acts) != 2 or [getattr(x, "order", 1) for x in its] != [1, 2]:
                v.append(f"枠{s}の2件の順番・中身が不正")
            elif any(x.span != 1 for x in its) or {a1.band, a2.band} - {1, 2} or (a1.band == 2 and a2.band == 2):
                v.append(f"枠{s}の2件が D1＋D1・D1＋D2 でない")
            else:
                n1 = a1.dmax or _DEFAULT_MIN.get(a1.band, 360)
                n2 = a2.dmax or _DEFAULT_MIN.get(a2.band, 360)
                if n1 + n2 > bounds[s + 1] - bounds[s]:
                    v.append(f"枠{s}の2件の所要の和が枠に収まらない")
                if ctx.data.sites[a1.site_ids[0]].area != ctx.data.sites[a2.site_ids[0]].area:
                    v.append(f"枠{s}の2件の地域が違う")
                begin_of[id(its[0])] = (bounds[s], bounds[s] + n1)
                begin_of[id(its[1])] = (bounds[s] + n1, bounds[s + 1])
        if s in passed:
            v.append(f"長さ0の枠{s}に置いている")
    level = None
    w = ctx.weather
    if w is not None and w.volcano_ok:
        level = w.volcano.level if w.volcano.level is not None else (2 if w.volcano.has_warning else None)
    warnings_apply = d <= ctx.now.date() + timedelta(days=1) and w is not None
    for it in plan.items:
        if getattr(it, "order", 1) == 1:
            covered.extend(range(it.start, it.start + it.span))
        if it.start + it.span > 3:
            v.append(f"枠をはみ出す: {it.start}+{it.span}")
        if it.act is None:
            if it.span != 1:
                v.append("空きの枠が2枠以上")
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
        start, end_slot = begin_of.get(id(it), (bounds[it.start], bounds[it.start + it.span]))
        need = a.dmax or _DEFAULT_MIN.get(a.band, 360)
        if start + need > end_slot:
            v.append(f"{tag}: 所要{need}分が枠（{end_slot - start}分）に収まらない")
        if any(x in passed for x in range(it.start, it.start + it.span)):
            v.append(f"{tag}: 長さ0の枠にかかっている")
        if start < bounds[0]:
            v.append(f"{tag}: 出発（今日は今の時刻）より前に始まる")
        if not _hours_fit(a, d, start, end_slot, need):
            v.append(f"{tag}: 営業時間の外")
        if a.band == 4 and (it.span != 3 or it.start != 0):
            v.append(f"{tag}: D4 が3枠を使っていない")
        if a.band >= 5:
            v.append(f"{tag}: 宿泊を伴う")
        if a.band in (1, 2) and it.span != 1:
            v.append(f"{tag}: D1・D2 が2枠以上")
        if it.start == 1 and it.span == 1 and a.band != 1:
            v.append(f"{tag}: 昼の枠に D1 以外")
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
        sites = [ctx.data.sites[s] for s in a.site_ids]
        zones = {s.zone for s in sites}
        outdoor = a.indoor_outdoor != "indoor"
        if level is not None and level >= 2 and (zones & {"summit", "mountain"} or a.category == "hiking_mountaineering"):
            v.append(f"{tag}: 噴火警戒レベル{level}で山上・登山")
        if level is not None and level >= 4:
            v.append(f"{tag}: 噴火警戒レベル{level}")
        if warnings_apply:
            mine = [x for x in w.warnings if x.municipality in {s.municipality for s in sites}]
            if any(x.level == "special" for x in mine):
                v.append(f"{tag}: 特別警報")
            if outdoor and any(x.level == "warning" and x.kind in _WARN_TYPES for x in mine) and (
                    a.difficulty >= 2 or a.weather >= 3 or a.category == "water"):
                v.append(f"{tag}: 警報の中の屋外の山歩き・水上")
            if a.difficulty >= 4 and any(x.kind in _WARN_TYPES for x in mine):
                v.append(f"{tag}: 注意報の中の高山帯")
        if plan.mode == "rain" and not (a.weather <= 1 or (a.weather == 2 and a.difficulty <= 1 and a.band <= 2)):
            v.append(f"{tag}: 雨の日版に天気の影響の大きい体験")
        island = any(s.zone == "island" or s.area == "tobishima" for s in sites)
        if island and not any(
                f["mode"] == "ferry" and f.get("status") == "operating" and set(a.site_ids) & set(f.get("serves_site_ids") or [])
                and (f.get("year_round") or any(Date.fromisoformat(x["start"]) <= d <= Date.fromisoformat(x["end"])
                                                for x in f.get("season") or []))
                for f in ctx.data.services):
            v.append(f"{tag}: 島へ渡る船の運航を確認できない")
        if island and d.month in (10, 11, 12, 1, 2, 3):
            v.append(f"{tag}: 冬の飛島日帰り（島の体験）")
        fcap, lcap = _EFFORT[ctx.effort]
        if a.fitness > fcap or a.difficulty > lcap:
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
                d.month in (11, 12, 1, 2, 3) or (d.month == 4 and d.day < 24)):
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
    for t, n in tag_count.items():
        if n > 2:
            v.append(f"同じ主タグ {t} が{n}件")
    if sorted(covered) != sorted({0, 1, 2} - passed):
        v.append(f"枠の覆い方が不正: {sorted(covered)}（過ぎた枠 {sorted(passed)}）")
    return v


def verify_payload(payload: PlanPayload, ctx) -> list[str]:
    """出力（カード）に必須の注意が出ているか。たたんだ注意・共通の注意（day_checks）も数える。"""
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
    nos = [s.no for s in payload.slots if s.kind == "activity"]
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
            if texts and texts[0].what not in (r.what, (r.text_en or {}).get("what")):  # 英語のプランは英訳
                v.append(f"{act.id}: {rid} の文が定型文と違う")
        if not ctx.has_car and not s.access_notes:
            v.append(f"{act.id}: 車なしの手段がカードに無い")
    return v
