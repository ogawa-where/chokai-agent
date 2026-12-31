"""会話の作成・読み出し（routers層）。ログイン必須、他人の会話は 404。

GET  /conversations          発話のある会話の一覧（最大200件）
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

from fastapi import APIRouter, Response

from app.core.startup import get_repos
from app.routers._deps import ConversationId, CurrentUser, utcnow
from app.routers._errors import errors
from app.schemas.conversations import (
    CancelByClientTurnRequest,
    CancelRequest,
    CancelResponse,
    ConversationDetail,
    ConversationItem,
    ConversationPatch,
    ConversationSummary,
    MessageItem,
    ProposalItem,
)
from app.usecases.accounts import accounts
from app.usecases.backends.chat_limit import get_chat_limiter
from app.usecases.records import conversations

router = APIRouter(prefix="/conversations", tags=["conversations"], responses=errors(401, 503))


def _detail(
    conv: conversations.ConversationRow,
    messages: Sequence[conversations.MessageRow] = (),
    snap: conversations.SnapshotRow | None = None,
) -> ConversationDetail:
    return ConversationDetail(
        conversation=ConversationSummary(
            id=conv.id, title=conv.title, started_at=conv.started_at, last_at=conv.last_at
        ),
        messages=[
            MessageItem(
                id=m.id,
                role=m.role,
                content=m.content,
                created_at=m.created_at,
                # 呼び出しごとの使用量（台の名前を含む）は画面へ返さない
                meta={k: v for k, v in m.meta.items() if k != "llm_calls"},
            )
            for m in messages
        ],
        # 送り出す payload にはどれも snapshot_id を載せる（保存した payload は null）。
        # 復元した会話のプランもそのまま「このプランを登録」に使える。
        plan={
            **snap.payload,
            "proposal_no": snap.proposal_no,
            "proposal_note": snap.payload.get("proposal_note", ""),
            "snapshot_id": snap.id,
        }
        if snap is not None
        else None,
        snapshot_id=snap.id if snap is not None else None,
    )


async def _load(user: accounts.UserRow, conversation_id: int) -> ConversationDetail:
    conv, messages, snap = await conversations.conversation_detail(get_repos(), user, conversation_id)
    out = _detail(conv, messages, snap)
    out.generating = get_chat_limiter(0).is_generating(user.id, conversation_id)
    return out


@router.post(
    "",
    response_model=ConversationDetail,
    status_code=201,
    operation_id="create_conversation",
    summary="新しい会話を作る",
)
async def create(user: CurrentUser) -> ConversationDetail:
    return _detail(await conversations.create_conversation(get_repos(), user))


@router.get("", response_model=list[ConversationItem], operation_id="list_conversations", summary="会話の一覧を取る")
async def list_items(user: CurrentUser) -> list[conversations.ConversationItemRow]:
    return await conversations.list_conversation_items(get_repos(), user)


@router.get(
    "/latest",
    response_model=ConversationDetail,
    responses=errors(404),
    operation_id="get_latest_conversation",
    summary="最新の会話を取る",
)
async def latest(user: CurrentUser) -> ConversationDetail:
    conv = await conversations.latest_conversation(get_repos(), user)
    if conv is None:
        raise conversations.ConversationNotFound
    return await _load(user, conv.id)


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetail,
    responses=errors(404, 422),
    operation_id="get_conversation",
    summary="会話を 1 件取る",
)
async def get_one(conversation_id: ConversationId, user: CurrentUser) -> ConversationDetail:
    return await _load(user, conversation_id)


@router.post(
    "/{conversation_id}/cancel",
    response_model=CancelResponse,
    responses=errors(404, 422),
    operation_id="cancel_turn",
    summary="送信した発話を取り消す",
)
async def cancel(payload: CancelRequest, conversation_id: ConversationId, user: CurrentUser) -> CancelResponse:
    return CancelResponse(
        deleted=await conversations.cancel_turn(get_repos(), user, conversation_id, payload.message_id)
    )


@router.post(
    "/cancel",
    response_model=CancelResponse,
    responses=errors(422),
    operation_id="cancel_turn_by_client_turn",
    summary="client_turn_id で発話を取り消す",
)
async def cancel_by_client_turn(payload: CancelByClientTurnRequest, user: CurrentUser) -> CancelResponse:
    deleted, pending = await conversations.cancel_client_turn(get_repos(), user, payload.client_turn_id)
    return CancelResponse(deleted=deleted, pending=pending)


@router.patch(
    "/{conversation_id}",
    status_code=204,
    responses=errors(404, 422),
    operation_id="update_conversation",
    summary="会話の題・ピン・復元を変える",
)
async def update(payload: ConversationPatch, conversation_id: ConversationId, user: CurrentUser) -> Response:
    await conversations.update_conversation(
        get_repos(), user, conversation_id, title=payload.title, pinned=payload.pinned, restore=payload.restore
    )
    return Response(status_code=204)


@router.delete(
    "/{conversation_id}",
    status_code=204,
    responses=errors(404, 422),
    operation_id="delete_conversation",
    summary="会話を削除する（論理削除）",
)
async def delete(conversation_id: ConversationId, user: CurrentUser) -> Response:
    await conversations.delete_conversation(get_repos(), user, conversation_id, utcnow())
    return Response(status_code=204)


@router.get(
    "/{conversation_id}/proposals",
    response_model=list[ProposalItem],
    responses=errors(404, 422),
    operation_id="list_proposals",
    summary="会話の過去の案を一覧する",
)
async def proposals(conversation_id: ConversationId, user: CurrentUser) -> list[dict]:
    return await conversations.list_proposals(get_repos(), user, conversation_id)
