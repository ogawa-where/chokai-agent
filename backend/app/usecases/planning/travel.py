"""Pure offline travel estimates. Scheduling and display share five-minute rounding."""
from app.crud.activity_store import PlanningData
from math import asin, ceil, cos, radians, sin, sqrt


def round5(minutes: float) -> int:
    return ceil(minutes / 5) * 5


def travel_minutes(data: PlanningData, site_a: str, site_b: str) -> tuple[int, bool]:
    if site_a == site_b:
        return 0, False
    a, b = data.sites[site_a], data.sites[site_b]
    lat = radians(b.lat - a.lat)
    lon = radians(b.lon - a.lon)
    km = 6371 * 2 * asin(min(1, sqrt(sin(lat / 2)**2 + cos(radians(a.lat)) * cos(radians(b.lat)) * sin(lon / 2)**2)))
    if km < .1:
        return 0, False
    for key in ((site_a, site_b), (site_b, site_a)):
        if key in data.travel:
            return data.travel[key], False
    return ceil(km * 2.5 + 5), True


def origin_minutes(data, origin, site_id) -> tuple[int, bool]:
    """Offline origin leg, using the same fallback as site-to-site travel."""
    if origin.ref in data.sites:
        return travel_minutes(data, origin.ref, site_id)
    b = data.sites[site_id]
    lat, lon = radians(b.lat-origin.lat), radians(b.lon-origin.lon)
    km = 6371 * 2 * asin(min(1, sqrt(sin(lat/2)**2 + cos(radians(origin.lat))*cos(radians(b.lat))*sin(lon/2)**2)))
    if km < .1:
        return 0, False
    for key in ((origin.ref, site_id), (site_id, origin.ref)):
        if key in data.travel:
            return data.travel[key], False
    return ceil(km*2.5+5), True
