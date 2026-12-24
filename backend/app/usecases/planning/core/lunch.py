"""Lunch opening checks, with explicit uncertainty for missing evidence."""
import re
from types import SimpleNamespace

from app.catalog.activity_store import LunchSpot
from app.usecases.planning.core import gates
from app.usecases.planning.core.dates import parse_hm
from app.usecases.planning.core.plan_context import PlanContext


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
    if not spot.hours or spot.hours_status in {"check", "unconfirmed"}:
        checks.append("lunch.check_hours")
    if spot.food_status == "check":
        checks.append("lunch.check_food")
    return True, checks


# Shared boundaries in the existing site_geo areas. Flying or ferry travel is not
# a neighbouring-area lunch detour; Tobishima stays isolated.
NEIGHBOURS = {
    'kisakata_nakajimadai': {'nikaho_north', 'hokodate_blueline', 'yuza'},
    'nikaho_north': {'kisakata_nakajimadai', 'honjo_yurihara'},
    'honjo_yurihara': {'nikaho_north', 'yashima_haraigawa'},
    'hokodate_blueline': {'kisakata_nakajimadai', 'yuza', 'sakata_yunodai', 'yashima_haraigawa'},
    'yashima_haraigawa': {'honjo_yurihara', 'hokodate_blueline', 'sakata_yunodai'},
    'yuza': {'kisakata_nakajimadai', 'hokodate_blueline', 'sakata_yunodai'},
    'sakata_yunodai': {'yuza', 'hokodate_blueline', 'yashima_haraigawa'},
    'tobishima': set(),
}


def lunch_areas(items, ctx, search_areas=None):
    areas = set(search_areas or ())
    if not areas or areas == set(ctx.data.areas):
        areas = {ctx.data.site_of(it.act).area for it in items if it.act}
    return areas


def area_rank(area, focus):
    if not focus or area in focus:
        return 0
    return 1 if any(area in NEIGHBOURS.get(a, ()) for a in focus) else 2


MUNICIPALITIES_EN = {'にかほ市': 'Nikaho', '由利本荘市': 'Yurihonjo', '遊佐町': 'Yuza', '酒田市': 'Sakata'}


def food_line(spot, data, lang='ja'):
    site = data.sites[spot.site_id]
    municipality = MUNICIPALITIES_EN.get(site.municipality, site.municipality) if lang == 'en' else site.municipality
    return f'{municipality} · {site.display_name(lang)} — {spot.food[lang]}'


def local_food(spot: LunchSpot) -> bool:
    """Only use a local tag or a named regional ingredient in the meal evidence."""
    return bool(spot.value_tags.get('local') or re.search(
        r'地元|郷土|鳥海高原|\blocal\b|Chokai Highland', ' '.join(spot.food.values()), re.I))
