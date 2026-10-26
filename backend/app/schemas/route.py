"""ルート検索（OSRM）の入出力（設計書 §6.2・§6.3・§6.4）。

移動時間は表示だけに使う。プランの枠の計算・判定・検査はこれを読まない（§6.1）。
schemas は依存の終点なので app.* を import しない（出発点の座標はここで定義する）。
"""
from __future__ import annotations

from typing import Literal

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
    # 設計書 2026-10-20 §4：区間ラベルの移動手段。
    profile: Literal["driving", "foot"] = "driving"


RouteErrorCode = Literal["origin_far", "stop_far", "partial", "failed", "disabled", "unroutable"]
"""`error` の種類（§6.2・§6.3）。画面の文の言い換え（計画6 の英語）はこれで引く。

- origin_far: 出発点が道路から 1,000 m より遠い（区間はすべて出さない）
- stop_far: 体験の地点が道路から 300 m より遠い（その区間だけ出さない）
- partial: 一部の区間が取れなかった／failed: 1区間も取れなかった
- disabled: ルート検索を切っている／unroutable: 道でつながらない・このプランは道順を出せない
"""

OriginMode = Literal["here", "tap", "station", "search", "chat", "question"]
"""出発点の選び方（§6.3）：現在地・地図のタップ・道の駅（候補）から。"""


class RoutePayload(BaseModel):
    """`POST /route` の応答。取れなかった区間は legs に入れず error に書く（§6.2）。"""

    legs: list[RouteLeg]
    warnings: list[str] = Field(default_factory=list)
    origin: LatLon | None = None
    error: str | None = None
    error_code: RouteErrorCode | None = None


class RouteRequest(BaseModel):
    """`POST /route` の要求。点は snapshot のプランからだけ取る（任意の点は受けない。§6.3）。"""

    conversation_id: int = Field(ge=1, le=2**63-1)
    snapshot_id: int = Field(ge=1, le=2**63-1)
    # 設計書 2026-10-20 §4：省略した既存の要求は車・利用者の操作。
    profile: Literal["driving", "foot"] = "driving"
    trigger: Literal["auto", "user"] = "user"
    origin: LatLon | None = None
    # 出発点の選び方と候補の id（"station" のとき）。events に残すだけで道順には使わない（§6.3・§4.2）
    destination: LatLon | None = None
    destination_mode: OriginMode | None = None
    destination_ref: str | None = Field(default=None, max_length=64)
    origin_mode: OriginMode | None = None
    origin_ref: str | None = Field(default=None, max_length=64)


class RouteOriginItem(BaseModel):
    """`GET /route/origins` の1件（§6.3「道の駅を選ぶ」）。先頭が既定（実験会場の道の駅おおうち「ぽぽろっこ」）。"""

    id: str
    label: str
    lat: float
    lon: float
    aliases: list[str] = Field(default_factory=list)
    name_en: str = ""
    kind: str  # 候補の分類
