"""注意書き（Notice）の組み立てと、体験を組めない理由の文。"""

from __future__ import annotations

from datetime import date as Date
from urllib.parse import urlsplit

from app.catalog.activity_store import PREF_CODE, PREF_KEY, Activity, Rule
from app.schemas.plan import (
    Link,
    Notice,
    Slot,
)
from app.usecases.i18n import english_rule_text, msg_text, t
from app.usecases.planning.core.assemble import (
    AssembleResult,
    area_pref,
)
from app.usecases.planning.core.dates import hm
from app.usecases.planning.core.plan_context import (
    Hit,
    PlanContext,
)
from app.usecases.planning.core.templates import T

LEVEL_ORDER = {"stop": 0, "caution": 1, "check": 2}


MAX_OPEN_NOTICES = 4


def rule_text(rule: Rule, lang: str = "ja") -> tuple[str, str, str]:
    """規則の文 (what, do, why)。lang="en" で英訳があれば英語、無ければ日本語のまま（空にしない）。"""
    en = rule.text_en if lang == "en" else None
    if not en:
        return rule.what, rule.do, rule.why
    what = en.get("what") or rule.what
    do = en.get("do") or rule.do
    why = en.get("why") or rule.why
    if lang == "en":
        what, do, why = (english_rule_text(text) for text in (what, do, why))
    return what, do, why


def link_for(ctx: PlanContext, link_id: str | None, lang: str = "ja") -> Link | None:
    l = ctx.data.links.get(link_id or "")
    if not l:
        return None
    label = (l.get("label_en") or f"{urlsplit(l['url']).hostname} (Japanese page)") if lang == "en" else l["label"]
    return Link(label=label, url=l["url"])


def why_text(h: Hit, lang: str = "ja") -> str | None:
    """判定が組み立てた why（h.why_key があれば辞書から lang で、無ければ h.why のまま）。"""
    if h.why_key is None:
        return h.why
    _, _, rule_why = rule_text(h.rule, lang)
    return msg_text(h.why_key, h.why_args, lang, rule_why=rule_why)


def what_text(h: Hit, lang: str = "ja") -> str | None:
    """判定が組み立てた what（h.what_key があれば辞書から lang で、無ければ h.what のまま）。"""
    if h.what_key is None:
        return h.what
    rule_what, _, _ = rule_text(h.rule, lang)
    return msg_text(h.what_key, h.what_args, lang, rule_what=rule_what)


def do_text(h: Hit, lang: str = "ja") -> str | None:
    """判定が組み立てた do（h.do_key があれば辞書から lang で、無ければ h.do のまま）。"""
    if h.do_key is None:
        return h.do
    _, rule_do, _ = rule_text(h.rule, lang)
    return msg_text(h.do_key, h.do_args, lang, rule_do=rule_do)


def notice_of(h: Hit, ctx: PlanContext, act: Activity | None, lang: str = "ja") -> Notice:
    r = h.rule
    link_id = h.link_id or r.check_link_id
    by_pref = r.params.get("check_link_ids_by_pref") if r.params else None
    if by_pref and act is not None:
        link_id = by_pref.get(PREF_KEY.get(ctx.data.site_of(act).prefecture, ""), link_id)
    # 判定が組み立てた文は、辞書の key（what_key・why_key）があれば lang で、無ければ日本語のまま
    what, do, why = rule_text(r, lang)
    return Notice(
        rule_id=r.id,
        level=r.level,
        what=what_text(h, lang) if h.what is not None else what,
        do=do_text(h, lang) if h.do is not None else do,
        why=why_text(h, lang) if h.why is not None else why,
        link=link_for(ctx, link_id, lang),
    )


def merge_notices(notices: list[Notice]) -> list[Notice]:
    """同じ文（what・do）の規則は 1 つにまとめ、中止→注意→確認の順に並べる。"""
    out: dict[tuple[str, str], Notice] = {}
    for n in notices:
        k = (n.what, n.do)
        if k in out:
            first = out[k]
            if n.rule_id != first.rule_id and n.rule_id not in first.merged_rule_ids:
                first.merged_rule_ids.append(n.rule_id)
            if LEVEL_ORDER[n.level] < LEVEL_ORDER[first.level]:
                first.level = n.level
            if first.link is None and n.link is not None:
                first.link = n.link
            continue
        out[k] = n.model_copy(deep=True)
    return sorted(out.values(), key=lambda n: (LEVEL_ORDER[n.level], n.rule_id))


def _collapse(notices: list[Notice]) -> list[Notice]:
    if len(notices) > MAX_OPEN_NOTICES:
        for n in notices:
            n.collapsed = n.level == "check"
    return notices


