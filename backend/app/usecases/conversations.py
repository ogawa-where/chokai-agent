"""会話そのものの取得・更新・削除と、/chat の取消の予約表（usecases層。設計書 field-experiment-design §4.3）。

自分の会話・snapshot を引く（他人のものは ConversationNotFound）、新しい会話・一覧・詳細・提案の一覧、題・ピン・復元・論理削除、
そして /chat の取消（cancel_turn・cancel_client_turn）。ターンの準備は turn_prep、snapshot の保存は snapshot_store、
/plan は plan_action にある（usecases/__init__.py の地図）。Web フレームワークは知らない。
"""
from __future__ import annotations

import logging
from datetime import datetime
from time import monotonic

from app.core.errors import ChokaiError
from app.crud.repos import ConversationItemRow, ConversationRow, MessageRow, Repos, SnapshotRow, UserRow
from app.usecases.i18n import t

TITLE_MAX_CHARS = 30  # 会話の title は最初の発話の先頭30字（§4.3）


TITLE_SOURCE_MANUAL = "manual"  # 利用者が付けた題（自動の題で上書きしない）


logger = logging.getLogger(__name__)


class ConversationNotFound(ChokaiError, LookupError):
    """会話が無い、または別の利用者の会話（routers は 404 にする）。"""


class SnapshotNotFound(ChokaiError, LookupError):
    """snapshot が無い、またはその会話のものでない（routers は 404 にする。saved_plans・routes と共通）。"""


class TurnCancelled(ChokaiError):
    """ターンの準備が終わる前に、利用者が取り消した（routers は 409 cancelled にする）。"""


class TurnAlreadySent(ChokaiError):
    """同じ client_turn_id の発話がもう保存されている（二重送信。routers は 409 turn_already_sent にする）。"""


# ── 取消の予約表（/chat の取消。単一プロセス） ──
# Single-process backend only: multiple workers need a shared cancellation store.
# Pending IDs and completed-deletion tombstones both expire after ten minutes.
_CANCEL_TTL = 600


_cancelled_turns: dict[int, dict[str, float]] = {}


_completed_cancellations: dict[int, dict[str, float]] = {}


def _expire_cancellations() -> None:
    cutoff = monotonic() - _CANCEL_TTL
    for registry in (_cancelled_turns, _completed_cancellations):
        for user_id, entries in list(registry.items()):
            for turn_id, timestamp in list(entries.items()):
                if timestamp <= cutoff:
                    del entries[turn_id]
            if not entries:
                del registry[user_id]


def cancellation_requested(user_id: int, turn_id: str) -> bool:
    """このターンの取消が届いているか（予約 pending か、取消済みの記録 tombstone。期限切れは先に捨てる）。"""
    _expire_cancellations()
    return turn_id in _cancelled_turns.get(user_id, {}) or turn_id in _completed_cancellations.get(user_id, {})


def complete_cancellation(user_id: int, turn_id: str) -> None:
    """取消を処理し終えた：予約を消し、取消済みの記録（tombstone）を残す。"""
    entries = _cancelled_turns.get(user_id, {})
    entries.pop(turn_id, None)
    if not entries:
        _cancelled_turns.pop(user_id, None)
    _completed_cancellations.setdefault(user_id, {})[turn_id] = monotonic()


async def get_own_conversation(repos: Repos, user: UserRow, conversation_id: int) -> ConversationRow:
    """利用者自身の会話を引く。無い・他人のものなら ConversationNotFound。"""
    conv = await repos.get_conversation(conversation_id)
    if conv is None or conv.user_id != user.id or conv.deleted_at is not None:
        raise ConversationNotFound(conversation_id)
    return conv


async def get_own_snapshot(repos: Repos, user: UserRow, conversation_id: int, snapshot_id: int) -> SnapshotRow:
    """利用者自身の会話の snapshot を引く。会話が他人のものなら ConversationNotFound、snapshot が違えば SnapshotNotFound。"""
    conv = await get_own_conversation(repos, user, conversation_id)
    snap = await repos.get_snapshot(snapshot_id)
    if snap is None or snap.conversation_id != conv.id:
        raise SnapshotNotFound(snapshot_id)
    return snap


async def create_conversation(repos: Repos, user: UserRow, title: str | None = None) -> ConversationRow:
    """新しい会話（「新しい相談」）を作る。題を渡さなければ利用者の言語の「新しい相談」（§7）。"""
    return await repos.create_conversation(user.id, title if title is not None else t("conv.new_title", user.lang))


async def conversation_detail(repos: Repos, user: UserRow, conversation_id: int
                              ) -> tuple[ConversationRow, list[MessageRow], SnapshotRow | None]:
    """会話・その messages・最新 snapshot。他人の会話なら ConversationNotFound。"""
    conv = await get_own_conversation(repos, user, conversation_id)
    return conv, await repos.list_messages(conv.id), await repos.latest_snapshot(conv.id)


async def latest_conversation(repos: Repos, user: UserRow) -> ConversationRow | None:
    return await repos.latest_conversation(user.id)


