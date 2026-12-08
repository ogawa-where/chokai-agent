"""会話の入出力（schemas層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.3）。

依存の終点（app.* を import しない）。プランの payload は保存した JSON（PlanPayload の dump）をそのまま返す。
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.limits import INT64_MAX, UUID_PATTERN, Utf8Str


class ConversationOut(BaseModel):
    id: int
    title: str
    started_at: datetime
    last_at: datetime


class ConversationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    restore: bool = False
    title: Utf8Str | None = Field(default=None, min_length=1, max_length=40, pattern=r".*\S.*")
    pinned: bool | None = None


class ConversationItem(ConversationOut):
    pinned: bool = False
    has_plan: bool


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    created_at: datetime
    meta: dict = Field(default_factory=dict)


class ConversationDetail(BaseModel):
    """GET /conversations/{id}・/latest、POST /conversations の応答。plan は最新 snapshot の payload（無ければ null）。"""

    conversation: ConversationOut
    messages: list[MessageOut] = Field(default_factory=list)
    plan: dict | None = None
    snapshot_id: int | None = None
    # この会話の生成（/chat・/plan）が進行中か。生成枠は利用者ごとに 1 つで、/chat は生成中の会話が分かる（別の会話の生成中は false）。古い画面は無視してよい
    generating: bool = False


class CancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: int = Field(ge=1, le=INT64_MAX)


class CancelByClientTurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_turn_id: str = Field(
        max_length=64,
        pattern=UUID_PATTERN,
    )


class CancelResponse(BaseModel):
    deleted: bool
    pending: bool = False


class ProposalActivity(BaseModel):
    no: int
    title: str


class ProposalOut(BaseModel):
    proposal_no: int = Field(ge=1)
    snapshot_id: int
    seq: int
    note: str
    activities: list[ProposalActivity]
    created_at: datetime
    saved: bool
    # Stored itinerary for opening an earlier proposal without rebuilding it.
    payload: dict
