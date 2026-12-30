"""オフラインの移動時間の見積もり（組み立てと表示で 5 分単位の切り上げを共有する）"""

from math import asin, ceil, cos, radians, sin, sqrt

from app.catalog.activity_store import PlanningData


def round5(minutes: float) -> int:
    return ceil(minutes / 5) * 5


def travel_minutes(data: PlanningData, site_a: str, site_b: str) -> tuple[int, bool]:
    # 戻りは（分, 直線距離からの見積もりか）。道路の表にあればそれを使う
    if site_a == site_b:
        return 0, False
    a, b = data.sites[site_a], data.sites[site_b]
    lat = radians(b.lat - a.lat)
    lon = radians(b.lon - a.lon)
    km = (
        6371 * 2 * asin(min(1, sqrt(sin(lat / 2) ** 2 + cos(radians(a.lat)) * cos(radians(b.lat)) * sin(lon / 2) ** 2)))
    )
    if km < 0.1:
        return 0, False
    for key in ((site_a, site_b), (site_b, site_a)):
        if key in data.travel:
            return data.travel[key], False
    return ceil(km * 2.5 + 5), True


def origin_minutes(data, origin, site_id) -> tuple[int, bool]:
    # 出発地から場所までの移動。表に無ければ場所間と同じ直線の見積もりに落とす
    if origin.ref in data.sites:
        return travel_minutes(data, origin.ref, site_id)
    b = data.sites[site_id]
    lat, lon = radians(b.lat - origin.lat), radians(b.lon - origin.lon)
    km = (
        6371
        * 2
        * asin(min(1, sqrt(sin(lat / 2) ** 2 + cos(radians(origin.lat)) * cos(radians(b.lat)) * sin(lon / 2) ** 2)))
    )
    if km < 0.1:
        return 0, False
    for key in ((origin.ref, site_id), (site_id, origin.ref)):
        if key in data.travel:
            return data.travel[key], False
    # 任意の点（現在地・地名）は、ANCHOR_KM 以内で一番近い既知の点の道路の表に、
    # その点までの直線の見積もりを足す。直線だけだと近くの現在地でも大きく過大になる
    anchor = _nearest_anchor(data, origin.lat, origin.lon)
    if anchor is not None:
        ref, d = anchor
        base = (
            0
            if ref == site_id
            else next((data.travel[k] for k in ((ref, site_id), (site_id, ref)) if k in data.travel), None)
        )
        if base is not None:
            return base + (ceil(d * 2.5) if d >= 0.1 else 0), d >= 0.5
    return ceil(km * 2.5 + 5), True


ANCHOR_KM = 5.0


def distance_km(lat1, lon1, lat2, lon2):
    lat, lon = radians(lat2 - lat1), radians(lon2 - lon1)
    return (
        6371 * 2 * asin(min(1, sqrt(sin(lat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(lon / 2) ** 2)))
    )


_ANCHORS: dict = {}


def _nearest_anchor(data, lat, lon):
    key = (id(data), lat, lon)
    if key not in _ANCHORS:
        if len(_ANCHORS) > 256:
            _ANCHORS.clear()
        _ANCHORS[key] = _find_anchor(data, lat, lon)
    return _ANCHORS[key]


def _find_anchor(data, lat, lon):
    points = [(s.id, s.lat, s.lon) for s in data.sites.values()]
    points += [(o.id, o.lat, o.lon) for o in getattr(data, "origins", ())]
    best = min(((distance_km(lat, lon, a, b), i) for i, a, b in points), default=None)
    return (best[1], best[0]) if best and best[0] <= ANCHOR_KM else None
