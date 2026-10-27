"""Lunch opening checks, with explicit uncertainty for missing evidence."""
from types import SimpleNamespace
from app.crud.activity_store import LunchSpot
from app.usecases.planning.context import PlanContext
from app.usecases.planning import gates
from app.usecases.planning.dates import parse_hm


def spot_open(spot: LunchSpot, ctx: PlanContext, begin: int, end: int) -> tuple[bool, list[str]]:
    checks = []
    site = ctx.data.sites.get(spot.site_id)
    if site and (site.area == "hokodate_blueline" or any(w in site.name for w in gates.ROAD1_SITE_WORDS)) and gates.blueline_closed(ctx):
        return False, checks
    if spot.open_windows and gates.season_check(SimpleNamespace(raw={"open_windows": spot.open_windows}), ctx.day)[0] in {"out", "edge"}:
        return False, checks
    if spot.closed_rule and gates._closed_by_rule(spot.closed_rule, ctx.day):
        return False, checks
    if spot.hours:
        rows = [r for r in spot.hours if not r.get("months") or ctx.day.month in r["months"]]
        if not any(parse_hm(r.get("open")) is not None and parse_hm(r.get("close")) is not None and parse_hm(r["open"]) <= begin and end <= parse_hm(r["close"]) for r in rows):
            return False, checks
    if not spot.hours or spot.hours_status == "check":
        checks.append("lunch.check_hours")
    if spot.food_status == "check":
        checks.append("lunch.check_food")
    return True, checks


def on_route(payload, spot, ctx, limit=30):
    """代案は名指しによる移動上限の緩和を使わず、往路と帰路も確かめる。"""
    from app.usecases.planning.assemble import _leg
    from app.usecases.planning.edits import minutes
    rows = sorted(payload.slots, key=lambda s: minutes(s.start))
    lunch = next((s for s in rows if s.lunch and s.lunch.spot_id == spot.id), None)
    if not lunch:
        return False
    prev = next((s for s in reversed(rows[:rows.index(lunch)]) if s.activity_id), None)
    nxt = next((s for s in rows[rows.index(lunch)+1:] if s.activity_id), None)
    a = ctx.data.activities[prev.activity_id].first_site if prev else None
    b = ctx.data.activities[nxt.activity_id].first_site if nxt else None
    am = _leg(ctx, a, spot.site_id)[0]
    mb = _leg(ctx, spot.site_id, b)[0]
    ab = _leg(ctx, a, b)[0]
    return (am + mb - ab <= limit
            and minutes(lunch.start) >= (minutes(prev.end) if prev else ctx.start) + am
            and minutes(lunch.end) + mb <= (minutes(nxt.start) if nxt else ctx.end))
