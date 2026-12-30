"""移動時間の見積もりの根拠の決定的な説明（聞かれたときだけ）。"""

import re

from app.usecases.planning.core.travel import round5


def travel_estimate_answer(text: str, lang: str = "ja") -> str | None:
    ja = re.search(r"移動時間.{0,15}(どうやって|どう.{0,4}(出|計算)|計算方法|算出|正確|目安|根拠)", text)
    traffic = re.fullmatch(r"\s*渋滞[はもを]?\s*(考慮|反映|含|入).{0,12}[？?。！!]?\s*", text)
    en = re.search(
        r"\b(how (?:are|is|do you) .{0,25}(?:travel|driving|journey) times?.{0,20}(?:calculat|estimat)|(?:travel|driving|journey) times?.{0,20}(?:accurate|calculat|estimat)|(?:does|do|is|are).{0,20}traffic.{0,20}(?:account|consider|includ|factor))",
        text,
        re.I,
    )
    en_basis = re.search(
        r"\bhow do you (?:calculate|estimate) (?:the )?(?:travel|driving|journey) times?\b|\b(?:do you|does it) (?:consider|include|account for|factor in) traffic\b",
        text,
        re.I,
    )
    if not (ja or traffic or en or en_basis):
        return None
    if lang == "en":
        return (
            "Travel times are estimates based on route distances from OpenStreetMap. "
            "They do not account for traffic, roadworks, or seasonal road closures, so please allow some extra time."
        )
    return "移動時間は、道路地図（OpenStreetMap）の経路の距離から出した目安です。渋滞・工事・季節の通行止めは入っていないので、少し余裕を見てください。"


def known_route_answer(text, data):
    """前計算済みの道路経路がある2地点に限り回答する。直線からは補わない。"""
    from app.usecases.planning.core.origin import resolve_place

    match = re.fullmatch(
        r"\s*(.+?)から(.+?)まで(?:は)?車(?:で|だと)(?:約)?(?:何分|どのくらい|どれくらい)(?:くらい|ぐらい)?[？?。\s]*",
        text,
    )
    if not match:
        return None
    points = [resolve_place(name, data) for name in match.groups()]
    if any(p is None for p in points):
        return None
    a, b = points
    minutes = next((data.travel[key] for key in ((a.ref, b.ref), (b.ref, a.ref)) if key in data.travel), None)
    if minutes is None:
        return None
    return f"{match[1]}から{match[2]}までは、車で約{round5(minutes)}分（道路の距離からの目安）です。渋滞・工事・季節の通行止めは含みません。"


async def live_route_answer(text, data, settings):
    """解決済みでキャッシュに無い2地点の組にだけ、既存の道路経路を使う。"""
    if not settings.osrm_enabled:
        return None
    from app.clients.osrm_client import route
    from app.usecases.planning.core.origin import resolve_place

    match = re.fullmatch(
        r"\s*(.+?)から(.+?)まで(?:は)?車(?:で|だと)(?:約)?(?:何分|どのくらい|どれくらい)(?:くらい|ぐらい)?[？?。\s]*",
        text,
    )
    if not match:
        return None
    points = [resolve_place(name, data) for name in match.groups()]
    if any(p is None for p in points):
        return None
    body = await route([(p.lat, p.lon) for p in points], settings)
    if not body:
        return "道路の経路を取得できず、車の所要時間は確認できませんでした。"
    duration = body["routes"][0].get("duration")
    if not isinstance(duration, (int, float)) or duration <= 0:
        return "道路の経路から所要時間を確認できませんでした。"
    return f"{match[1]}から{match[2]}までは、車で約{round5(duration / 60)}分（道路の経路からの目安）です。渋滞・工事・季節の通行止めは反映していないため、出発前に道路情報をご確認ください。"
