"""プランの登録・マイプランの入出力（schemas層。設計書 field-experiment-design §5.1 C）。

app.* は import しない（payload は snapshot に保存した dict をそのまま返す）。
"""
from __future__ import annotations

from datetime import date as Date
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.limits import INT64_MAX, Utf8Str


class SavedPlanPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    restore: bool = False
    title: Utf8Str | None = Field(default=None, min_length=1, max_length=40, pattern=r".*\S.*")


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: int = Field(ge=1, le=INT64_MAX)
    snapshot_id: int = Field(ge=1, le=INT64_MAX)


class SaveResponse(BaseModel):
    id: int
    duplicate: bool | None = Field(default=None, description="同じ内容が登録済みのとき true（200。§4.3 二重登録）")


class SavedArea(BaseModel):
    id: str
    name: str


class SavedPlanItem(BaseModel):
    """マイプランの一覧の1行。"""

    id: int
    title: str
    saved_at: datetime
    date: Date | None = None
    area: SavedArea | None = None
    slots_summary: list[str] = Field(default_factory=list, description="「午前 ◯◯」「昼 ◯◯」「午後 ◯◯」（最大3つ）")


class SavedPlanDetail(BaseModel):
    """登録したプラン1件。payload は登録時の snapshot の payload（再計算しない）。

    conversation_id・snapshot_id はマイプランの詳細から `POST /route` を呼ぶため（§6.3 読み取り専用でも使える）。
    """

    id: int
    title: str
    saved_at: datetime
    conversation_id: int
    snapshot_id: int
    payload: dict
