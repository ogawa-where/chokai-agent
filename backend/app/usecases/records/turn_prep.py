"""/chat の 1 ターンの前後：準備（会話・履歴・状態）と、プラン・答えの保存。

/chat は {conversation_id, message, client_turn_id?} を受ける。ここで会話の履歴を messages から読み、履歴の切り詰め
（20往復／6,000字。HISTORY_MAX_TURNS・HISTORY_MAX_CHARS）と同じロールの結合をサーバ側で行う。状態は
「最新 snapshot の state を土台に preferences を上書き」して作る（snapshot_store.current_state）。
保存は stream_chat_turn・build_plan の外側で行い、表示中のプランは plan_payload として渡す
（「今のプラン」の要約は保存済み snapshot の payload から作る）。Web フレームワークは知らない。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime

from pydantic import ValidationError

from app.core.settings import get_settings
from app.crud.repos import ConversationRow, DuplicateTurn, MessageRow, Repos, SnapshotRow, UserRow
from app.schemas.chat import ChatMessage
from app.schemas.coordinates import LatLon
from app.schemas.plan import PlanAction, PlanPayload, PlanState, PlanTraceRow
from app.usecases.backends.llm_profile import message_meta
from app.usecases.i18n import norm_lang
from app.usecases.planning.core.origin import device_origin
from app.usecases.planning.write.answer_text import pending_question_text
from app.usecases.planning.write.previous_plan import recall_requested, reuse_requested
from app.usecases.records.conversations import (
    TITLE_MAX_CHARS,
    TITLE_SOURCE_MANUAL,
    TurnAlreadySent,
    TurnCancelled,
    cancellation_requested,
    complete_cancellation,
    drop_unanswered_turn,
    get_own_conversation,
    list_proposals,
)
from app.usecases.records.snapshot_store import current_state, latest_payload, save_snapshot
from app.usecases.records.state_merge import split_state

# 履歴の往復数上限
HISTORY_MAX_TURNS = 20


# 日本語は最悪1字≒1 token と見積もり、履歴を6,000字に制限する。
# ツール結果は max(2,000, 9,500−履歴字数)。固定 system/tools 6,393 tokens と合わせて
# 6,393 + max(6,000 + 3,500, 9,500) = 15,893、返信込みで極端な場合のみ約16kとなる。
HISTORY_MAX_CHARS = 6_000


logger = logging.getLogger(__name__)


@dataclass
class TurnPrep:
    """/chat の1ターンの準備（保存した user message と、usecase へ渡す履歴・状態）。"""

    conversation: ConversationRow
    messages: list[ChatMessage]
    plan_state: PlanState | None
    user_message_id: int
    # 表示中のプラン＝最新 snapshot の payload（無ければ None）。「現在のプラン」の要約と変化の1行はこれから作る
    # （参加者が見たものと一致させる。plan_state は嗜好があれば snapshot が無くても None にならない）
    plan_payload: PlanPayload | None = None
    # コードが書く文（プラン・説明文）の言語＝利用者の users.lang（LLM の答えは発話の言語のまま）
    lang: str = "ja"
    question_message: str | None = None
    previous_plan: dict | None = None
    # ターンの始めに読んだ嗜好（split_state の prefs）。LLM を待つ間に別の保存が嗜好を変えても消さないよう、保存で「このターンが変えた項目」を求める基準
    base_preferences: dict | None = None


def merge_same_role(messages: list[ChatMessage]) -> list[ChatMessage]:
    """連続する同じ role の発話を改行でつなぐ（「（プランを更新しました：…）」の次の発話など）。"""
    out: list[ChatMessage] = []
    for m in messages:
        if out and out[-1].role == m.role:
            out[-1] = ChatMessage(
                role=m.role,
                content=(
                    f"{out[-1].content}\n{m.content}"[-2000:] if m.role == "user" else f"{out[-1].content}\n{m.content}"
                ),
            )
        else:
            out.append(ChatMessage(role=m.role, content=m.content))
    return out


def trim_history(
    messages: list[ChatMessage], max_turns: int = HISTORY_MAX_TURNS, max_chars: int = HISTORY_MAX_CHARS
) -> list[ChatMessage]:
    """直近 max_turns 往復に切り、合計 max_chars 字を超える間は古い方から落とす。先頭の assistant も落とす。"""
    out = messages[-max_turns * 2 :]
    while len(out) > 1 and sum(len(m.content) for m in out) > max_chars:
        out = out[1:]
    while len(out) > 1 and out[0].role == "assistant":
        out = out[1:]
    if out and len(out[-1].content) > max_chars:
        out[-1] = out[-1].model_copy(update={"content": out[-1].content[-max_chars:] if max_chars else ""})
    return out


def history_message(row: MessageRow, lang: str) -> ChatMessage:
    """保存した本文は変えず、コードの行程だけを履歴で圧縮する。"""
    meta = row.meta or {}
    text = row.content
    if row.role == "assistant" and (
        meta.get("plan") or meta.get("plan_payload") or meta.get("kind") in ("plan", "plan_reply")
    ):
        marker = "[Previous plan: recorded]" if lang == "en" else "［前のプラン：記録済み］"
        note = meta.get("change_note")
        if not note and meta.get("kind") == "plan_reply":
            note = text
        short = re.sub(r"（プランを表示しました。[^）]*）|\(Plan displayed\.[^)]*\)", "", text or "").strip()
        if short and len(short) <= 240:
            # 直しの短い返事（2〜3文）はそのまま残す。最初の1文だけだと、次のターンで同じ2文目を繰り返しても気づけない
            note, first = None, short
            marker += (" " if lang == "en" else "") + first
        if note:
            note = re.sub(r"（プランを表示しました。[^）]*）|\(Plan displayed\.[^)]*\)", "", note).strip()
            first = re.split(r"(?<=[。？！])|(?<=[.!?])\s+", note, maxsplit=1)[0][:80]
            marker += (" " if lang == "en" else "") + first
        text = marker
    return ChatMessage(role="assistant" if row.role == "assistant" else "user", content=text)


async def last_thought(repos: Repos, conversation_id: int) -> str | None:
    for row in reversed(await repos.list_messages(conversation_id)):
        if row.role == "assistant":
            return (row.meta or {}).get("thought")
    return None


def thought_meta(thought: str | None, elapsed_ms: int | None) -> dict:
    """考えの要約と時間は、あるときだけ meta に残す（無い行の meta は今までと同じ形）。"""
    return {"thought": thought, "elapsed_ms": elapsed_ms} if thought else {}


async def persist_pending_question(
    repos: Repos,
    conv_id: int,
    payload: PlanPayload,
    lang: str,
    trace: list[PlanTraceRow] | None = None,
    *,
    thought: str | None = None,
    elapsed_ms: int | None = None,
) -> str | None:
    text = pending_question_text(payload, lang)
    if not text:
        return None
    rows = await repos.list_messages(conv_id)
    if rows and rows[-1].role == "assistant" and text.rstrip("。.") in rows[-1].content.rstrip("。."):
        return None
    await repos.add_message(
        conv_id,
        "assistant",
        text,
        {
            **message_meta(),
            "kind": "plan_question",
            **thought_meta(thought, elapsed_ms),
            **({"trace": [r.model_dump() for r in trace]} if trace is not None else {}),
        },
    )
    return text


async def previous_activities(repos: Repos, user_id: int, conversation_id: int) -> list[str]:
    """直近の別の会話の、最後に表示した成立済みプランだけを使う。"""
    try:
        rows = [c for c in await repos.list_conversations(user_id) if c.id != conversation_id and c.deleted_at is None]
        rows.sort(key=lambda c: (c.last_at, c.id), reverse=True)
        for row in rows:
            snap = await repos.latest_snapshot(row.id)
            if snap and snap.payload.get("status") == "ok":
                return list(
                    dict.fromkeys(s["activity_id"] for s in snap.payload.get("slots", []) if s.get("activity_id"))
                )[:12]
    except Exception as e:  # noqa: BLE001 - 前の会話の体験を引けなくても、空のまま進める
        logger.warning("前の会話の体験を引けなかった（空のまま進める）: %s", type(e).__name__)
    return []


async def previous_plan(repos: Repos, user_id: int, conversation_id: int) -> dict | None:
    """直前の会話の最後の ok。無ければ本人の最新登録プラン。"""
    rows = [c for c in await repos.list_conversations(user_id) if c.id != conversation_id and c.deleted_at is None]
    rows.sort(key=lambda c: (c.last_at, c.id), reverse=True)
    if rows:
        for snap in reversed(await repos.list_snapshots(rows[0].id)):
            if snap.payload.get("status") == "ok":
                return snap.payload
    for saved in await repos.list_saved(user_id):
        snap = await repos.get_snapshot(saved.snapshot_id)
        if snap and snap.payload.get("status") == "ok":
            return snap.payload
    return None


async def _open_conversation(repos: Repos, user: UserRow, conversation_id: int | None, text: str) -> ConversationRow:
    """発話を受ける会話：無ければ作る（題は発話の先頭30字）、「新しい相談」で先に作った会話は最初の発話を題にする。"""
    if conversation_id is None:
        return await repos.create_conversation(user.id, text[:TITLE_MAX_CHARS])
    conv = await get_own_conversation(repos, user, conversation_id)
    if conv.title_source != TITLE_SOURCE_MANUAL and not any(
        row.role == "user" for row in await repos.list_messages(conv.id)
    ):
        await repos.update_conversation(conv.id, title=text[:TITLE_MAX_CHARS], expected_source=("temporary",))
        conv = await get_own_conversation(repos, user, conv.id)
    return conv


def turn_scope(user: UserRow) -> str:
    """二重送信の判定の範囲（一意索引 uq_messages_client_turn の turn_scope）。利用者単位。"""
    return str(user.id)


async def _add_user_message(
    repos: Repos, user: UserRow, conv: ConversationRow, text: str, client_turn_id: str | None
) -> MessageRow:
    """user 発話を保存する（取消の確認は呼び出し側の _drop_if_cancelled）。同じ client_turn_id が保存済みなら TurnAlreadySent。"""
    # turn_scope は一意索引（uq_messages_client_turn）の範囲。利用者単位にして、会話を作る前の二重送信も止める。
    # 同時に 2 本届いて事前の確認をすり抜けたものは、索引の違反（DuplicateTurn）で止まる
    meta = {"client_turn_id": client_turn_id, "turn_scope": turn_scope(user)} if client_turn_id is not None else {}
    try:
        return await repos.add_message(conv.id, "user", text, meta)
    except DuplicateTurn as e:
        raise TurnAlreadySent(client_turn_id) from e


async def _drop_if_cancelled(
    repos: Repos, user: UserRow, conv: ConversationRow, msg: MessageRow, client_turn_id: str | None
) -> None:
    """保存の前に取消が届いていれば（cancellation_requested）その発話を消して TurnCancelled。

    取消の予約（pending）だけでなく、取消済みの記録（tombstone）も見る：保存の直後に cancel が先に発話を見つけて
    消し、予約を消費してしまう順序があり、それを見逃すとモデルを呼んで宙に浮いた assistant を保存する。
    発話の保存は取消の確認より前に確定させる（cancel_client_turn が見つけられるように。確認までを 1 つのトランザクションにまとめない）。
    """
    if client_turn_id is not None and cancellation_requested(user.id, client_turn_id):
        await drop_unanswered_turn(
            repos, user.id, conv.id, msg.id, client_turn_id
        )  # 消えていれば deleted=False を記録するだけ
        complete_cancellation(user.id, client_turn_id)
        raise TurnCancelled(client_turn_id)


async def _plan_state_for_turn(
    repos: Repos, user: UserRow, conv: ConversationRow, here: LatLon | None
) -> tuple[PlanState | None, PlanPayload | None]:
    """ターンの土台になる状態（最新 snapshot＋嗜好）と、表示中のプランの payload（snapshot_id・提案つき）。"""
    plan_state, snap = await current_state(repos, user.id, conv.id)
    if snap is None:
        activities = await previous_activities(repos, user.id, conv.id)
        if activities:
            plan_state = plan_state or PlanState()
            plan_state.previous_activities = activities
    plan_payload = None
    if snap is not None:
        try:
            plan_payload = PlanPayload.model_validate(snap.payload)
            # 保存した行は snapshot_id を持たない（save_snapshot が外す）。今の snapshot の id を入れて、
            # 組み直さないターン（新しい相談の勧め）でもその id のまま流す
            plan_payload.snapshot_id = snap.id
            plan_payload.proposal_no = snap.proposal_no
            plan_payload.comparison_proposals = await list_proposals(repos, user, conv.id)
            plan_payload.other_proposals = [
                {"proposal_no": p["proposal_no"], "activities": [a["title"] for a in p["activities"]]}
                for p in plan_payload.comparison_proposals
                if p["proposal_no"] != snap.proposal_no
            ]
        except ValidationError as e:  # スキーマが変わった古い snapshot でターンを落とさず、プランの要約なしで進める
            logger.warning("snapshot %s の payload を読めないためプランの要約を付けない: %s", snap.id, e)
    if snap is None and here is not None and get_settings().intake_questions:
        plan_state = plan_state or PlanState()
        plan_state.intake = True
    if plan_state:
        device_origin(plan_state, here, norm_lang(user.lang))
    return plan_state, plan_payload


async def prepare_turn(
    repos: Repos,
    user: UserRow,
    conversation_id: int | None,
    text: str,
    now: datetime,
    client_turn_id: str | None = None,
    here: LatLon | None = None,
) -> TurnPrep:
    """会話を用意して user message を保存し、usecase へ渡す履歴と状態を作る。

    conversation_id が無ければ会話を作る（title=text の先頭30字。発話そのものなので利用者の言語に訳さない）。
    他人の会話なら ConversationNotFound。TurnPrep.lang は利用者の言語（プランと説明文の言語）。
    """
    if client_turn_id is not None and await repos.find_sent_turn(turn_scope(user), client_turn_id) is not None:
        raise TurnAlreadySent(client_turn_id)  # 保存も生成もしない
    # 会話の作成・確認の問い・発話の保存は 1 つのトランザクションにまとめる：同時の 2 本目が発話の保存で
    # TurnAlreadySent になったとき、2 本目の作った会話や問いが残らない。取消の確認はこの外（保存の確定後）
    async with repos.transaction() as tx:
        conv = await _open_conversation(tx, user, conversation_id, text)
        previous_payload = await latest_payload(tx, conv.id)
        question_message = (
            await persist_pending_question(tx, conv.id, previous_payload, user.lang) if previous_payload else None
        )
        msg = await _add_user_message(tx, user, conv, text, client_turn_id)
    await _drop_if_cancelled(repos, user, conv, msg, client_turn_id)
    await repos.touch_conversation(conv.id, now)
    rows = await repos.list_messages(conv.id)
    # 答えが付かなかった user 発話が続いても、merge_same_role が次の発話へ改行でつなぐ（意図した動作）
    history = trim_history(merge_same_role([history_message(r, user.lang) for r in rows]))
    plan_state, plan_payload = await _plan_state_for_turn(repos, user, conv, here)
    previous = await previous_plan(repos, user.id, conv.id) if reuse_requested(text) or recall_requested(text) else None
    return TurnPrep(
        previous_plan=previous,
        conversation=conv,
        messages=history,
        plan_state=plan_state,
        user_message_id=msg.id,
        plan_payload=plan_payload,
        lang=norm_lang(user.lang),
        question_message=question_message,
        base_preferences=split_state(plan_state or PlanState())[0],
    )


async def record_plan(
    repos: Repos,
    prep: TurnPrep,
    payload: PlanPayload,
    trigger: str,
    undo_of: int | None = None,
    action: PlanAction | None = None,
) -> SnapshotRow:
    """組まれたプランを保存する：嗜好側は preferences へ、残りは新しい snapshot へ。events にも1件。"""
    return await save_snapshot(
        repos,
        prep.conversation.user_id,
        prep.conversation.id,
        payload,
        trigger,
        action,
        undo_of,
        base_preferences=prep.base_preferences,
    )


def same_plan(a: PlanPayload, b: PlanPayload) -> bool:
    """2つの payload が同じプランか（日付・状態・枠の体験 id・会話側の state）。

    別の日を言われて組み直さなかったターン（suggest_new_conversation）の plan イベントは、画面へ
    「新しい相談」を届けるために出すが、プランは変わっていないので snapshot を増やさない（/chat の router）。
    """
    return (
        a.date == b.date
        and a.status == b.status
        and [s.activity_id for s in a.slots] == [s.activity_id for s in b.slots]
        and split_state(a.plan_state)[1] == split_state(b.plan_state)[1]
    )


def should_record_plan(prep: TurnPrep, payload: PlanPayload) -> bool:
    """/chat の plan イベントを snapshot に保存するか。変わっていないプラン（新しい相談の勧めだけ）は保存しない。"""
    return not (
        payload.suggest_new_conversation and prep.plan_payload is not None and same_plan(payload, prep.plan_payload)
    )


async def record_answer(repos: Repos, prep: TurnPrep, final_text: str, meta: dict) -> MessageRow:
    """assistant の最終の文（answer_replace 後）を保存する。meta は tool の要約・出典・plan の有無など。"""
    if meta.get("plan"):
        snap = await repos.latest_snapshot(prep.conversation.id)
        # 変えていない返答（確認の質問など）は、会話の履歴に新しい案のカードを付けない（画面の isNewProposal と同じ決まり）
        if (
            snap
            and snap.payload.get("status") == "ok"
            and (snap.payload.get("edit_result") or {}).get("changed") is not False
        ):
            meta = {**meta, "plan_payload": {**snap.payload, "snapshot_id": snap.id}}
    return await repos.add_message(prep.conversation.id, "assistant", final_text, {**meta, **message_meta()})
