"""POST /chat — SSE 配信と会話の保存（routers層）。

ログイン必須（Cookie が無ければ SSE を開く前に 401）。turn_prep.prepare_turn で会話を用意して
user message を保存し、既存の stream_chat_turn（シグネチャは変えない）のイベントをそのまま流しながら、
生成枠を予約し、順番待ちの間は `queue` イベントを流す（枠が無ければ 409/503）。
`plan` で snapshot を、`done` の直前に assistant の最終の文（answer_replace 後）を保存する。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing
from time import monotonic
from typing import Any

import anyio
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from starlette.types import Receive, Scope, Send

from app.core.errors import describe_failure, is_db_unavailable
from app.core.settings import Settings, get_settings
from app.core.startup import get_repos
from app.routers._deps import CurrentUser, utcnow
from app.routers._errors import ApiError, db_unavailable, errors
from app.routers._sse import SSE_HEADERS, format_sse, sse_error
from app.schemas.chat import ChatRequest
from app.schemas.plan import PlanPayload
from app.usecases.answers import answer_cards
from app.usecases.answers.thought import chat_turn_thought
from app.usecases.backends import llm_profile
from app.usecases.backends.chat_limit import ChatCapacity, ChatLease, chat_capacity, get_chat_limiter, user_state_lock
from app.usecases.backends.llm_pool import endpoint_turn
from app.usecases.backends.llm_usage import turn_llm_calls
from app.usecases.chat_turn import ERROR_GENERIC, stream_chat_turn
from app.usecases.i18n import t
from app.usecases.planning.core.progress import with_progress
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.write.answer_text import plan_answer_text
from app.usecases.records import plan_action, turn_prep
from app.usecases.records.conversation_titles import retitle
from app.usecases.records.conversations import Repos
from app.usecases.records.turn_record import TurnRecord

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"], responses=errors(401, 503))

# サーバが作った（または続けた）会話の id を返すヘッダ。発話の id は最初の turn イベントで返す。
CONVERSATION_HEADER = "X-Conversation-Id"


def validate_request(payload: ChatRequest, settings: Settings) -> None:
    """1発話の文字数の上限を超えたら 413 にする。履歴の上限は prepare_turn の切り詰めで守る。"""
    if len(payload.message) > settings.max_request_chars:
        raise ApiError(
            413,  # Content Too Large
            f"文字数の上限（{settings.max_request_chars}字）を超えています",
            "too_long",
        )


async def _undo_events(
    repos: Repos, prep: turn_prep.TurnPrep, settings: Settings, record: TurnRecord, fields: tuple[str, ...] = ()
) -> list[dict]:
    """チャットでの undo を保存して、plan イベントと文のイベントにする（戻せなければ、そう言う文だけ）。"""
    try:
        done = await plan_action.undo_in_chat(repos, prep, utcnow(), settings, fields)
    # 「日付を元に戻して」で、直前の変更は日付ではなかった：戻さず、そう言う
    except plan_action.UndoFieldUnchanged as exc:
        return [{"event": "token", "data": {"text": str(exc)}}]
    except plan_action.UndoUnavailable:  # 前の案を組み直せない：プランは変えず、そう言う
        return [{"event": "token", "data": {"text": t("undo.unavailable", prep.lang)}}]
    if done is None:
        return [{"event": "token", "data": {"text": t("undo.none", prep.lang)}}]
    payload, text, snap = done
    record.payload, record.snapshot_id = payload, snap.id
    return [{"event": "plan", "data": payload.model_dump(mode="json")}, {"event": "token", "data": {"text": text}}]


def _plan_turn_of(prep: turn_prep.TurnPrep, settings: Settings, ask_only: bool, user_text: str) -> PlanTurn:
    """この発話の PlanTurn を、設定と前のプランから組む。"""
    return PlanTurn(
        previous_plan=prep.previous_plan,
        lang=prep.lang,
        ask_only=ask_only,
        offer_options=settings.experience_options,
        intake_questions=settings.intake_questions,
        intake_voi=settings.intake_voi,
        intake_agent_questions=settings.intake_agent_questions,
        # 根拠の照合は今の発話だけに当てる（直前の plan_note と同じ役割の行が合わさると、
        # 「（◯◯を選びました）」から関心や地域を拾ってしまう）
        user_text=user_text,
    )


def _without_nul(event: dict) -> dict:
    """token・answer_replace の本文から NUL（U+0000）を取り除く。PostgreSQL の text は NUL を持てない。"""
    name, data = event["event"], event["data"]
    if name in ("token", "answer_replace") and isinstance(data.get("text"), str) and "\x00" in data["text"]:
        data = {**data, "text": data["text"].replace("\x00", "")}
        event = {**event, "data": data}
    return event


def _plan_payload_of(data: dict) -> PlanPayload:
    """plan イベントの中身を PlanPayload にし、書いた側のログ（質問・直し）を payload の私的な値に移す。"""
    writer_log = data.pop("_question_writer_log", None)
    edit_log = data.pop("_edit_tool_log", None)
    payload = PlanPayload.model_validate(data)
    payload.__pydantic_private__ = dict(payload.__pydantic_private__ or {})
    if writer_log:
        payload.__pydantic_private__["_question_writer_log"] = writer_log
    if edit_log:
        payload.__pydantic_private__["_edit_tool_log"] = edit_log
    return payload


def _turn_event_data(prep: turn_prep.TurnPrep) -> dict:
    """最初の turn イベントの中身（発話の id と、会話に残した保留中の問い）を組む。"""
    turn_data = {"user_message_id": prep.user_message_id}
    if prep.question_message:  # 保留中の問いを会話に残した（画面は発話の前に出す）
        turn_data["question_message"] = prep.question_message
    return turn_data


@endpoint_turn(stream=True, settings_arg=2, conversation_of=lambda args: args[1].conversation.id)
async def _sse_stream(
    repos: Repos, prep: turn_prep.TurnPrep, settings: Settings, ask_only: bool = False, user_text: str = ""
) -> AsyncIterator[str]:
    started = monotonic()
    record = TurnRecord()
    avoid = await turn_prep.last_thought(repos, prep.conversation.id)
    # コードが書く文（プラン・説明文）は利用者の言語（users.lang）。LLM の答えは発話の言語のまま
    plan_turn = _plan_turn_of(prep, settings, ask_only, user_text)
    stream = stream_chat_turn(
        prep.messages,
        settings=settings,
        plan_state=prep.plan_state,
        plan_payload=prep.plan_payload,
        plan_turn=plan_turn,
    )
    stream = with_progress(stream)
    try:
        turn_data = _turn_event_data(prep)
        yield format_sse({"event": "turn", "data": turn_data})
        async with aclosing(stream):
            async for event in stream:
                event = _without_nul(event)
                name, data = event["event"], event["data"]
                try:
                    if name in ("intent_disagreement", "preference_adopted"):
                        await repos.add_event(prep.conversation.user_id, prep.conversation.id, name, data)
                        continue
                    if (
                        name == "edit_record"
                    ):  # snapshot を残さない返答（確認・断り・聞き返し）の研究用の記録。画面へは流さない
                        await repos.add_event(
                            prep.conversation.user_id, prep.conversation.id, "edit_requested", data["request"]
                        )
                        await repos.add_event(
                            prep.conversation.user_id, prep.conversation.id, "edit_result", data["result"]
                        )
                        continue
                    if (
                        name == "undo_request"
                    ):  # 「さっきの変更を取り消して」：/plan の undo と同じ保存をして、戻したプランと文を流す
                        for extra in await _undo_events(repos, prep, settings, record, tuple(data.get("fields") or ())):
                            record.observe(extra["event"], extra["data"])
                            yield format_sse(extra)
                        continue
                    if name == "plan":
                        payload = _plan_payload_of(data)
                        # 別の日を言われて組み直さなかったターン（新しい相談の勧め）は、表示中のプランと
                        # 同じ payload なので保存しない（snapshot を増やさない）
                        if turn_prep.should_record_plan(prep, payload):
                            snap = await turn_prep.record_plan(repos, prep, payload, trigger="chat")
                            record.payload = payload
                            record.snapshot_id = (
                                snap.id
                            )  # payload.can_undo / snapshot_id は snapshot_store.save_snapshot が立てる
                        # 保存しないとき: payload は prep.plan_payload の写しで、最新の snapshot_id（prepare_turn が
                        # 入れる）と保存済みの can_undo をそのまま持つ。record.snapshot_id は None のまま
                        data = payload.model_dump(mode="json")
                        event = {**event, "data": data}
                    elif name == "done":
                        thought = chat_turn_thought(
                            record.tools,
                            record.payload,
                            prep.plan_payload,
                            settings,
                            prep.lang,
                            avoid=avoid,
                            user_text=user_text,
                        )
                        data = {**data, "thought": thought, "elapsed_ms": max(0, int((monotonic() - started) * 1000))}
                        # 答えの下のカード（天気・本文に出た体験）。作れなければ載せない
                        cards = answer_cards.turn_cards(
                            plan_turn,
                            "".join(record.parts),
                            record.payload or prep.plan_payload,
                            prep.lang,
                            planned=record.snapshot_id is not None,
                            settings=settings,
                        )
                        if cards:
                            data["cards"] = cards
                        event = {**event, "data": data}
                        await turn_prep.record_answer(
                            repos, prep, "".join(record.parts), record.meta(data, turn_llm_calls())
                        )
                        record.answer_saved = True
                except Exception:  # 保存の失敗は既存の error イベントで返す
                    logger.exception("会話の保存に失敗したためターンを打ち切った")
                    yield format_sse(sse_error("generic", ERROR_GENERIC, recoverable=True))
                    return
                record.observe(name, data)
                yield format_sse(event)
    except (asyncio.CancelledError, GeneratorExit):
        if record.snapshot_id is not None and not record.answer_saved:
            text = "".join(record.parts) or plan_answer_text(record.payload, lang=prep.lang)
            with anyio.CancelScope(shield=True):
                await turn_prep.record_answer(
                    repos,
                    prep,
                    text,
                    {
                        **record.meta({}, turn_llm_calls()),
                        "plan": True,
                        "snapshot_id": record.snapshot_id,
                        "cancelled": True,
                    },
                )
        raise


async def _queued_stream(
    lease: ChatLease, repos: Repos, prep: turn_prep.TurnPrep, settings: Settings, payload: ChatRequest
) -> AsyncIterator[str]:
    queued = not lease.active
    try:
        async with aclosing(lease.queue_positions()) as positions:
            async for position in positions:
                yield format_sse({"event": "queue", "data": {"position": position}})
        if queued:
            yield format_sse({"event": "queue", "data": {"position": None}})
        async with aclosing(
            _sse_stream(repos, prep, settings, ask_only=payload.ask_only, user_text=payload.message)
        ) as stream:
            async for event in stream:
                yield event
    except ChatCapacity:
        yield format_sse(sse_error("chat_capacity", "chat_capacity", recoverable=True))
    except (
        Exception
    ):  # 想定外の例外でも、画面が通信断に見えないよう error を 1 つ流して閉じる（取消・切断の CancelledError は通す）
        logger.exception("チャットの生成中に想定外の例外が出たためターンを打ち切った")
        yield format_sse(sse_error("generic", ERROR_GENERIC, recoverable=True))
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


def _chat_errors() -> dict[int | str, dict[str, Any]]:
    """409 は 3 通り（detail の形が違う）なので、説明に書き分ける。"""
    out = errors(404, 409, 413, 422)
    out[409]["description"] = (
        "chat_busy（detail は文字列）・turn_already_sent（文字列）・cancelled（detail は {code: cancelled}）"
    )
    return out


@router.post("/chat", responses=_chat_errors(), operation_id="chat", summary="チャットを 1 ターン進める（SSE）")
async def chat(payload: ChatRequest, user: CurrentUser) -> StreamingResponse:
    """チャット1ターン。未ログイン・バリデーション失敗・他人の会話・保存先の停止は SSE を開く前に返す。"""
    settings = get_settings()
    if llm_profile.state.switching:
        raise ApiError(503, t("model.switching", user.lang), "model_switching")
    validate_request(payload, settings)
    limiter = get_chat_limiter(
        0
    )  # 生成枠に入れなければ ChatBusy・ChatCapacity（routers/_errors.py が 409・503 にする）
    limiter.capacity = chat_capacity(settings)
    lease = limiter.reserve(user.id)
    response_ready = False
    try:
        repos = get_repos()
        async with user_state_lock(
            user.id
        ):  # 前提を読む間だけ。先に通った /plan の保存のあとの状態を読む（生成の間は持たない）
            prep = await turn_prep.prepare_turn(
                repos,
                user,
                payload.conversation_id,
                payload.message,
                utcnow(),
                client_turn_id=payload.client_turn_id,
                here=payload.here,
            )
        lease.conversation_id = prep.conversation.id
        response = _ChatResponse(
            _queued_stream(lease, repos, prep, settings, payload),
            lease=lease,
            media_type="text/event-stream",
            background=BackgroundTask(retitle, repos, user, prep.conversation.id, settings),
            headers={**SSE_HEADERS, CONVERSATION_HEADER: str(prep.conversation.id)},
        )
        response_ready = True
    except Exception as e:  # DB の停止は 503（SSE を開く前）。プログラムの誤りは 500 のまま
        if not is_db_unavailable(e):
            raise
        logger.error("会話を用意できなかった（保存先の停止）: %s", describe_failure(e))
        raise db_unavailable() from e
    finally:
        # 応答の送信まで進めない場合（例外・準備中の切断）も必ず返す。
        if not response_ready:
            lease.release()
    return response
