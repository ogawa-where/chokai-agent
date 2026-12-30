"""ルート検索（OSRM）の入出力。

移動時間は表示だけに使う。プランの枠の計算・判定・検査はこれを読まない。
schemas は依存の終点なので app.* を import しない（出発点の座標はここで定義する）。
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.coordinates import LatLon
from app.schemas.limits import INT64_MAX, Utf8Str


class RouteLeg(BaseModel):
    """1つの区間。no=0 は出発点、1以降はプランの体験の no。"""

    from_no: int
    to_no: int
    geometry: dict  # GeoJSON LineString（OSRM の geometries=geojson をそのまま）
    distance_m: int
    duration_s: int
    # 区間ラベルの移動手段。
    profile: Literal["driving", "foot"] = "driving"


RouteErrorCode = Literal["origin_far", "stop_far", "partial", "failed", "disabled", "unroutable"]
"""`error` の種類。画面の文の英語への言い換えはこれで引く。

- origin_far: 出発点が道路から 1,000 m より遠い（区間はすべて出さない）
- stop_far: 体験の地点が道路から 300 m より遠い（その区間だけ出さない）
- partial: 一部の区間が取れなかった／failed: 1区間も取れなかった
- disabled: ルート検索を切っている／unroutable: 道でつながらない・このプランは道順を出せない
"""

OriginMode = Literal["here", "tap", "station", "search", "chat", "question"]
"""出発点の選び方：現在地（here）・地図のタップ（tap）・道の駅の候補（station）・場所の検索（search）・チャットでの指定（chat）・質問カードでの回答（question）。"""


class RoutePayload(BaseModel):
    """`POST /route` の応答。取れなかった区間は legs に入れず error に書く。"""

    legs: list[RouteLeg]
    warnings: list[str] = Field(default_factory=list)
    origin: LatLon | None = None
    error: str | None = None
    error_code: RouteErrorCode | None = None


class RouteRequest(BaseModel):
    """`POST /route` の要求。点は snapshot のプランからだけ取る（任意の点は受けない）。"""

    model_config = ConfigDict(extra="forbid")

    conversation_id: int = Field(ge=1, le=INT64_MAX)
    snapshot_id: int = Field(ge=1, le=INT64_MAX)
    # 省略した既存の要求は車・利用者の操作。
    profile: Literal["driving", "foot"] = "driving"
    trigger: Literal["auto", "user"] = "user"
    origin: LatLon | None = None
    # 出発点の選び方と候補の id（"station" のとき）。events に残すだけで道順には使わない
    destination: LatLon | None = None
    destination_mode: OriginMode | None = None
    destination_ref: Utf8Str | None = Field(default=None, max_length=64)
    origin_mode: OriginMode | None = None
    origin_ref: Utf8Str | None = Field(default=None, max_length=64)


class RouteOriginItem(BaseModel):
    """`GET /route/origins` の1件。先頭が既定（実験会場の道の駅おおうち「ぽぽろっこ」）。"""

    id: str
    label: str
    lat: float
    lon: float
    aliases: list[str] = Field(default_factory=list)
    name_en: str = ""
    kind: str  # 候補の分類


class PlaceCandidate(BaseModel):
    """`GET /route/places` の候補 1 件。"""

    id: str
    label: str
    kind: str
    lat: float
    lon: float
    category: str
    municipality: str
    name_en: str


class OutOfAreaPlace(BaseModel):
    """`GET /route/places` で、圏外と分かっている地名を引いたときの応答。"""

    out_of_area: str


# 候補の配列、または圏外の知らせ
PlaceSearchResult = list[PlaceCandidate] | OutOfAreaPlace