def lift_common(slots: list[Slot]) -> list[Notice]:
    """2 枚以上のカードに同じ文で出る確認・注意を、当日に確かめることへ 1 回だけ移す。"""
    count: dict[tuple[str, str, str], list[int]] = {}
    for s in slots:
        for n in s.notices:
            if n.level != "stop":
                count.setdefault((n.what, n.do, n.why), []).append(s.no)
    common_keys = {k for k, v in count.items() if len(v) >= 2}
    lifted: dict[tuple[str, str, str], Notice] = {}
    for s in slots:
        keep = []
        for n in s.notices:
            k = (n.what, n.do, n.why)
            if k in common_keys:
                if k not in lifted:
                    lifted[k] = n.model_copy(update={"applies_to": count[k], "collapsed": False})
                else:
                    for r in (n.rule_id, *n.merged_rule_ids):
                        if r != lifted[k].rule_id and r not in lifted[k].merged_rule_ids:
                            lifted[k].merged_rule_ids.append(r)
                continue
            keep.append(n)
        s.notices = _collapse(keep)
    return list(lifted.values())


def day_checks(
    res: AssembleResult, ctx: PlanContext, slots: list[Slot], lifted: list[Notice], lang: str = "ja"
) -> list[Notice]:
    acts = [ctx.data.activities[s.activity_id] for s in slots if s.kind == "activity"]
    prefs = sorted({PREF_KEY.get(ctx.data.site_of(a).prefecture, "") for a in acts} - {""})
    out: list[Notice] = []

    def add(rule_id: str, link_id: str | None = None) -> None:
        out.append(notice_of(Hit(T[rule_id], link_id=link_id), ctx, None, lang))

    outdoor_nature = [
        a
        for a in acts
        if a.indoor_outdoor != "indoor" and ctx.data.site_of(a).zone in ("foothill", "mountain", "summit")
    ]
    if outdoor_nature and 4 <= ctx.day.month <= 11:
        add("DAY-CHECK-BEAR", "kumadas" if "akita" in prefs else "yamagata_bear")
    if any(ctx.data.site_of(a).zone in ("mountain", "summit") for a in acts) or (
        ctx.day.month in (11, 12, 1, 2, 3, 4) and any(a.indoor_outdoor != "indoor" for a in acts)
    ):
        add("DAY-CHECK-ROAD", "akita_road" if "akita" in prefs else "yamagata_road")
    if any(ctx.data.site_of(a).zone == "island" for a in acts):
        add("DAY-CHECK-FERRY")
    pref = area_pref(ctx, res.plan.area) if res.plan else ""
    if ctx.forecast(pref) is None:
        add("DAY-CHECK-FORECAST", "jma_forecast_akita" if pref == "050000" else "jma_forecast_yamagata")
    if any(s.after_sunset for s in slots):
        out.append(
            Notice(
                rule_id="PLAN-EVENING", level="check", what=t("note.evening", lang, sunset=hm(ctx.sun.sunset)), do=""
            )
        )
    return merge_notices(lifted) + out


def _road_reason(ctx, lang: str) -> str:
    """道路の閉鎖で組めない理由を答える（開通の実績日が訪問日より後なら添える）。"""
    # 開通の実績日は、訪問日がその前（春の閉鎖中）のときだけ添える（11 月の閉鎖に春の開通日は要らない）
    road = ctx.data.activities.get("ACT-0605")
    for w in (road.raw.get("open_windows") or []) if road else []:
        s = _iso_date(w.get("start"))
        if w.get("basis") == "actual" and s and s.year == ctx.day.year and ctx.day < s:
            return t("experience.reason.actual_open", lang, date=_md_label(s, lang))
    return t("experience.reason.road", lang)


def _reason_key(rid: str) -> str | None:
    """規則の id から、組めない理由の種類（文の鍵）を選ぶ。当てはまらなければ None。"""
    key = None
    if "SEASON" in rid:
        key = "season_unknown" if "UNKNOWN" in rid else "season"
    elif "RAIN" in rid:
        key = "rain"
    elif "WX" in rid:
        key = "weather"
    elif "HOURS-CLOSED" in rid or "FAC" in rid:
        key = "closed"
    elif "EFFORT" in rid or "STEEP" in rid or rid == "PLAN-L5":
        key = "effort"
    elif "NOCAR" in rid or "ACCESS" in rid:
        key = "access"
    elif "BOOKING" in rid or "LEAD" in rid:
        key = "booking"
    elif "FERRY" in rid:
        key = "ferry"
    elif "VOL" in rid:
        key = "volcano"
    elif "DAY" in rid or "HOURS-TIME" in rid:
        key = "time"
    elif "STAY" in rid:
        key = "stay"
    elif "EXPIRED" in rid:
        key = "expired"
    elif "SNOW" in rid:
        key = "snow"
    elif "BEAR" in rid:
        key = "bear"
    elif "AGE" in rid:
        key = "age"
    elif "SOLO" in rid or "CAP" in rid:
        key = "party"
    elif rid in ("GATE-MOBILITY-3", "GATE-MOBILITY-4"):
        key = "pets"
    elif "MOBILITY" in rid or "WHEELCHAIR" in rid:
        key = "mobility"
    elif "PETS" in rid:
        key = "pets"
    return key


