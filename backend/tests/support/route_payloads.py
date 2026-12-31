"""経路（OSRM）のテスト用の、地点つきのプランと実在の地点・応答の見本。"""

from __future__ import annotations

import json
from pathlib import Path

from app.core.settings import Settings
from app.schemas.plan import PlanPayload, PlanState, Point, Slot

FIX = Path(__file__).parents[1] / "fixtures" / "osrm"


OK = json.loads((FIX / "route_ok.json").read_text(encoding="utf-8"))


# 実在の地点（chokai_knowledge/data/site_geo.json）
MOTOTAKI = (39.167419, 139.948372)  # 元滝伏流水（駐車場）


HOKODATE = (39.122479, 139.990725)  # 鉾立（象潟口5合目）


def _settings(**kw) -> Settings:
    return Settings(**{"osrm_base_url": "http://osrm:5000", "osrm_timeout_s": 1.0, "osrm_enabled": True, **kw})


def _slot(slot, no, *, kind="activity", point=None, order=1, aid=None) -> Slot:
    return Slot(
        slot=slot,
        no=no,
        span=1,
        start=f"{dict(morning=9, lunch=12, afternoon=13)[slot] + order - 1}:00",
        end=f"{dict(morning=9, lunch=12, afternoon=13)[slot] + order}:00",
        order_in_slot=order,
        kind=kind,
        activity_id=aid if aid is not None else (f"A{no}" if kind == "activity" else None),
        title=f"体験{no}",
        point=Point(lat=point[0], lon=point[1], label=f"地点{no}") if point else None,
    )


def _payload(slots: list[Slot]) -> PlanPayload:
    return PlanPayload(status="ok", plan_state=PlanState(), slots=slots)


def _three_stops() -> PlanPayload:
    return _payload(
        [
            _slot("morning", 1, point=MOTOTAKI),
            _slot("lunch", 2, kind="lunch_placeholder"),
            _slot("afternoon", 2, point=HOKODATE, order=1),
            _slot("afternoon", 3, point=(39.0991, 139.9300), order=2),
        ]
    )
