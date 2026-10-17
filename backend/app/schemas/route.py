"""ルート検索（OSRM）の入出力（設計書 §6.2・§6.3・§6.4）。

移動時間は表示だけに使う。プランの枠の計算・判定・検査はこれを読まない（§6.1）。
schemas は依存の終点なので app.* を import しない（出発点の座標はここで定義する）。
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class LatLon(BaseModel):
    """出発点の座標（現在地・地図のタップ・地名から選んだ点。§6.3）。範囲外・NaN・無限大は 422。"""

    model_config = ConfigDict(allow_inf_nan=False)

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class RouteLeg(BaseModel):
    """1つの区間。no=0 は出発点、1以降はプランの体験の no（§6.4）。"""

    from_no: int
    to_no: int
    geometry: dict  # GeoJSON LineString（OSRM の geometries=geojson をそのまま）
    distance_m: int
    duration_s: int


class RoutePayload(BaseModel):
    """`POST /route` の応答。取れなかった区間は legs に入れず error に書く（§6.2）。"""

    legs: list[RouteLeg]
    origin: LatLon | None = None
    error: str | None = None


class RouteRequest(BaseModel):
    """`POST /route` の要求。点は snapshot のプランからだけ取る（任意の点は受けない。§6.3）。"""

    conversation_id: int
    snapshot_id: int
    origin: LatLon | None = None


class RouteOriginItem(BaseModel):
    """`GET /route/origins` の1件（§6.3「道の駅を選ぶ」）。先頭が既定（実験会場の道の駅象潟）。"""

    id: str
    label: str
    lat: float
    lon: float
    kind: str  # michinoeki|facility