def _season_detail(ctx, act, lang: str) -> str | None:
    """季節外の理由に添える、その年の開いている期間の文を組む。分からなければ None。"""
    windows = act.raw.get("open_windows") or []
    dated = [w for w in windows if str(w.get("start", "")).startswith(str(ctx.day.year))]
    selected = dated or [w for w in windows if w.get("year") is None]
    detail = None
    spans = []
    for w in selected:
        if not (w.get("start") and w.get("end")):
            continue
        a, b = _md_label(w["start"], lang), _md_label(w["end"], lang)
        spans.append(a if a == b else (f"{a}〜{b}" if lang != "en" else f"{a} to {b}"))
    if spans:
        detail = t("experience.reason.range", lang, dates=("・" if lang != "en" else ", ").join(dict.fromkeys(spans)))
    return detail


def unavailable_reason(ctx, act, ev, lang="ja"):
    """判定の Hit を根拠に、札・固定解除・返答で共通に使う「組めない理由」の文を返す。"""
    hit = ev.block
    if hit is None:
        return t("experience.reason.time", lang)
    rid = hit.rule.id
    if rid == "GATE-ROAD-1":
        return _road_reason(ctx, lang)
    if rid == "GATE-LEAD-1":
        dl = next((v[1] for k, v in (hit.why_args or ()) if k == "d" and isinstance(v, tuple) and v[0] == "dt"), None)
        if dl is not None:
            return t("experience.reason.deadline", lang, date=_md_label(dl, lang))
    if rid == "PLAN-SEASON-EDGE":
        return t("experience.reason.season_edge", lang)  # 期間の外ではなく、例年の期間の境目で今年の日程が分からない
    key = _reason_key(rid)
    if key == "effort":
        return t("experience.reason.effort", lang, effort=t("effort." + ctx.effort, lang))
    if key == "rain":  # 予報の文が雪・くもり、または利用者の指定のときは「雨の予報の」と言わない
        key = {"snow": "rain_snow", "likely": "rain_likely", "asked": "rain_asked"}.get(
            ctx.rain_basis(PREF_CODE.get(ctx.data.site_of(act).prefecture, "")), "rain"
        )
    reason = t("experience.reason." + (key or "conditions"), lang)
    # 曜日・営業時間・締切など、判定で得た具体的な文を翻訳済みの形で添える
    detail = None if (key or "").startswith("rain") else what_text(hit, lang) or why_text(hit, lang)
    if not detail and key in (
        "weather",
        "volcano",
        "booking",
        "ferry",
        "closed",
        "snow",
        "bear",
        "age",
        "party",
        "mobility",
        "pets",
    ):
        what, _, why = rule_text(hit.rule, lang)
        detail = what or why
    if key == "season" and not detail:
        detail = _season_detail(ctx, act, lang)
    if detail:
        detail = detail.rstrip("。.")
        if lang != "en" and reason.endswith("の"):
            # 「期間外の（…）ため」でなく「期間外（…）のため」
            reason = f"{reason[:-1]}（{detail}）の"
        else:
            reason = t("experience.reason.detail", lang, reason=reason, detail=detail)
    elif key is None:
        what, _, why = rule_text(hit.rule, lang)
        if what or why:
            reason = t("experience.reason.rule", lang, detail=(why or what).rstrip("。."))
    return reason


_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _iso_date(value):
    if isinstance(value, Date):
        return value
    try:
        return Date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _md_label(value, lang):
    """日付（date・datetime・YYYY-MM-DD・MM-DD）を「6月1日」／“June 1”に。"""
    if hasattr(value, "month"):
        m, d = value.month, value.day
    else:
        parts = str(value)[:10].split("-")
        if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
            return str(value)
        m, d = int(parts[-2]), int(parts[-1])
    return f"{_MONTHS[m - 1]} {d}" if lang == "en" else f"{m}月{d}日"
