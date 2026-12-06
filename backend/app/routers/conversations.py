"""会話の作成・読み出し（routers層。設計書 2026-10-17 §4.3）。ログイン必須、他人の会話は 404。

GET  /conversations          発話のある会話の一覧（最大50件）
POST /conversations          新しい会話（「新しい相談」）
GET  /conversations/latest   最新の会話（無ければ 404）。ログインしたときはこれを続ける
GET  /conversations/{id}     会話・messages・最新 snapshot の payload と id
PATCH  /conversations/{id}   題・ピン・復元の変更（204）
DELETE /conversations/{id}   論理削除（204）
POST /conversations/{id}/cancel  生成中の発話を取り消す（message_id 指定）
POST /conversations/cancel   client_turn_id で取り消す（届く前の取消も受ける）
GET  /conversations/{id}/proposals  提案の一覧
"""
from __future__ import annotations

from collections.abc import Sequence

from fastapi import APIRouter, HTTPException, Response

from app.core.startup import get_repos
from app.routers._deps import ConversationId, CurrentUser, utcnow
from app.schemas.conversations import (
    CancelByClientTurnRequest,
    CancelRequest,
    CancelResponse,
    ConversationDetail,
    ConversationItem,
    ConversationOut,
    ConversationPatch,
    MessageOut,
    ProposalOut,
)
from app.usecases import accounts, conversations

router = APIRouter(prefix="/conversations", tags=["conversations"])

_NOT_FOUND = "会話が見つかりません"


def _detail(conv: conversations.ConversationRow, messages: Sequence[conversations.MessageRow] = (),
            snap: conversations.SnapshotRow | None = None) -> ConversationDetail:
    return ConversationDetail(
        conversation=ConversationOut(id=conv.id, title=conv.title, started_at=conv.started_at,
                                     last_at=conv.last_at),
        messages=[MessageOut(id=m.id, role=m.role, content=m.content, created_at=m.created_at, meta=m.meta)
                  for m in messages],
        # 送り出す payload にはどれも snapshot_id を載せる（保存した payload は null。計画3 最終レビュー M1）。
        # 復元した会話のプランもそのまま「このプランを登録」に使える。
        plan={**snap.payload, "proposal_no": snap.proposal_no, "proposal_note": snap.payload.get("proposal_note", ""), "snapshot_id": snap.id} if snap is not None else None,
        snapshot_id=snap.id if snap is not None else None,
    )


async def _load(user: accounts.UserRow, conversation_id: int) -> ConversationDetail:
    try:
        conv, messages, snap = await conversations.conversation_detail(get_repos(), user, conversation_id)
    except conversations.ConversationNotFound as e:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from e
    return _detail(conv, messages, snap)


@router.post("", response_model=ConversationDetail)
async def create(user: CurrentUser) -> ConversationDetail:
    return _detail(await conversations.create_conversation(get_repos(), user))


@router.get("", response_model=list[ConversationItem])
async def list_items(user: CurrentUser) -> list[conversations.ConversationItemRow]:
    return await conversations.list_conversation_items(get_repos(), user)


@router.get("/latest", response_model=ConversationDetail)
async def latest(user: CurrentUser) -> ConversationDetail:
    conv = await conversations.latest_conversation(get_repos(), user)
    if conv is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return await _load(user, conv.id)


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_one(conversation_id: ConversationId, user: CurrentUser) -> ConversationDetail:
    return await _load(user, conversation_id)


@router.post("/{conversation_id}/cancel", response_model=CancelResponse)
async def cancel(payload: CancelRequest, conversation_id: ConversationId,
                 user: CurrentUser) -> CancelResponse:
    try:
        return CancelResponse(deleted=await conversations.cancel_turn(get_repos(), user, conversation_id, payload.message_id))
    except conversations.ConversationNotFound as e:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from e


@router.post("/cancel", response_model=CancelResponse)
async def cancel_by_client_turn(payload: CancelByClientTurnRequest,
                                user: CurrentUser) -> CancelResponse:
    deleted, pending = await conversations.cancel_client_turn(get_repos(), user, payload.client_turn_id)
    return CancelResponse(deleted=deleted, pending=pending)


@router.patch('/{conversation_id}', status_code=204)
async def update(payload: ConversationPatch, conversation_id: ConversationId,
                 user: CurrentUser) -> Response:
    try:
        await conversations.update_conversation(get_repos(), user, conversation_id, title=payload.title,
                                                pinned=payload.pinned, restore=payload.restore)
    except conversations.ConversationNotFound as e:
        raise HTTPException(404, _NOT_FOUND) from e
    return Response(status_code=204)


@router.delete('/{conversation_id}', status_code=204)
async def delete(conversation_id: ConversationId, user: CurrentUser) -> Response:
    try:
        await conversations.delete_conversation(get_repos(), user, conversation_id, utcnow())
    except conversations.ConversationNotFound as e:
        raise HTTPException(404, _NOT_FOUND) from e
    return Response(status_code=204)


@router.get("/{conversation_id}/proposals", response_model=list[ProposalOut])
async def proposals(conversation_id: ConversationId,  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱う）
                    user: CurrentUser):
    try:
        return await conversations.list_proposals(get_repos(), user, conversation_id)
    except conversations.ConversationNotFound as e:
        raise HTTPException(404, _NOT_FOUND) from e