async def drop_unanswered_turn(repos: Repos, user_id: int, conversation_id: int, message_id: int,
                               client_turn_id: str | None) -> bool:
    """会話の最後の答えのない利用者の発話を消し、その事実を本文なしの events（turn_cancelled）に 1 件残す。

    発話の削除とイベントは 1 つのトランザクション（片方だけ残らない）。イベントには発話の本文・表示名・位置を入れず、
    client_turn_id（無ければ null）と、実際に消せたか（deleted）だけを持つ。消せなかった取消の試みも記録する。
    """
    async with repos.transaction() as tx:
        deleted = await tx.delete_unanswered_user_message(conversation_id, message_id)
        await tx.add_event(user_id, conversation_id, 'turn_cancelled', {'client_turn_id': client_turn_id, 'deleted': deleted})
    return deleted


async def cancel_turn(repos: Repos, user: UserRow, conversation_id: int, message_id: int) -> bool:
    """Remove the final unanswered user message from an owned conversation."""
    conv = await get_own_conversation(repos, user, conversation_id)
    sent = next((m for m in await repos.list_messages(conv.id) if m.id == message_id), None)
    if sent is None:  # 会話に無い発話は特定できない。何も消せず、取消の記録も残さない（events を無制限に作らせない）
        return False
    return await drop_unanswered_turn(repos, user.id, conv.id, message_id, sent.meta.get('client_turn_id'))


async def cancel_client_turn(repos: Repos, user: UserRow, client_turn_id: str) -> tuple[bool, bool]:
    """Return (deleted, pending), scoped to the caller, including pre-insert stops."""
    _expire_cancellations()
    if client_turn_id in _completed_cancellations.get(user.id, {}):
        return False, False
    # Publish before the lookup awaits, so an insert completing during it sees the stop.
    _cancelled_turns.setdefault(user.id, {})[client_turn_id] = monotonic()
    msg = await repos.find_message_by_client_turn_id(user.id, client_turn_id)
    if msg is None:
        return False, client_turn_id in _cancelled_turns.get(user.id, {})
    conv = await repos.get_conversation(msg.conversation_id)
    if conv is None or conv.deleted_at is not None:
        complete_cancellation(user.id, client_turn_id)
        return False, False
    deleted = await drop_unanswered_turn(repos, user.id, msg.conversation_id, msg.id, client_turn_id)
    complete_cancellation(user.id, client_turn_id)
    return deleted, False


async def _log_event(repos: Repos, user_id: int, conversation_id: int, kind: str) -> None:
    """events に1件。書けなくても更新・削除は止めない。"""
    try:
        await repos.add_event(user_id, conversation_id, kind, {})
    except Exception:
        logger.exception('conversation event write failed')


async def update_conversation(repos: Repos, user: UserRow, conversation_id: int, *, title: str | None,
                              pinned: bool | None, restore: bool) -> None:
    """題・ピン・復元。他人・無い会話は ConversationNotFound（削除済みは復元のときだけ通す）。"""
    row = await repos.get_conversation(conversation_id)
    if row is None or row.user_id != user.id or (row.deleted_at is not None and not restore):
        raise ConversationNotFound(conversation_id)
    values = {}
    if title is not None:
        values.update(title=title.strip(), title_source=TITLE_SOURCE_MANUAL)
    if pinned is not None:
        values['pinned'] = pinned
    # 復元と題・ピンの変更は 1 つのトランザクション（復元だけ入って題が古いままの状態を残さない）。events はその後に書く
    async with repos.transaction() as tx:
        if restore:
            await tx.restore_conversation(conversation_id)
        if values:
            await tx.update_conversation(conversation_id, **values)
    if restore:
        await _log_event(repos, user.id, conversation_id, 'conversation_restored')
    if title is not None:
        await _log_event(repos, user.id, conversation_id, 'conversation_renamed')


async def delete_conversation(repos: Repos, user: UserRow, conversation_id: int, now: datetime) -> None:
    """会話を論理削除する。他人・無い・削除済みなら ConversationNotFound。"""
    await get_own_conversation(repos, user, conversation_id)
    await repos.update_conversation(conversation_id, deleted_at=now)
    await _log_event(repos, user.id, conversation_id, 'conversation_deleted')


CONVERSATION_LIST_LIMIT = 200  # 一覧の最大件数（ページ送りは作らない。docs/04 §1.3）


async def list_conversation_items(repos: Repos, user: UserRow) -> list[ConversationItemRow]:
    return await repos.list_conversation_items(user.id, limit=CONVERSATION_LIST_LIMIT)


async def list_proposals(repos: Repos, user: UserRow, conversation_id: int) -> list[dict]:
    await get_own_conversation(repos, user, conversation_id)
    latest = {}
    for row in await repos.list_snapshots(conversation_id):
        if row.payload.get("status") == "ok":
            latest[row.proposal_no] = row
    saved = {r.snapshot_id for r in await repos.list_saved(user.id)}
    return [{"proposal_no": no, "snapshot_id": row.id, "seq": row.seq,
             "note": row.payload.get("proposal_note", ""),
             "activities": [{"no": s.get("no", i + 1), "title": s.get("title", "")}
                            for i, s in enumerate(row.payload.get("slots", [])) if s.get("activity_id")],
             "created_at": row.created_at, "saved": row.id in saved,
             "payload": {**row.payload, "proposal_no": no, "snapshot_id": row.id}}
            for no, row in sorted(latest.items())]
