"""画面操作の記録（POST /events）の入力（schemas層）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.limits import INT64_MAX


class TimelineTap(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["activity", "leg", "pin"]
    # 0 は出発、100 は到着（帰着）の印。帰りの区間を押すと to_no=100 で届く
    no: int | None = Field(default=None, ge=0, le=100, strict=True)
    from_no: int | None = Field(default=None, ge=0, le=100, strict=True)
    to_no: int | None = Field(default=None, ge=0, le=100, strict=True)


class EventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: int | None = Field(default=None, ge=1, le=INT64_MAX, strict=True)
    kind: Literal["timeline_tap"]
    data: TimelineTap
