"""POST /chat — SSE 配信と会話の保存（routers層 / 04編 §2、設計書 2026-10-17 §4.3）。

ログイン必須（Cookie が無ければ SSE を開く前に 401）。conversations.prepare_turn で会話を用意して
user message を保存し、既存の stream_chat_turn（シグネチャは変えない）のイベントをそのまま流しながら、
`plan` で snapshot を、`done` の直前に assistant の最終の文（answer_replace 後）を保存する。
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing
from time import monotonic
from typing import Any

import anyio
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from starlette.types import Receive, Scope, Send

from app.core.errors import DB_ERRORS
from app.core.settings import Settings, get_settings
from app.core.startup import get_repos
from app.routers._deps import CurrentUser, db_unavailable, utcnow
from app.schemas.chat import ChatRequest, ErrorEvent
from app.schemas.plan import PlanPayload
from app.usecases import answer_cards, conversations, llm_profile, plan_day
from app.usecases.chat_limit import ChatBusy, ChatCapacity, ChatLease, chat_capacity, get_chat_limiter
from app.usecases.chat_turn import ERROR_GENERIC, stream_chat_turn
from app.usecases.conversation_titles import retitle
from app.usecases.conversations import Repos
from app.usecases.i18n import t
from app.usecases.llm_pool import endpoint_turn
from app.usecases.plan_day import PlanTurn
from app.usecases.planning.progress import with_progress
from app.usecases.thought import chat_turn_thought

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])

# 04編 §4.5-5: この3つは必須
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}
# サーバが作った（または続けた）会話の id を返すヘッダ。発話の id は最初の turn イベントで返す。
CONVERSATION_HEADER = "X-Conversation-Id"
# SSE を開く前のエラーの識別子（too_long・conversation_not_found）。detail の文は日本語のまま、画面は
# この code から利用者の言語の文を選ぶ（最終レビュー I3・設計書 2026-10-17 §7.1）
ERROR_CODE_HEADER = "X-Error-Code"


def validate_request(payload: ChatRequest, settings: Settings) -> None:
    """04編 §2.1 の上限（1発話の文字数）。履歴の上限は prepare_turn の切り詰めで守る。"""
    if len(payload.message) > settings.max_request_chars:
        raise HTTPException(
            status_code=413,  # Content Too Large
            detail=f"文字数の上限（{settings.max_request_chars}字）を超えています",
            headers={ERROR_CODE_HEADER: "too_long"},
        )


def admission_error(exc: ChatBusy | ChatCapacity) -> HTTPException:
    """生成枠に入れなかった（同じ利用者が生成中なら 409、待機期限超過なら 503）ときの HTTP 応答。SSE を開く前に返す。"""
    code = "chat_busy" if isinstance(exc, ChatBusy) else "chat_capacity"
    return HTTPException(status_code=409 if code == "chat_busy" else 503, detail=code,
                         headers={ERROR_CODE_HEADER: code})


def format_sse(event: dict) -> str:
    return f"event: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"


class _TurnRecord:
    """ストリームから、保存する assistant の文と meta を積む（§4.3 の messages.meta）。"""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.replace_reasons: list[str] = []
        self.snapshot_id: int | None = None
        self.payload: PlanPayload | None = None
        self.answer_saved = False
        self.queries: dict[str, list[str]] = {}
        self.tools: list[dict] = []
        self.trace: list[dict] = []

    def observe(self, name: str, data: dict) -> None:
        if name == "token":
            self.parts.append(data.get("text", ""))
        elif name == "answer_replace":
            self.parts = [data.get("text", "")]
            self.replace_reasons = list(data.get("reasons", []))
        elif name == "tool_start" and data.get("planKey"):
            self.trace.append({"key": data["planKey"]})
            self.tools.append({"tool": "_plan_action", "planKey": data["planKey"]})
        elif name == "tool_start":
            self.trace.append({"id": data.get("id", ""), "tool": data.get("tool", ""), "label": data.get("label", ""), "queries": data.get("queries", []), "pattern": data.get("pattern", ""), "presearch": data.get("presearch", False)})
            if data.get("queries"):
                self.queries[data.get("id", "")] = list(data["queries"])
        elif name == "tool_end":
            summary = {"tool": data.get("tool"), "hit_count": data.get("hit_count", 0)}
            if data.get("id") in self.queries:
                summary["queries"] = self.queries[data["id"]]
            self.tools.append(summary)

    def meta(self, done: dict) -> dict:
        return {**done, "highlights": done.get("highlights", []),
                "highlight_count": len(done.get("highlights", [])), "plan": self.snapshot_id is not None, "snapshot_id": self.snapshot_id,
                "replace_reasons": self.replace_reasons, "tools": self.tools, "trace": self.trace,
                **({"change_note": self.payload.change_note} if self.payload and self.payload.change_note else {})}


@endpoint_turn(stream=True, settings_arg=2)
async def _sse_stream(repos: Repos, prep: conversations.TurnPrep, settings: Settings,
                      ask_only: bool = False, user_text: str = "") -> AsyncIterator[str]:
    started = monotonic()
    record = _TurnRecord()
    avoid = await conversations.last_thought(repos, prep.conversation.id)
    # コードが書く文（プラン・説明文）は利用者の言語（users.lang）。LLM の答えは発話の言語のまま（設計書 §7）
    plan_turn = PlanTurn(
        previous_plan=prep.previous_plan, lang=prep.lang, ask_only=ask_only, offer_options=settings.experience_options,
        intake_questions=settings.intake_questions,
        intake_voi=settings.intake_voi,
        intake_agent_questions=settings.intake_agent_questions,
        # 根拠の照合は今の発話だけに当てる（直前の plan_note と同じ役割の行が合わさると、
        # 「（◯◯を選びました）」から関心や地域を拾った。計画30 の実機）
        user_text=user_text)
    stream = stream_chat_turn(prep.messages, settings=settings, plan_state=prep.plan_state,
                              plan_payload=prep.plan_payload, plan_turn=plan_turn)
    stream = with_progress(stream)
    try:
        turn_data = {"user_message_id": prep.user_message_id}
        if prep.question_message:  # 計画30：保留中の問いを会話に残した（画面は発話の前に出す）
            turn_data["question_message"] = prep.question_message
        yield format_sse({"event": "turn", "data": turn_data})
        async with aclosing(stream):
            async for event in stream:
                name, data = event["event"], event["data"]
                try:
                    if name in ("intent_disagreement", "preference_adopted"):
                        await repos.add_event(prep.conversation.user_id, prep.conversation.id, name, data)
                        continue
                    if name == "plan":
                        writer_log = data.pop('_question_writer_log', None)
                        edit_log = data.pop('_edit_tool_log', None)
                        payload = PlanPayload.model_validate(data)
                        payload.__pydantic_private__ = dict(payload.__pydantic_private__ or {})
                        if writer_log:
                            payload.__pydantic_private__['_question_writer_log'] = writer_log
                        if edit_log:
                            payload.__pydantic_private__['_edit_tool_log'] = edit_log
                        # 別の日を言われて組み直さなかったターン（新しい相談の勧め）は、表示中のプランと
                        # 同じ payload なので保存しない（snapshot を増やさない。設計書 2026-10-17 §5.3）
                        if conversations.should_record_plan(prep, payload):
                            snap = await conversations.record_plan(repos, prep, payload, trigger="chat")
                            record.payload = payload
                            record.snapshot_id = snap.id  # payload.can_undo / snapshot_id は _save_snapshot が立てる
                        # 保存しないとき: payload は prep.plan_payload の写しで、最新の snapshot_id（prepare_turn が
                        # 入れる）と保存済みの can_undo をそのまま持つ。record.snapshot_id は None のまま
                        data = payload.model_dump(mode="json")
                        event = {**event, "data": data}
                    elif name == "done":
                        thought = chat_turn_thought(record.tools, record.payload, prep.plan_payload,
                                                    settings, prep.lang, avoid=avoid, user_text=user_text)
                        data = {**data, "thought": thought, "elapsed_ms": max(0, int((monotonic() - started) * 1000))}
                        # 計画83：答えの下のカード（天気・本文に出た体験）。作れなければ載せない
                        cards = answer_cards.turn_cards(plan_turn, "".join(record.parts), record.payload or prep.plan_payload,
                                                        prep.lang, planned=record.snapshot_id is not None, settings=settings)
                        if cards:
                            data["cards"] = cards
                        event = {**event, "data": data}
                        await conversations.record_answer(repos, prep, "".join(record.parts), record.meta(data))
                        record.answer_saved = True
                except Exception:  # 保存の失敗は既存の error イベントで返す
                    logger.exception("会話の保存に失敗したためターンを打ち切った")
                    yield format_sse({"event": "error",
                                      "data": ErrorEvent(message=ERROR_GENERIC, recoverable=True,
                                                        code="generic").model_dump()})
                    return
                record.observe(name, data)
                yield format_sse(event)
    except (asyncio.CancelledError, GeneratorExit):
        if record.snapshot_id is not None and not record.answer_saved:
            text = "".join(record.parts) or plan_day.plan_answer_text(record.payload, lang=prep.lang)
            with anyio.CancelScope(shield=True):
                await conversations.record_answer(
                    repos, prep, text, {**record.meta({}), "plan": True,
                                        "snapshot_id": record.snapshot_id, "cancelled": True})
        raise


async def _queued_stream(lease: ChatLease, repos: Repos, prep: conversations.TurnPrep, settings: Settings,
                         payload: ChatRequest) -> AsyncIterator[str]:
    queued = not lease.active
    try:
        while not lease.active:
            lease.changed.clear()
            position = lease.position
            yield format_sse({"event": "queue", "data": {"position": position}})
            if lease.active:
                break
            try:
                await asyncio.wait_for(lease.changed.wait(), max(0, lease.deadline - monotonic()))
            except TimeoutError:
                raise ChatCapacity() from None
        if queued:
            yield format_sse({"event": "queue", "data": {"position": None}})
        async with aclosing(_sse_stream(repos, prep, settings, ask_only=payload.ask_only, user_text=payload.message)) as stream:
            async for event in stream:
                yield event
    except ChatCapacity:
        yield format_sse({"event": "error", "data": {"code": "chat_capacity", "message": "chat_capacity", "recoverable": True}})
    finally:
        lease.release()


class _ChatResponse(StreamingResponse):
    """送信処理全体を囲み、ストリーム開始前の切断でも枠を返す。"""

    def __init__(self, *args: Any, lease: ChatLease, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.lease = lease

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        background = self.background
        self.background = None
        try:
            async with aclosing(self.body_iterator):
                await super().__call__(scope, receive, send)
        finally:
            self.lease.release()
        if background is not None:
            await background()


@router.post("/chat")
async def chat(payload: ChatRequest,
               user: CurrentUser) -> StreamingResponse:
    """チャット1ターン。未ログイン・バリデーション失敗・他人の会話・保存先の停止は SSE を開く前に返す（04編 §5）。"""
    settings = get_settings()
    if llm_profile.state.switching:
        raise HTTPException(status_code=503, detail=t("model.switching", user.lang))
    validate_request(payload, settings)
    try:
        limiter = get_chat_limiter(0)
        limiter.capacity = chat_capacity(settings)
        lease = limiter.reserve(user.id)
    except (ChatBusy, ChatCapacity) as e:
        raise admission_error(e) from e
    response_ready = False
    try:
        repos = get_repos()
        prep = await conversations.prepare_turn(repos, user, payload.conversation_id, payload.message, utcnow(),
                                                client_turn_id=payload.client_turn_id, here=payload.here)
        response = _ChatResponse(
            _queued_stream(lease, repos, prep, settings, payload), lease=lease,
            media_type="text/event-stream",
            background=BackgroundTask(retitle, repos, user, prep.conversation.id, settings),
            headers={**SSE_HEADERS, CONVERSATION_HEADER: str(prep.conversation.id)},
        )
        response_ready = True
    except conversations.TurnCancelled as e:
        raise HTTPException(status_code=409, detail={"code": "cancelled"},
                            headers={ERROR_CODE_HEADER: "cancelled"}) from e
    except conversations.ConversationNotFound as e:
        raise HTTPException(status_code=404, detail="会話が見つかりません",
                            headers={ERROR_CODE_HEADER: "conversation_not_found"}) from e
    except DB_ERRORS as e:  # DB の停止は 503（SSE を開く前）。プログラムの誤りは 500 のまま
        logger.exception("会話を用意できなかった（保存先の停止）")
        raise db_unavailable() from e
    finally:
        # 応答の送信まで進めない場合（例外・準備中の切断）も必ず返す。
        if not response_ready:
            lease.release()
    return response
