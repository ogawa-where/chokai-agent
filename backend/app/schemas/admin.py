"""管理者の利用者管理・モデル切り替えの入出力（schemas層）。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, PlainSerializer, WithJsonSchema

# 時刻は isoformat のまま出す（pydantic の既定の「Z」ではなく、これまでどおりの「+00:00」）
IsoDatetime = Annotated[
    datetime,
    PlainSerializer(lambda v: v.isoformat(), return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "format": "date-time"}),
]


class RoleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["admin", "member"]


class ModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["detailed", "fast"]


class AdminUser(BaseModel):
    """管理画面の利用者 1 人。last_active_at は最後の会話かログインの時刻（無ければ null）。"""

    id: int
    login_id: str
    display_name: str
    role: Literal["admin", "member"]
    created_at: IsoDatetime
    last_active_at: IsoDatetime | None
    conversation_count: int


class AdminUsers(BaseModel):
    """GET /admin/users の応答。me は呼び出した管理者の id。"""

    users: list[AdminUser]
    me: int
