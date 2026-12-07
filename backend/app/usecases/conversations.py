"""会話・プランの保存（usecases層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.3）。

/chat は {conversation_id, message, client_turn_id?} を受ける。ここで会話の履歴を messages から読み、履歴の切り詰め
（20往復／6,000字。HISTORY_MAX_TURNS・HISTORY_MAX_CHARS）と同じロールの結合をサーバ側で行う（今までフロントの trimHistory・mergeSameRole が
していたこと）。状態は「最新 snapshot の state を土台に preferences を上書き」して作り、プランが組まれる
たびに嗜好側は preferences へ、残りは新しい snapshot へ書く（state_merge.split_state）。
保存は stream_chat_turn・build_plan の外側で行い、表示中のプランは plan_payload として渡す
（§4.3「今のプラン」の要約は保存済み snapshot の payload から作る）。Web フレームワークは知らない。
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from functools import cache
from itertools import chain
from time import monotonic
from types import SimpleNamespace
from typing import Protocol

from pydantic import ValidationError

from app.core.errors import ChokaiError
from app.core.settings import Settings, get_settings
from app.crud.repos import PLAN_NOTE_KIND, ConversationItemRow, ConversationRow, MessageRow, Repos, SnapshotRow, UserRow
from app.schemas.chat import ChatMessage
from app.schemas.plan import Highlight, PlanAction, PlanPayload, PlanState, PlanTraceRow
from app.usecases.accounts import get_preferences
from app.usecases.event_log import add_event_quietly
from app.usecases.highlights import compute_highlights
from app.usecases.i18n import norm_lang, t
from app.usecases.llm_profile import message_meta
from app.usecases.plan_day import carry_period, pending_intake_action, pending_question_text
from app.usecases.planning.assemble import pace_for
from app.usecases.planning.condition_request import SHEET_KEYS, condition_reply_text, condition_request_text
from app.usecases.planning.dates import JST
from app.usecases.planning.directions import rebuild
from app.usecases.planning.edit_parse import EditSpec
from app.usecases.planning.edits import run_edit
from app.usecases.planning.engine import _day_over, _needs_date, build_plan
from app.usecases.planning.experience import more_payload
from app.usecases.planning.intake import first_premise
from app.usecases.planning.origin import device_origin, remember_origin
from app.usecases.planning.out_of_area import outside_origin, rejected_plan
from app.usecases.planning.peak import append_answer
from app.usecases.planning.preferences import ActionError
from app.usecases.planning.previous_plan import recall_requested, reuse_requested
from app.usecases.planning.progress import capture_actions, recorded_keys, stage
from app.usecases.planning.render import TIME_NOW_CHIP
from app.usecases.question_writer import write_question
from app.usecases.state_merge import merge_state, split_state
from app.usecases.thought import plan_thought

# 履歴の往復数上限
HISTORY_MAX_TURNS = 20
# 全体レビュー A-I1: 日本語は最悪1字≒1 token と見積もり、履歴を6,000字に制限する。
# ツール結果は max(2,000, 9,500−履歴字数)。固定 system/tools 6,393 tokens と合わせて
# 6,393 + max(6,000 + 3,500, 9,500) = 15,893、返信込みで極端な場合のみ約16kとなる。
HISTORY_MAX_CHARS = 6_000
TITLE_MAX_CHARS = 30  # 会話の title は最初の発話の先頭30字（§4.3）
TITLE_SOURCE_MANUAL = "manual"  # 利用者が付けた題（自動の題で上書きしない）
UNDO_TRIGGER = "undo"

logger = logging.getLogger(__name__)


class ConversationNotFound(ChokaiError, LookupError):
    """会話が無い、または別の利用者の会話（routers は 404 にする）。"""


class SnapshotNotFound(ChokaiError, LookupError):
    """snapshot が無い、またはその会話のものでない（routers は 404 にする。saved_plans・routes と共通）。"""


class TurnCancelled(ChokaiError):
    """A client cancelled before turn preparation completed."""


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


def _complete_cancellation(user_id: int, turn_id: str) -> None:
    entries = _cancelled_turns.get(user_id, {})
    entries.pop(turn_id, None)
    if not entries:
        _cancelled_turns.pop(user_id, None)
    _completed_cancellations.setdefault(user_id, {})[turn_id] = monotonic()


# ── /chat のターン準備（会話の取得・履歴・状態） ──


@dataclass
class TurnPrep:
    """/chat の1ターンの準備（保存した user message と、usecase へ渡す履歴・状態）。"""

    conversation: ConversationRow
    messages: list[ChatMessage]
    plan_state: PlanState | None
    user_message_id: int
    # 表示中のプラン＝最新 snapshot の payload（無ければ None）。「現在のプラン」の要約と変化の1行はこれから作る
    # （§4.3：参加者が見たものと一致させる。plan_state は嗜好があれば snapshot が無くても None にならない）
    plan_payload: PlanPayload | None = None
    # コードが書く文（プラン・説明文）の言語＝利用者の users.lang（§7。LLM の答えは発話の言語のまま）
    lang: str = "ja"
    question_message: str | None = None
    previous_plan: dict | None = None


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


async def current_state(repos: Repos, user_id: int, conversation_id: int) -> tuple[PlanState | None, SnapshotRow | None]:
    """会話の今の状態：最新 snapshot の state を土台に嗜好を上書きする（§4.3）。

    snapshot も嗜好も無ければ None（プランの要約をプロンプトに足さない、今までの「plan_state 無し」と同じ）。
    """
    snap = await repos.latest_snapshot(conversation_id)
    prefs = await get_preferences(repos, user_id)
    if snap is None and not prefs:
        return None, None
    return merge_state(snap.state if snap else None, prefs or None), snap


def merge_same_role(messages: list[ChatMessage]) -> list[ChatMessage]:
    """連続する同じ role の発話を改行でつなぐ（「（プランを更新しました：…）」の次の発話など）。"""
    out: list[ChatMessage] = []
    for m in messages:
        if out and out[-1].role == m.role:
            out[-1] = ChatMessage(role=m.role, content=(f"{out[-1].content}\n{m.content}"[-2000:] if m.role == "user"
                                                     else f"{out[-1].content}\n{m.content}"))
        else:
            out.append(ChatMessage(role=m.role, content=m.content))
    return out


def trim_history(messages: list[ChatMessage], max_turns: int = HISTORY_MAX_TURNS,
                 max_chars: int = HISTORY_MAX_CHARS) -> list[ChatMessage]:
    """直近 max_turns 往復に切り、合計 max_chars 字を超える間は古い方から落とす。先頭の assistant も落とす。"""
    out = messages[-max_turns * 2:]
    while len(out) > 1 and sum(len(m.content) for m in out) > max_chars:
        out = out[1:]
    while len(out) > 1 and out[0].role == "assistant":
        out = out[1:]
    if out and len(out[-1].content) > max_chars:
        out[-1] = out[-1].model_copy(update={"content": out[-1].content[-max_chars:] if max_chars else ""})
    return out


async def last_thought(repos: Repos, conversation_id: int) -> str | None:
    for row in reversed(await repos.list_messages(conversation_id)):
        if row.role == "assistant":
            return (row.meta or {}).get("thought")
    return None


def _thought_meta(thought: str | None, elapsed_ms: int | None) -> dict:
    """考えの要約と時間は、あるときだけ meta に残す（無い行の meta は今までと同じ形）。"""
    return {"thought": thought, "elapsed_ms": elapsed_ms} if thought else {}


def _plan_highlight_meta(text: str, payload: PlanPayload, lang: str) -> dict:
    highlights = []
    try:
        highlights = compute_highlights(text, "", lang=lang, plan_mode=True, plan_payload=payload)
    except Exception:
        logger.exception("highlights: computation failed")
    logger.info("highlights: %d", len(highlights))
    return {"highlights": highlights, "highlight_count": len(highlights)}


async def persist_pending_question(repos: Repos, conv_id: int, payload: PlanPayload, lang: str,
                                   trace: list[PlanTraceRow] | None = None, *, thought: str | None = None,
                                   elapsed_ms: int | None = None) -> str | None:
    text = pending_question_text(payload, lang)
    if not text:
        return None
    rows = await repos.list_messages(conv_id)
    if rows and rows[-1].role == "assistant" and text.rstrip("。.") in rows[-1].content.rstrip("。."):
        return None
    await repos.add_message(conv_id, "assistant", text, {**message_meta(), "kind": "plan_question", **_thought_meta(thought, elapsed_ms), **({"trace": [r.model_dump() for r in trace]} if trace is not None else {})})
    return text


async def _snapshot_payload(repos: Repos, conv_id: int) -> PlanPayload | None:
    snap = await repos.latest_snapshot(conv_id)
    if snap is not None:
        try:
            return PlanPayload.model_validate(snap.payload)
        except ValidationError:
            pass
    return None


async def previous_activities(repos, user_id, conversation_id):
    """直近の別の会話の、最後に表示した成立済みプランだけを使う。"""
    try:
        rows = [c for c in await repos.list_conversations(user_id) if c.id != conversation_id and c.deleted_at is None]
        rows.sort(key=lambda c: (c.last_at, c.id), reverse=True)
        for row in rows:
            snap = await repos.latest_snapshot(row.id)
            if snap and snap.payload.get('status') == 'ok':
                return list(dict.fromkeys(s['activity_id'] for s in snap.payload.get('slots', []) if s.get('activity_id')))[:12]
    except Exception:  # noqa: BLE001 - 前の会話の体験を引けなくても、空のまま進める
        pass
    return []


async def previous_plan(repos, user_id, conversation_id):
    """直前の会話の最後の ok。無ければ本人の最新登録プラン。"""
    rows = [c for c in await repos.list_conversations(user_id)
            if c.id != conversation_id and c.deleted_at is None]
    rows.sort(key=lambda c: (c.last_at, c.id), reverse=True)
    if rows:
        for snap in reversed(await repos.list_snapshots(rows[0].id)):
            if snap.payload.get('status') == 'ok':
                return snap.payload
    for saved in await repos.list_saved(user_id):
        snap = await repos.get_snapshot(saved.snapshot_id)
        if snap and snap.payload.get('status') == 'ok':
            return snap.payload
    return None


def history_message(row, lang: str) -> ChatMessage:
    """保存した本文は変えず、コードの行程だけを履歴で圧縮する。"""
    meta = row.meta or {}
    text = row.content
    if row.role == 'assistant' and (meta.get('plan') or meta.get('plan_payload') or meta.get('kind') in ('plan', 'plan_reply')):
        marker = ('[Previous plan: recorded]' if lang == 'en'
                  else '［前のプラン：記録済み］')
        note = meta.get('change_note')
        if not note and meta.get('kind') == 'plan_reply':
            note = text
        short = re.sub(r'（プランを表示しました。[^）]*）|\(Plan displayed\.[^)]*\)', '', text or '').strip()
        if short and len(short) <= 240:
            # 計画54：直しの短い返事（2〜3文）はそのまま残す。最初の1文だけだと、次のターンで同じ2文目を繰り返しても気づけない
            note, first = None, short
            marker += (' ' if lang == 'en' else '') + first
        if note:
            note = re.sub(r'（プランを表示しました。[^）]*）|\(Plan displayed\.[^)]*\)', '', note).strip()
            first = re.split(r'(?<=[。？！])|(?<=[.!?])\s+', note, maxsplit=1)[0][:80]
            marker += (' ' if lang == 'en' else '') + first
        text = marker
    return ChatMessage(role=row.role, content=text)


async def prepare_turn(repos: Repos, user: UserRow, conversation_id: int | None, text: str,
                       now: datetime, client_turn_id: str | None = None, here=None) -> TurnPrep:
    """会話を用意して user message を保存し、usecase へ渡す履歴と状態を作る。

    conversation_id が無ければ会話を作る（title=text の先頭30字。発話そのものなので利用者の言語に訳さない）。
    他人の会話なら ConversationNotFound。TurnPrep.lang は利用者の言語（§7。プランと説明文の言語）。
    """
    if conversation_id is None:
        conv = await repos.create_conversation(user.id, text[:TITLE_MAX_CHARS])
    else:
        conv = await get_own_conversation(repos, user, conversation_id)
        # 「新しい相談」で先に作った会話も、最初の利用者の発話を題にする。
        if conv.title_source != TITLE_SOURCE_MANUAL and not any(row.role == "user" for row in await repos.list_messages(conv.id)):
            await repos.update_conversation(conv.id, title=text[:TITLE_MAX_CHARS], expected_source=("temporary",))
            conv = await get_own_conversation(repos, user, conv.id)
    previous_payload = await _snapshot_payload(repos, conv.id)
    question_message = await persist_pending_question(repos, conv.id, previous_payload, user.lang) if previous_payload else None
    meta = {"client_turn_id": client_turn_id} if client_turn_id is not None else {}
    msg = await repos.add_message(conv.id, "user", text, meta)
    if client_turn_id is not None:
        _expire_cancellations()
        # 取消の予約（pending）だけでなく、取消済みの記録（tombstone）も見る：保存の直後に cancel が先に発話を見つけて
        # 消し、予約を消費してしまう順序があり、それを見逃すとモデルを呼んで宙に浮いた assistant を保存する（再レビュー 2026-10-21）
        if client_turn_id in _cancelled_turns.get(user.id, {}) or \
                client_turn_id in _completed_cancellations.get(user.id, {}):
            await repos.delete_unanswered_user_message(conv.id, msg.id)  # 消えていれば False が返るだけ
            _complete_cancellation(user.id, client_turn_id)
            raise TurnCancelled(client_turn_id)
    await repos.touch_conversation(conv.id, now)
    rows = await repos.list_messages(conv.id)
    # 答えが付かなかった user 発話が続いても、merge_same_role が次の発話へ改行でつなぐ（意図した動作）
    history = trim_history(merge_same_role([history_message(r, user.lang) for r in rows]))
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
            # 保存した行は snapshot_id を持たない（_save_snapshot が外す）。今の snapshot の id を入れて、
            # 組み直さないターン（新しい相談の勧め）でもその id のまま流す（計画4 リベース R1）
            plan_payload.snapshot_id = snap.id
            plan_payload.proposal_no = snap.proposal_no
            plan_payload.comparison_proposals = await list_proposals(repos, user, conv.id)
            plan_payload.other_proposals = [
                {"proposal_no": p["proposal_no"], "activities": [a["title"] for a in p["activities"]]}
                for p in plan_payload.comparison_proposals
                if p["proposal_no"] != snap.proposal_no]
        except ValidationError as e:  # スキーマが変わった古い snapshot でターンを落とさず、プランの要約なしで進める
            logger.warning("snapshot %s の payload を読めないためプランの要約を付けない: %s", snap.id, e)
    if snap is None and here is not None and get_settings().intake_questions:
        plan_state = plan_state or PlanState()
        plan_state.intake = True
    if plan_state:
        device_origin(plan_state,here,norm_lang(user.lang))
    previous = await previous_plan(repos, user.id, conv.id) if reuse_requested(text) or recall_requested(text) else None
    return TurnPrep(previous_plan=previous, conversation=conv, messages=history, plan_state=plan_state, user_message_id=msg.id,
                    plan_payload=plan_payload, lang=norm_lang(user.lang), question_message=question_message)


# ── undo の行き先の計算 ──


class _HistoryRow(Protocol):
    @property
    def id(self) -> int: ...
    @property
    def trigger(self) -> str: ...
    @property
    def undo_of(self) -> int | None: ...


@dataclass(frozen=True)
class _Pending:
    """これから書く行（can_undo を書く前に求めるための仮の行）。"""

    id: int
    trigger: str
    undo_of: int | None
    payload: dict


def _previous_index(rows: Sequence[_HistoryRow], i: int) -> int | None:
    """rows[i] の「1つ前」に当たる行の位置（§4.3。無ければ None）。

    undo の行 U は「U.undo_of の1つ前」と同じプランなので、その1つ前を返す（undo を2回押すと2つ前）。
    undo でない行 R の1つ前は、R の直前の行（それが undo ならそれと同じプラン）。返す行は undo でない行。
    位置は必ず小さくなる方へ進むので止まる（同じ位置は一度だけ数える）。
    """
    pos = {r.id: k for k, r in enumerate(rows)}

    @cache
    def same(k: int) -> int | None:  # rows[k] と同じプランの、undo でない行の位置
        while rows[k].trigger == UNDO_TRIGGER:
            target = pos.get(rows[k].undo_of) if rows[k].undo_of is not None else None
            if target is None or target >= k:
                return None
            prev = before(target)
            if prev is None:
                return None
            k = prev
        if getattr(rows[k], "payload", {}).get("status", "ok") != "ok":
            return same(k - 1) if k > 0 else None
        return k

    @cache
    def before(k: int) -> int | None:  # rows[k] の1つ前
        if rows[k].trigger != UNDO_TRIGGER and getattr(rows[k], "payload", {}).get("status", "ok") != "ok":
            return same(k - 1) if k > 0 else None
        base = same(k)
        if base is None or base == 0:
            return None
        return same(base - 1)

    return before(i)


async def previous_state(repos: Repos, conversation_id: int) -> tuple[dict, int] | None:
    """最新 snapshot の「1つ前」のプランの state と snapshot_id（§4.3 元に戻す）。戻せなければ None。

    state はその snapshot の payload.plan_state（会話の項目＋その時の嗜好）。嗜好も戻す（チップで変わった
    関心を元に戻す）。payload に無い古い行は会話の項目（snapshot.state）だけを返す。
    """
    rows = await repos.list_snapshots(conversation_id)
    if not rows:
        return None
    k = _previous_index(rows, len(rows) - 1)
    if k is None:
        return None
    row = rows[k]
    return (row.payload.get("plan_state") or row.state), row.id


async def _can_undo_after(repos: Repos, conversation_id: int, trigger: str, undo_of: int | None, payload: PlanPayload) -> bool:
    """これから書く行が最新になったとき、元に戻せるか（previous_state と同じ数え方）。"""
    rows: list[_HistoryRow] = list(await repos.list_snapshots(conversation_id))
    rows.append(_Pending(id=-1, trigger=trigger, undo_of=undo_of, payload={"status": payload.status}))
    return _previous_index(rows, len(rows) - 1) is not None


# ── snapshot の保存（保存と、前後の payload の差から作る events） ──


def _question_key(raw: dict) -> str | None:
    """payload（dict）が今出している問いのキー。日付・開始時刻の問いはその名前、need_question の問いと昼食の問い（kind が lunch）はその question.key、どれでもなければ None。"""
    status = raw.get("status")
    return ("visit_date" if status == "need_date" else "start_time" if status == "need_time"
            else (raw.get("question") or {}).get("key") if status == "need_question" or (raw.get("question") or {}).get("kind") == "lunch" else None)


EventSpec = tuple[str, dict]  # (events の kind, data)


def _edit_events(payload: PlanPayload, previous_seq: int) -> Iterator[EventSpec]:
    """編集の依頼と結果のイベント。編集ツールの記録があればそれを、無ければ履歴の edit 行から作る。"""
    edit_log = (payload.__pydantic_private__ or {}).get('_edit_tool_log')
    if edit_log:
        yield 'edit_requested', edit_log['request']
        yield 'edit_result', edit_log['result']
    for entry in payload.plan_state.history:
        if not edit_log and entry.kind == 'edit' and entry.seq > previous_seq:
            intent, _, target = (entry.target or '').partition(':')
            detail = json.loads(entry.change or '{}')
            yield 'edit_requested', {'source': 'text', 'ops': detail.get('ops', []), 'intent': intent, 'target': target}
            yield 'edit_result', {'status': entry.reason, 'applied': detail.get('applied', []), 'not_applied': detail.get('not_applied', []), 'reason': detail.get('reason', 'already'), 'options': detail.get('options', [])}


def _intake_events(payload: PlanPayload, previous: SnapshotRow | None, trigger: str, action: PlanAction | None,
                   previous_seq: int, old_key: str | None) -> Iterator[EventSpec]:
    """前の snapshot との差から作る問いまわりのイベント（質問文の候補・質問の打ち切り要求（question_stop）・見送り・前提の提示（premise_shown）・目的地・出発点・滞在・開始時刻）。

    書く側が途中で失敗したときに、それまでの分は書けているよう、遅延評価の generator にしてある。
    """
    writer_log = (payload.__pydantic_private__ or {}).get('_question_writer_log')
    if writer_log:
        yield 'question_candidates', {
            'ids': [c['id'] for c in writer_log['candidates']], 'kinds': [c['kind'] for c in writer_log['candidates']]}
        yield 'question_chosen', writer_log['chosen']
        yield 'question_text', {'text': writer_log['text'], 'reason': writer_log['reason']}
    old_asked = ((previous.payload.get('plan_state') or {}).get('asked') or []) if previous else []
    if 'agentq_stop_requested' in payload.plan_state.asked and 'agentq_stop_requested' not in old_asked:
        yield 'question_stop', {}
    old_asked = set((previous.payload.get("plan_state") or {}).get("asked", [])) if previous else set()
    for marker in payload.plan_state.asked:
        if marker in old_asked:
            continue
        if marker.startswith("skip:"):
            _, skipped_key, reason = marker.split(":", 2)
            if reason != "known":
                yield "question_skipped", {"key": skipped_key, "reason": reason}
        elif marker == "premise_shown":
            yield "premise_shown", {
                "keys": [k for k in ("party_count", "has_car", "effort", "origin") if "premise:" + k in payload.plan_state.asked]}

    def point_mode(key, point):
        value = str(action.value) if action and action.key == key else ''
        if value.startswith(('here:', 'tap:')):
            return value.split(':', 1)[0]
        if old_key == key:
            return 'question'
        if trigger == 'chat':
            return 'chat'
        return 'here' if point and point.status == 'device' else 'search'

    destination = payload.plan_state.destination
    old_destination = (previous.payload.get('plan_state') or {}).get('destination') if previous else None
    if (destination.model_dump(mode='json') if destination else None) != old_destination or (action and action.key in ('destination', 'destination_same')) or any(h.seq > previous_seq and (h.kind == 'destination' or (h.kind == 'edit' and h.target == 'destination')) for h in payload.plan_state.history):
        detail = {'mode': point_mode('destination', destination), 'same': destination is None}
        if destination:
            detail.update(ref=destination.ref, lat=round(destination.lat, 2), lon=round(destination.lon, 2))
        yield 'destination_set', detail
    origin = payload.plan_state.origin
    old_origin = (previous.payload.get('plan_state') or {}).get('origin') if previous else None
    if origin and origin.model_dump(mode='json') != old_origin:
        yield 'origin_set', {
            'kind': origin.kind, 'ref': origin.ref, 'lat': round(origin.lat, 2), 'lon': round(origin.lon, 2),
            'mode': point_mode('origin', origin),
            'via': 'device' if origin.status == 'device' else 'text' if trigger == 'chat' or (action and action.key == 'origin' and not str(action.value).startswith(('here:', 'tap:', 'ORG-', 'SITE-'))) else 'tap'}
    for h in payload.plan_state.history:
        if h.seq > previous_seq and h.kind == 'stay':
            yield 'stay_length_set', {
                'choice': h.target, 'start': payload.plan_state.conditions.start_time.value,
                'end': payload.plan_state.conditions.end_time.value, 'capped': h.reason == 'capped'}
    for marker in set(payload.plan_state.asked) - old_asked:
        if marker.startswith('start_past:'):
            stated = int(marker.split(':')[1])
            # Capture the engine's answer-time clock, without consulting a clock here.
            now_value = next((int(h.change) for h in reversed(payload.plan_state.history)  # pyright: ignore[reportArgumentType] - start_past 行の change は必ずある
                          if h.kind == 'start_past' and h.target == str(stated)), stated)
            yield 'start_time_past_asked', {'stated': stated, 'now': now_value}


def _question_events(payload: PlanPayload, snapshot_id: int, trigger: str, action: PlanAction | None,
                     answer_via: str | None, key: str | None, old_key: str | None,
                     logged: set[str | None]) -> Iterator[EventSpec]:
    """問いを出した・答えられたイベント。logged は、これまでの snapshot で記録済みの問いのキー。"""
    if key and key not in logged:
        yield "question_asked", {"key": key, "index": len(logged - {None})}
    if old_key and (trigger == "chat" or answer_via or (action and (action.kind == "skip_question" or action.key == "values"))):
        via = "skip" if action and action.kind == "skip_question" else "text" if trigger == "chat" else answer_via or "tap"
        yield "question_answered", {"key": old_key, "via": via, **({"snapshot_id": snapshot_id, "chosen_values": payload.plan_state.chosen_values} if old_key == "values" else {})}


def _experience_events(payload: PlanPayload, previous: SnapshotRow | None, snapshot_id: int, previous_seq: int,
                       answer_via: str | None) -> Iterator[EventSpec]:
    """今回の履歴（plan_state.history の新しい行）のうち、体験・選択・価値・昼食の行から作るイベント。"""
    liked = sorted(tag for tag, i in payload.plan_state.interests.items() if i.mean >= 1.0 and not i.avoid)
    for h in payload.plan_state.history:
        if h.seq <= previous_seq or h.kind not in ("experience", "choose", "value", "lunch"):
            continue
        if h.kind == "choose" and h.reason == "values":
            continue  # 価値の問いへの答えは question_answered と value_observed に残る（体験の札の選択と混ぜない）
        event = {"snapshot_id": snapshot_id}
        if h.kind == "lunch":
            kind = "lunch_chosen"
            event.update(json.loads(h.change or "{}"))
            selected_lunch = next((x.lunch for x in payload.slots if x.lunch), None)
            if event.get("spot_id") is None and selected_lunch:
                event["spot_id"] = selected_lunch.spot_id
            old_question = (previous.payload.get("question") or {}) if previous else {}
            source = "question" if answer_via and old_question.get("key") == "lunch" else h.reason
            event["source"] = source
        elif h.kind == "value":
            parts = (h.change or "").split()
            if len(parts) != 3:
                continue
            kind = "value_observed"
            event.update(value=h.target, v=float(parts[0].removeprefix("v=")),
                         w=float(parts[1].removeprefix("w=")), status=parts[2], source=h.reason)
        elif h.kind == "experience":
            event["liked"] = liked
            if h.target in ("options", "ask"):
                kind = "options_shown"
                event.update(decision=h.target, options=h.change.split(",") if h.change else [])
            elif h.target == "clear":
                kind = "experience_clear"
            else:
                continue
        elif h.target in ("omakase", "skip"):
            kind = "option_omakase" if h.target == "omakase" else "option_skipped"
            event["via"] = h.reason
        else:
            kind = "option_chosen"
            event.update(choice=h.target, via=h.reason)
        yield kind, event


def _activity_count_event(payload: PlanPayload, snapshot_id: int) -> EventSpec:
    """成立したプランの件数（activity_count）のイベント。"""
    st = payload.plan_state
    activities = [x for x in payload.slots if x.activity_id]
    lunch = next((x.lunch for x in payload.slots if x.lunch), None)
    return "activity_count", {
        "snapshot_id": snapshot_id, "total": len(activities),
        "morning": sum(x.slot == "morning" for x in activities),
        "afternoon": sum(x.slot == "afternoon" for x in activities),
        "pace": pace_for(SimpleNamespace(day_shape=st.day, chosen_values=st.chosen_values, effort=st.conditions.effort.value)),
        "lunch_spot_id": lunch.spot_id if lunch else None, "packed": bool(lunch and lunch.packed)}


def _addon_events(payload: PlanPayload, previous: SnapshotRow | None) -> Iterator[EventSpec]:
    """追加の提案・追加（addon_offered・addon_added）のイベント。組み立てる途中の例外は呼び出し側の try で捕まえる。"""
    st = payload.plan_state
    if payload.addon_offer:
        yield "addon_offered", {
            "activity_id": payload.addon_offer.activity_id, "spare_minutes": payload.addon_offer.spare_minutes}
    if (st.day.addon and st.day.addon in {x.activity_id for x in payload.slots if x.activity_id}
            and (not previous or st.day.addon not in {x.get("activity_id") for x in previous.payload.get("slots", [])})):
        yield "addon_added", {"activity_id": st.day.addon}


async def _save_snapshot(repos: Repos, user_id: int, conversation_id: int, payload: PlanPayload, trigger: str,
                         action: PlanAction | None, undo_of: int | None, *, answer_via: str | None = None) -> SnapshotRow:
    """snapshot と嗜好を 1 つのトランザクションで書く（どちらかが書けなければ両方書かない）。

    payload.can_undo は、この行が最新になったときに元に戻せるか（§4.3）。書く前に求めて payload に立てる。
    payload.snapshot_id は書いた後に立てる（保存した payload には入らない：行の id は書くまで決まらない）。
    """
    previous = await repos.latest_snapshot(conversation_id)
    rows = await repos.list_snapshots(conversation_id)
    plans = [r for r in rows if r.payload.get("status") == "ok"]
    prior = plans[-1] if plans else None
    if trigger == UNDO_TRIGGER and rows:
        k = _previous_index(rows, len(rows) - 1)
        target = rows[k] if k is not None else None
        if target:
            payload.proposal_no = target.proposal_no
            payload.proposal_note = target.payload.get("proposal_note", "")
    elif payload.status == "ok":
        def ids(raw):
            return {s["activity_id"] for s in raw.get("slots", []) if s.get("activity_id")}
        if prior and ids(prior.payload) == ids(payload.model_dump()):
            payload.proposal_no = prior.proposal_no
            payload.proposal_note = prior.payload.get("proposal_note", "")
        else:
            payload.proposal_no = max((r.proposal_no for r in plans), default=0) + 1
            payload.proposal_note = re.split(r"[。\n]|\.\s", payload.change_note or "")[0][:24] if prior else ""
    pending = [*rows, _Pending(-1, trigger, undo_of, {"status": payload.status})]
    k = _previous_index(pending, len(pending) - 1)
    payload.undo_proposal_no = rows[k].proposal_no if k is not None else None
    previous_history = ((previous.payload.get("plan_state") or {}).get("history") or []) if previous else []
    previous_seq = max((h["seq"] for h in previous_history), default=0)
    payload.can_undo = payload.status == "ok" and await _can_undo_after(repos, conversation_id, trigger, undo_of, payload)
    payload.snapshot_id = None  # 写した payload の古い id を保存しない（計画3 最終レビュー M1）
    if answer_via and previous and (previous.payload.get("question") or {}).get("key") == "lunch":
        for h in payload.plan_state.history:
            if h.seq > previous_seq and h.kind == "lunch":
                h.reason = "question"
    prefs, conv_state = split_state(payload.plan_state)
    # 履歴（snapshot）と嗜好は 1 つのトランザクション。どちらかが書けなければ両方書かない
    async with repos.transaction() as tx:
        snap = await tx.add_snapshot(
            conversation_id,
            payload.model_dump(mode="json"),
            conv_state,
            action.storage_fields() if action is not None else None,
            trigger,
            undo_of,
        )
        await tx.set_preferences(user_id, prefs)
    payload.snapshot_id = snap.id  # 応答（/plan・/chat の plan）に載せる。登録はこの id を送る（§5.1 C）
    await _record_event(repos, user_id, conversation_id, snap, trigger, action, undo_of)
    for kind, data in _edit_events(payload, previous_seq):
        await repos.add_event(user_id, conversation_id, kind, data)
    key = _question_key(payload.model_dump(mode="json"))
    old_key = _question_key(previous.payload) if previous else None
    try:
        for kind, data in _intake_events(payload, previous, trigger, action, previous_seq, old_key):
            await repos.add_event(user_id, conversation_id, kind, data)
        # Each earlier snapshot is durable evidence that its question was logged.
        rows = await repos.list_snapshots(conversation_id)
        logged = {_question_key(r.payload) for r in rows if r.id != snap.id}
        for kind, data in _question_events(payload, snap.id, trigger, action, answer_via, key, old_key, logged):
            await repos.add_event(user_id, conversation_id, kind, data)
    except Exception as e:  # noqa: BLE001 - 意図イベントの保存失敗は記録して続ける
        logger.warning("intake event write failed: %s", e)
    for kind, data in _experience_events(payload, previous, snap.id, previous_seq, answer_via):
        await add_event_quietly(repos, logger, "experience event write failed: %s", user_id, conversation_id, kind, data)
    if payload.status == "ok":
        count_event = _activity_count_event(payload, snap.id)
        try:
            for kind, data in chain([count_event], _addon_events(payload, previous)):
                await repos.add_event(user_id, conversation_id, kind, data)
        except Exception as e:  # noqa: BLE001 - 回数イベントの保存失敗は記録して続ける
            logger.warning("activity count event write failed: %s", e)
    return snap


async def _record_event(repos: Repos, user_id: int, conversation_id: int, snap: SnapshotRow, trigger: str,
                        action: PlanAction | None, undo_of: int | None) -> None:
    """G1（利用者をまたぐ記録）：snapshot 1つにつき events を1件。書けなくてもターンは止めない。

    kind は操作の種類（chip・recompute など）。操作の無いプランは "plan"（/chat のプランのターンも含む）。
    """
    kind = action.kind if action else ("plan" if trigger == "chat" else trigger)
    data = {"snapshot_id": snap.id, "trigger": trigger, "action_kind": action.kind if action else None,
            "undo_of": undo_of}
    await add_event_quietly(repos, logger, "events の書き込みに失敗: %s", user_id, conversation_id, kind, data)


# ── /chat のプラン・答えの保存 ──


async def record_plan(repos: Repos, prep: TurnPrep, payload: PlanPayload, trigger: str,
                      undo_of: int | None = None, action: PlanAction | None = None) -> SnapshotRow:
    """組まれたプランを保存する：嗜好側は preferences へ、残りは新しい snapshot へ（§4.3）。events にも1件。"""
    return await _save_snapshot(repos, prep.conversation.user_id, prep.conversation.id, payload, trigger,
                                action, undo_of)


def same_plan(a: PlanPayload, b: PlanPayload) -> bool:
    """2つの payload が同じプランか（日付・状態・枠の体験 id・会話側の state。設計書 2026-10-17 §5.3）。

    別の日を言われて組み直さなかったターン（suggest_new_conversation）の plan イベントは、画面へ
    「新しい相談」を届けるために出すが、プランは変わっていないので snapshot を増やさない（/chat の router）。
    """
    return (a.date == b.date and a.status == b.status
            and [s.activity_id for s in a.slots] == [s.activity_id for s in b.slots]
            and split_state(a.plan_state)[1] == split_state(b.plan_state)[1])


def should_record_plan(prep: TurnPrep, payload: PlanPayload) -> bool:
    """/chat の plan イベントを snapshot に保存するか。変わっていないプラン（新しい相談の勧めだけ）は保存しない。"""
    return not (payload.suggest_new_conversation and prep.plan_payload is not None
                and same_plan(payload, prep.plan_payload))


async def record_answer(repos: Repos, prep: TurnPrep, final_text: str, meta: dict) -> MessageRow:
    """assistant の最終の文（answer_replace 後）を保存する。meta は tool の要約・出典・plan の有無など。"""
    if meta.get("plan"):
        snap = await repos.latest_snapshot(prep.conversation.id)
        if snap and snap.payload.get("status") == "ok":
            meta = {**meta, "plan_payload": {**snap.payload, "snapshot_id": snap.id}}
    return await repos.add_message(prep.conversation.id, "assistant", final_text, {**meta, **message_meta()})


# ── /plan（apply_plan_action）と元に戻す ──


def plan_note_text(change_note: str | None, lang: str = "ja") -> str | None:
    """/plan 成功時に会話へ残す1行。変化の文が None・空白だけなら残さない（None）。フロントの表示と同じ文面。

    lang は書く時の利用者の言語（保存した文は後で言語を切り替えても変わらない。設計書 2026-10-17 §7）。
    """
    note = (change_note or "").strip()
    return t("note.plan_updated", lang, note=note) if note else None


@dataclass
class PlanActionResult:
    payload: PlanPayload
    snapshot: SnapshotRow
    question_message: str | None = None
    reply_message: str | None = None
    trace: list[PlanTraceRow] = field(default_factory=list)
    thought: str | None = None
    elapsed_ms: int | None = None
    reply_highlights: list[Highlight] = field(default_factory=list)

    request_message: str | None = None

    def __iter__(self) -> Iterator[PlanPayload | SnapshotRow]:
        """テストが (payload, snapshot) に展開するための並び。アプリ側は項目で参照する。"""
        yield self.payload
        yield self.snapshot


def plan_action_trace(payload: PlanPayload, previous: PlanPayload | None,
                      action: PlanAction | None, answered: bool, *,
                      now: datetime | None = None) -> list[PlanTraceRow]:
    """Mirror engine branches; selecting an experience does not score candidates again.

    build_plan fetches weather on every call. Dated payloads also build a
    PlanContext (season/sun windows); intake returns before Evaluator/assembly.
    """
    keys = ["read"] if answered else []
    if payload.status == "need_experience" and payload.question and payload.question.options:
        keys.append("experience")
    if payload.date is not None and not (payload.question and payload.question.key == "values"):
        keys.append("weather")
    # An existing completed plan may also be assembled for change comparisons.
    compared = (previous is not None and previous.status == "ok" and action is not None
                and action.kind != "undo"
                and not (action.kind == "chip" and (action.chip_id or "").startswith("time:")))
    if compared and now is not None:
        from app.catalog.activity_store import get_planning_data
        before = previous.plan_state
        local_now = now.astimezone(JST)
        compared = (not _needs_date(before, local_now.date())
                    and not _day_over(before, local_now, get_planning_data())
                    and (not before.intake or before.weather_sig is not None))
    if payload.status == "ok" or compared:
        keys.append("availability")
    if payload.status == "ok":
        # お昼への移動も含め、組み立てが記録した0分の移動も数える。
        if (payload.departure is not None
                or sum(s.kind == "activity" for s in payload.slots) >= 2
                or any(s.travel_minutes is not None for s in payload.slots)):
            keys.append("travel")
        if any(s.kind == "lunch" for s in payload.slots):
            keys.append("lunch")
    if payload.status in ("need_date", "need_time", "need_question"):
        keys.append("next_question")
    if payload.status == "ok":
        keys.append("plan")
    keys.append("compose")
    return [PlanTraceRow(key=key) for key in keys]


async def _add_plan_reply(repos: Repos, conv_id: int, text: str, payload: PlanPayload, lang: str, *,
                          trace: list[PlanTraceRow] | None = None, thought: str | None = None,
                          elapsed_ms: int | None = None) -> dict:
    """assistant の plan_reply 行を書き、その highlights のメタ（highlights・highlight_count）を返す。

    trace を渡したときだけ trace と考えの要約・時間を meta に付ける（渡さない行は今までと同じ形）。
    """
    highlight_meta = _plan_highlight_meta(text, payload, lang)
    meta = {**message_meta(), **highlight_meta, "plan_payload": payload.model_dump(mode="json"), "kind": "plan_reply"}
    if trace is not None:
        meta.update({"trace": [r.model_dump() for r in trace], **_thought_meta(thought, elapsed_ms)})
    await repos.add_message(conv_id, "assistant", text, meta)
    return highlight_meta


def _is_edit_action(action: PlanAction | None) -> bool:
    """編集の操作か（edit、または「編集」の質問を見送る skip_question）。"""
    return bool(action and (action.kind == "edit" or (action.kind == "skip_question" and action.key == "edit")))


def _origin_values(action: PlanAction | None) -> list:
    """操作が出発点として渡した値（set_condition の origin、または set_conditions の origin 項目）。"""
    if action and action.kind == "set_condition" and action.key == "origin":
        return [action.value]
    if action and action.kind == "set_conditions":
        return [i.value for i in action.items or [] if i.key == "origin"]
    return []


def _chip_id_starts(action: PlanAction | None, prefix: str) -> bool:
    return bool(action and action.kind == "chip" and (action.chip_id or "").startswith(prefix))


async def _plan_for_action(repos: Repos, user_id: int, conv_id: int, state: PlanState, action: PlanAction | None,
                           answer: str | None, previous_payload: PlanPayload | None, start_plan: bool,
                           now: datetime, settings: Settings | None, lang: str, data) -> PlanPayload:
    """操作に応じて payload を作る。範囲外の出発点・道順の組み直し・体験の追加候補・編集・通常の組み立ての順に判定する。"""
    outside = next((place for value in _origin_values(action) if (place := outside_origin(str(value), data, bare=True))), None)
    if outside and previous_payload and previous_payload.status == 'ok':
        return rejected_plan(previous_payload, outside, lang)
    if action is not None and _chip_id_starts(action, 'direction:') and previous_payload:
        return await _rebuild_direction(state, action, previous_payload, now, settings, lang, data)
    if (action and action.kind == 'chip' and action.chip_id == 'experience_more'
            and previous_payload and previous_payload.status == 'need_experience' and previous_payload.question):
        return await _more_experience(state, previous_payload, now, settings, lang, data)
    if action is not None and _is_edit_action(action) and previous_payload:
        return await _edited_plan(repos, user_id, conv_id, state, action, answer, previous_payload, now, settings, lang)
    payload = await build_plan(state, None if start_plan else action, now=now.astimezone(JST), settings=settings,
                               lang=lang)
    payload = await write_question(payload, settings or get_settings(), lang,
        lambda st: build_plan(st, None, now=now.astimezone(JST), settings=settings, lang=lang))
    payload.first_ok = payload.status == 'ok' and (previous_payload is None or previous_payload.status != 'ok')
    return payload


async def _rebuild_direction(state: PlanState, action: PlanAction, previous_payload: PlanPayload, now: datetime,
                             settings: Settings | None, lang: str, data) -> PlanPayload:
    """道順の向き（direction:…）を変えて、前のプランを組み直す。"""
    from app.clients.jma_client import fetch_weather_context
    weather = await fetch_weather_context(settings=settings or get_settings())
    base = previous_payload.model_copy(deep=True)
    base.plan_state = state
    payload = rebuild(base, (action.chip_id or '')[len('direction:'):], now.astimezone(JST), weather, data, lang)
    payload.first_ok = False
    return payload


async def _more_experience(state: PlanState, previous_payload: PlanPayload, now: datetime,
                           settings: Settings | None, lang: str, data) -> PlanPayload:
    """体験の問いで「もっと見る」（experience_more）：候補を足した問いを返す。"""
    from app.clients.jma_client import fetch_weather_context
    weather = await fetch_weather_context(settings=settings or get_settings())
    base = previous_payload.model_copy(deep=True)
    base.plan_state = state
    payload = more_payload(base, now.astimezone(JST), weather, data, lang)
    payload.first_ok = False
    return payload


async def _edited_plan(repos: Repos, user_id: int, conv_id: int, state: PlanState, action: PlanAction,
                       answer: str | None, previous_payload: PlanPayload, now: datetime,
                       settings: Settings | None, lang: str) -> PlanPayload:
    """編集の操作：edit は run_edit で前のプランを直し、「編集」の質問の見送りは前のプランのまま。option_chosen を1件書く。"""
    from app.catalog.activity_store import get_planning_data
    from app.clients.jma_client import fetch_weather_context
    if action.kind == 'edit':
        try:
            spec = EditSpec.loads(action.value)  # pyright: ignore[reportArgumentType] - str 以外は下の TypeError で ActionError にする
        except (ValueError, KeyError, TypeError) as exc:
            raise ActionError('invalid edit') from exc
        weather = await fetch_weather_context(settings=settings or get_settings())
        payload = run_edit(spec, state, previous_payload, now.astimezone(JST), weather,
                           get_planning_data(settings), lang).payload
    else:
        payload = previous_payload.model_copy(deep=True)
        payload.question = None
        payload.change_note = 'OK, keeping the plan as it is.' if lang == 'en' else 'では、このままにします。'
    payload.first_ok = False
    await repos.add_event(user_id, conv_id, 'option_chosen', {'label': answer, 'spec': action.value if action.kind == 'edit' else None})
    return payload


@capture_actions
async def apply_plan_action(repos: Repos, user: UserRow, conversation_id: int, action: PlanAction | None,
                            now: datetime, settings: Settings | None = None,
                            lang: str = "ja", answer: str | None = None, here=None) -> PlanActionResult:
    """/plan：合成した最新状態に操作を適用して組み直し、snapshot（trigger="plan"）と plan_note を書く。

    他人の会話なら ConversationNotFound。操作が不正なら ActionError（何も保存しない）。
    action.kind == "undo" は1つ前の snapshot の state から組み直し、trigger="undo"・undo_of=戻す前の最新で
    書く（§4.3）。戻せる行が無ければ ActionError（「戻せるプランがありません」。何も保存しない）。
    それ以外で chip_id が「今から」（TIME_NOW_CHIP）なら、今の時刻（JST）の time:<分> に置き換えてから組み直す。
    """
    started = monotonic()
    start_plan = bool(action and action.kind == "chip" and action.key == "start_plan")
    if start_plan and answer:
        raise ActionError("start_plan does not accept an answer")
    conv = await get_own_conversation(repos, user, conversation_id)
    previous_payload = await _snapshot_payload(repos, conv.id)
    avoid = await last_thought(repos, conv.id)
    premise = ""
    text_shortcut = False
    if action is not None and action.kind == UNDO_TRIGGER:
        payload, snap = await _undo(repos, user, conv.id, action, now, settings, lang)
    else:
        state, _ = await current_state(repos, user.id, conv.id)
        if action is not None and action.kind == "chip" and action.chip_id == TIME_NOW_CHIP:
            # 「今から」は今の時刻（JST）の出発にする。計画エンジンは純粋なので、時刻を知るここで直す
            # 計画36：問いの文（「今（12時40分ごろ）」）・プランの出発と同じく10分単位に切り上げる（返答が「12時34分から」と食い違った）
            j = now.astimezone(JST)
            m = j.hour * 60 + j.minute + (1 if j.second or j.microsecond else 0)
            action = action.model_copy(update={"chip_id": f"time:{min(-(-m // 10) * 10, 24 * 60 - 10)}"})
        # 設計書 2026-10-20 計画11：set_conditions も1回で組み直し、成功後だけ保存する。
        state = state or PlanState()
        if previous_payload is None and (settings or get_settings()).intake_questions:
            state.intake = True
            state.previous_activities = await previous_activities(repos, user.id, conv.id)
            if (settings or get_settings()).intake_agent_questions and 'agentq' not in state.asked:
                state.asked.append('agentq')
            if (settings or get_settings()).intake_voi and "voi" not in state.asked:
                state.asked.append("voi")  # Flow marker, like intake_done.
        device_origin(state,here,lang)
        from app.catalog.activity_store import get_planning_data
        data = get_planning_data(settings)
        if start_plan and action.areas:
            if any(area not in data.areas for area in action.areas):
                raise ActionError("invalid areas")
            state.conditions.areas.value = list(dict.fromkeys(action.areas))
            state.conditions.areas.status = "confirmed"
        if state.origin is None or state.origin.status == "device":
            remember_origin(state, [r.content for r in await repos.list_messages(conv.id) if r.role == 'user'], data, lang)
        remember_origin(state, [answer or ''], data, lang)
        if action is None and answer and previous_payload:
            action = pending_intake_action(previous_payload,answer,lang,now.astimezone(JST).date())
            text_shortcut = action is not None
        payload = await _plan_for_action(repos, user.id, conv.id, state, action, answer, previous_payload,
                                         start_plan, now, settings, lang, data)
        prev = await repos.latest_snapshot(conv.id)
        if prev is not None and prev.payload.get("status") in ("need_experience", "need_question"):
            prior = PlanPayload.model_validate(prev.payload)
            if payload.status == "need_experience" and (prior.question and prior.question.key == "values"):
                payload.notes, payload.date_chips = list(prior.notes), list(prior.date_chips)
            else:
                carry_period(prior, payload, lang)
        from app.catalog.activity_store import get_planning_data
        premise = first_premise(payload, previous_payload.plan_state if previous_payload else PlanState(),
                                get_planning_data(settings), lang)
        snap = await _save_snapshot(repos, user.id, conv.id, payload, "plan", action, None, answer_via="text" if text_shortcut else "tap" if answer else None)
    request_message = None
    if not answer and previous_payload is not None and action and (
            action.kind == "set_conditions" or (action.kind == "set_condition" and action.key in SHEET_KEYS
            and (action.key not in {"origin", "destination", "destination_same", "return_trip"} or previous_payload.status == "ok"))):
        # 計画59：地図・現在地の変更も依頼と結果を会話に残す。
        items = action.items if action.kind == "set_conditions" else [action]
        request_message = condition_request_text(items, previous_payload.plan_state, get_planning_data(settings), lang, payload.plan_state)
    note = plan_note_text(payload.change_note, lang)
    answer = answer.strip() if answer else None
    question_message = await persist_pending_question(repos, conv.id, previous_payload, lang) if answer and previous_payload else None
    if answer and previous_payload and question_message is None:
        question_message = pending_question_text(previous_payload, lang)
    answered = bool(answer) or bool(
        action and previous_payload
        and previous_payload.status in ("need_experience", "need_date", "need_time", "need_question"))
    stage("compose")
    trace = [PlanTraceRow(key=key) for key in (recorded_keys() or [])]
    from app.catalog.activity_store import get_planning_data
    thought = plan_thought(payload, previous_payload, trace, get_planning_data(settings), lang, avoid=avoid, user_text=answer)
    elapsed_ms = max(0, int((monotonic() - started) * 1000))
    reply_message = None
    reply_highlight_meta = {"highlights": []}
    def with_peak(text):
        return append_answer(text or "", payload, previous_payload, get_planning_data(settings), lang)

    if request_message:
        await repos.add_message(conv.id, "user", request_message,
                                {"kind": PLAN_NOTE_KIND, "answer": request_message, "request": True})
    elif not start_plan and (note is not None or answer):
        meta = {"kind": PLAN_NOTE_KIND}
        if payload.status == "ok":
            meta["plan_payload"] = payload.model_dump(mode="json")
        if answer:
            meta["answer"] = answer
        natural_answer = bool(answer and previous_payload and (
            previous_payload.status in ("need_date", "need_time")
            or (previous_payload.question and any(o.answer == answer for o in previous_payload.question.options))))
        if answer and (answer.endswith(("です", "ます", "ください", "。", ".", "?", "？"))):
            natural_answer = True
        content = (t("note.answer_text", lang, answer=answer) if natural_answer else
                   note if note is not None else t("note.answered", lang, answer=answer))
        await repos.add_message(conv.id, "user", content, meta)
    if not request_message and (answer or premise) and (payload.status == "ok" or premise) and (previous_payload is None or previous_payload.status != "ok"):
        from app.usecases.plan_day import plan_answer_text
        reply_message = plan_answer_text(payload, lang=lang, first_ok=True, previous=previous_payload)
        from app.catalog.activity_store import get_planning_data
        from app.usecases.planning.intake import values_ack
        ack = values_ack(previous_payload.plan_state if previous_payload else PlanState(), payload.plan_state,
                         get_planning_data(settings), lang)
        if ack:
            reply_message = ack + (" " if lang == "en" else "") + reply_message
        if premise:
            reply_message = premise + (" " if lang == "en" else "") + reply_message
        reply_message = with_peak(reply_message)
        reply_highlight_meta = await _add_plan_reply(repos, conv.id, reply_message, payload, lang,
                                                     trace=trace, thought=thought, elapsed_ms=elapsed_ms)
    if _is_edit_action(action):
        reply_message = payload.change_note
        if reply_message:
            reply_message = with_peak(reply_message)
            reply_highlight_meta = await _add_plan_reply(repos, conv.id, reply_message, payload, lang,
                                                         trace=trace, thought=thought, elapsed_ms=elapsed_ms)
    if request_message and payload.status in ("ok", "no_plan"):
        reply_message = (condition_reply_text(payload, previous_payload, lang, request_message, [i.key for i in items]) if payload.status == "ok"
                         else payload.notes[0] if payload.notes else t("req.updated", lang))
        reply_message = with_peak(reply_message)
        reply_highlight_meta = await _add_plan_reply(repos, conv.id, reply_message, payload, lang,
                                                     trace=trace, thought=thought, elapsed_ms=elapsed_ms)
    if reply_message is None and with_peak(""):
        reply_message = with_peak("")
        reply_highlight_meta = await _add_plan_reply(repos, conv.id, reply_message, payload, lang)
    if start_plan:
        reply_message = await persist_pending_question(repos, conv.id, payload, lang, trace, thought=thought, elapsed_ms=elapsed_ms)
        await repos.add_event(user.id, conv.id, "start_plan", action.storage_fields())
    if payload.status != "ok" and (answer or request_message):
        await persist_pending_question(repos, conv.id, payload, lang, trace, thought=thought, elapsed_ms=elapsed_ms)
    await repos.touch_conversation(conv.id, now)
    return PlanActionResult(payload, snap, question_message, reply_message, trace, thought, elapsed_ms,
                            request_message=request_message, reply_highlights=[Highlight(**h) for h in reply_highlight_meta["highlights"]])


async def _undo(repos: Repos, user: UserRow, conversation_id: int, action: PlanAction, now: datetime,
                settings: Settings | None, lang: str = "ja") -> tuple[PlanPayload, SnapshotRow]:
    """元に戻す（§4.3）：1つ前のプランの state を undo 操作で組み直す。天気が変わっていればそれも1行に足す。"""
    latest = await repos.latest_snapshot(conversation_id)
    prev = await previous_state(repos, conversation_id)
    if latest is None or prev is None:
        raise ActionError(t("err.nothing_to_undo", lang))
    prev_state, _ = prev
    if "interests" not in prev_state:  # 会話の項目だけの古い行：嗜好は今のものを使う（消さない）
        restored = merge_state(prev_state, await get_preferences(repos, user.id) or None)
    else:
        restored = PlanState.model_validate(prev_state)
    current, _ = await current_state(repos, user.id, conversation_id)
    restored.asked = list(dict.fromkeys([*(current.asked if current else []), *restored.asked]))
    payload = await build_plan(restored, action, now=now.astimezone(JST), settings=settings, lang=lang)
    target = await repos.get_snapshot(prev[1])
    note = t("change.undo_proposal", lang, no=target.proposal_no if target else 1)
    if restored.weather_sig is not None and payload.plan_state.weather_sig != restored.weather_sig:
        note = f"{note}{t('sep.sentence', lang)}{t('note.weather_updated', lang)}"
    payload.change_note = note
    snap = await _save_snapshot(repos, user.id, conversation_id, payload, UNDO_TRIGGER, action, latest.id)
    return payload, snap


# ── 会話の詳細・一覧・取消・更新・削除 ──


async def conversation_detail(repos: Repos, user: UserRow, conversation_id: int
                              ) -> tuple[ConversationRow, list[MessageRow], SnapshotRow | None]:
    """会話・その messages・最新 snapshot。他人の会話なら ConversationNotFound。"""
    conv = await get_own_conversation(repos, user, conversation_id)
    return conv, await repos.list_messages(conv.id), await repos.latest_snapshot(conv.id)


async def latest_conversation(repos: Repos, user: UserRow) -> ConversationRow | None:
    return await repos.latest_conversation(user.id)


async def cancel_turn(repos: Repos, user: UserRow, conversation_id: int, message_id: int) -> bool:
    """Remove the final unanswered user message from an owned conversation."""
    conv = await get_own_conversation(repos, user, conversation_id)
    return await repos.delete_unanswered_user_message(conv.id, message_id)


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
        _complete_cancellation(user.id, client_turn_id)
        return False, False
    deleted = await repos.delete_unanswered_user_message(msg.conversation_id, msg.id)
    _complete_cancellation(user.id, client_turn_id)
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
    if restore:
        await repos.restore_conversation(conversation_id)
        await _log_event(repos, user.id, conversation_id, 'conversation_restored')
    values = {}
    if title is not None:
        values.update(title=title.strip(), title_source=TITLE_SOURCE_MANUAL)
    if pinned is not None:
        values['pinned'] = pinned
    if values:
        await repos.update_conversation(conversation_id, **values)
    if title is not None:
        await _log_event(repos, user.id, conversation_id, 'conversation_renamed')


async def delete_conversation(repos: Repos, user: UserRow, conversation_id: int, now: datetime) -> None:
    """会話を論理削除する。他人・無い・削除済みなら ConversationNotFound。"""
    await get_own_conversation(repos, user, conversation_id)
    await repos.update_conversation(conversation_id, deleted_at=now)
    await _log_event(repos, user.id, conversation_id, 'conversation_deleted')


async def list_conversation_items(repos: Repos, user: UserRow) -> list[ConversationItemRow]:
    return await repos.list_conversation_items(user.id)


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
