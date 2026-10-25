"""Lunch opening checks, with explicit uncertainty for missing evidence."""
from types import SimpleNamespace
from app.crud.activity_store import LunchSpot
from app.usecases.planning.context import PlanContext
from app.usecases.planning import gates
from app.usecases.planning.dates import parse_hm


def spot_open(spot: LunchSpot, ctx: PlanContext, begin: int, end: int) -> tuple[bool, list[str]]:
    checks = []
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
