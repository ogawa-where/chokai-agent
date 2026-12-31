"""LLM を呼ばずに、プランを変えない確認・聞き返しだけを返す段（質問の形の「外す」の確認）。
LLM の自由文に任せると、変えていないのに「外しますね」と答えることがあった。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime

from app.catalog.activity_store import get_planning_data
from app.clients import jma_client
from app.schemas.chat import TokenEvent
from app.schemas.plan import PlanPayload
from app.usecases.chat_turn.context import TurnContext, assistant_texts
from app.usecases.chat_turn.plan_narration import chat_plan_text
from app.usecases.chat_turn.sse_events import done_event, sse_event
from app.usecases.dialogue.edit_requested import edit_requested
from app.usecases.dialogue.question_writer import plan_event_data
from app.usecases.i18n import t
from app.usecases.planning.apply.restore import attach_dismissed
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read import edit_request as edit_read
from app.usecases.planning.read.edit_remove import consulting_removal
from app.usecases.planning.read.edit_undo import revert_fields, undo_request
from app.usecases.planning.read.request_kind import YES, short_reply
from app.usecases.planning.run import edit_unchanged_replies
from app.usecases.planning.run.engine import plan


def _answer(payload: PlanPayload, turn: PlanTurn, kind: str) -> list[dict]:
    """プラン（変えていない）と、返す文と、終わりのイベント。変えておらず問いも出さない・下ろさない返事は、プランを出さない
    （出すと同じプランのカードが新しく出る。LLM 経路の「変わらない plan_day は積まない」と同じ決まり）。"""
    events = [sse_event("token", TokenEvent(text=payload.change_note or "")), done_event()]
    before = turn.plan_payload  # このターンの前に表示していたプラン（turn.latest はこのターンの結果を含む）
    unchanged = payload.edit_result is not None and not payload.edit_result.get("changed")
    if unchanged and payload.question is None and before is not None and before.question is None:
        # snapshot を増やさないので、研究用の記録（edit_requested / edit_result。どの種類の返答か）はここで events に渡す（router が保存し、画面へは流さない）
        return [*_edit_log(payload, kind), *events]
    return [{"event": "plan", "data": plan_event_data(payload)}, *events]


def _edit_log(payload: PlanPayload | None, kind: str) -> list[dict]:
    """snapshot を残さない返答の edit_requested / edit_result（router が events へ書く内部イベント。画面へは流さない）。"""
    record = (payload.edit_result if payload else None) or {}
    return [
        {
            "event": "edit_record",
            "data": {
                "request": {"source": "rule", "ops": [], "intent": kind, "target": ""},
                "result": {
                    "status": record.get("status", "unchanged"),
                    "applied": record.get("applied", []),
                    "not_applied": record.get("not_applied", []),
                    "reason": kind,
                    "options": [],
                },
            },
        }
    ]


async def accept_date(ctx: TurnContext) -> AsyncIterator[dict]:
    """日付の確認（「来年の12月5日にしますか？」）への「はい」「お願い」は、その日付に決める（チップを押したときと同じ組み直し）。"""
    turn = ctx.turn
    shown = turn.plan_payload
    question = shown.question if shown else None
    dates = [o for o in question.options if o.action.kind == "set_condition"] if question else []
    if (
        shown is None
        or shown.status not in ("need_date", "ok")
        or question is None
        or question.key != "visit_date"
        or len(dates) != 1
        or short_reply(turn.user_text) not in YES
    ):
        return
    if not turn.prev_assistant:
        turn.prev_assistant = next(iter(reversed(assistant_texts(ctx.messages))), "")
    asked = (question.text or shown.change_note or "").strip()  # 表示中のプランへの問いは文を change_note に持つ
    if turn.prev_assistant and asked not in turn.prev_assistant:
        return
    if turn.weather is None:
        turn.weather = await jma_client.fetch_weather_context(settings=ctx.settings)
    data = get_planning_data(ctx.settings)
    payload = attach_dismissed(
        plan(
            shown.plan_state.model_copy(deep=True),
            turn.now or datetime.now(JST),
            turn.weather,
            dates[0].action,
            data=data,
            lang=turn.lang,
        ),
        data,
        turn.lang,
    )
    turn.payloads.append(payload)
    yield {"event": "plan", "data": plan_event_data(payload)}
    yield sse_event("token", TokenEvent(text=chat_plan_text(payload, turn, ctx.settings)))
    yield done_event()


async def decline_pending(ctx: TurnContext) -> AsyncIterator[dict]:
    """出した確認・案への「いいえ」「やっぱりいい」は、何も変えず、そのままにすると返す（外す・昼・替えを実行しない）。"""
    turn = ctx.turn
    if not turn.prev_assistant:  # 履歴を読む前の段なので、直前の返答を自分で取る
        turn.prev_assistant = next(iter(reversed(assistant_texts(ctx.messages))), "")
    payload = edit_unchanged_replies.declined_pending(turn)
    if payload is not None:
        for event in _answer(payload, turn, "declined"):
            yield event
        return
    asked = edit_unchanged_replies.declined_date(turn)
    if asked is not None:
        for event in _edit_log(None, "declined_date"):
            yield event
        yield sse_event("token", TokenEvent(text=asked))
        yield done_event()


async def refuse_removal_without_plan(ctx: TurnContext) -> AsyncIterator[dict]:
    """プランがまだ無いときの「外して」に、外した・外しますと言わず、先に日付を聞く（問いのカードはそのまま残す）。"""
    reply = edit_unchanged_replies.removal_without_plan(ctx.turn, get_planning_data(ctx.settings))
    if reply is not None:
        for event in _edit_log(None, "removal_without_plan"):
            yield event
        yield sse_event("token", TokenEvent(text=reply))
        yield done_event()


async def undo_last(ctx: TurnContext) -> AsyncIterator[dict]:
    """「さっきの変更を取り消して」「1つ前に戻して」「undo」は、/plan の undo と同じ操作を実行する（実行と保存は router の undo_request。
    取り消すものが無ければそう言う。名前のない「戻して」で外した体験を戻す頼みとも取れるときは、どちらかを聞く）。"""
    turn, data = ctx.turn, get_planning_data(ctx.settings)
    shown = turn.plan_payload
    # 条件を変えて組めなくなった（no_plan）あとの「取り消して」も、1つ前のプランへ戻す（言葉で戻せず、画面のボタンだけが戻す手段だった）
    kind = undo_request(
        turn.user_text,
        shown.model_copy(update={"status": "ok"}) if shown is not None and shown.status == "no_plan" else shown,
        data,
    )
    fields = (
        revert_fields(turn.user_text)
        if kind is None and shown is not None and shown.status in ("ok", "no_plan")
        else ()
    )
    if (
        fields
    ):  # 「日付を元に戻して」：直前の変更がその値の変更なら取り消す（そうでなければ router が、戻す先が無いと言う）
        kind = "undo"
    if kind is None or shown is None:
        return
    if kind == "ask":
        left = [d.id for d in shown.plan_state.dismissed if d.id in data.activities and not d.automatic]
        reply = t("undo.ask", turn.lang, name=data.activities[left[-1]].name(turn.lang))
    elif not shown.can_undo:
        reply = t("undo.none", turn.lang)
    else:
        yield {"event": "undo_request", "data": {"fields": list(fields)}}
        yield done_event()
        return
    for event in _edit_log(None, f"undo_{kind}"):
        yield event
    yield sse_event("token", TokenEvent(text=reply))
    yield done_event()


async def answer_revert(ctx: TurnContext) -> AsyncIterator[dict]:
    """「最初の案に戻して」に、案をまるごと戻す操作は無いと言い、戻したい体験・時刻を聞く。"""
    payload = edit_unchanged_replies.revert_reply(ctx.turn)
    if payload is not None:
        for event in _answer(payload, ctx.turn, "revert_unsupported"):
            yield event


async def confirm_removal(ctx: TurnContext) -> AsyncIterator[dict]:
    """「温泉はいらないかな？」のような質問の形の「外す」に、「◯◯を外しますか？」と確認する。"""
    turn = ctx.turn
    if not consulting_removal(turn.user_text):
        return
    shown = turn.latest or turn.plan_payload
    placed = {s.activity_id for s in shown.slots} if shown else set()
    # 文から操作が読めて実行される直しは、確認せず直す（プランに無い体験を外す操作は、直しではなく「入っていません」と言う）
    if edit_requested(turn) and any(
        not (o.op == "remove" and o.target and o.target not in placed)
        for o in edit_read.ops_from_text(turn.user_text, turn)
    ):
        return
    payload = edit_unchanged_replies.removal_confirmation(turn, get_planning_data(ctx.settings))
    if payload is not None:
        for event in _answer(payload, turn, "confirm_removal"):
            yield event


async def refuse_lunch_time(ctx: TurnContext) -> AsyncIterator[dict]:
    """「お昼を12時にして」に、お昼の時刻は指定できないと言う（出発を12時にしない）。"""
    turn = ctx.turn
    payload = edit_unchanged_replies.lunch_time_unsupported(turn)
    if payload is not None:
        for event in _answer(payload, turn, "lunch_time_unsupported"):
            yield event


async def decline_overnight(ctx: TurnContext) -> AsyncIterator[dict]:
    """「2泊3日にしたい」に、日帰りだけだと言う（日付の聞き返しや体験の頼みにしない）。"""
    turn = ctx.turn
    payload = edit_unchanged_replies.overnight_declined(turn)
    if payload is not None:
        for event in _answer(payload, turn, "overnight_declined"):
            yield event


async def apply_lunch_place(ctx: TurnContext) -> AsyncIterator[dict]:
    """「お昼は道の駅でとりたいな」を、お昼の場所の指定として直す（地元の味の好みにしない）。"""
    turn, data = ctx.turn, get_planning_data(ctx.settings)
    if not edit_unchanged_replies.wants_lunch_place(turn, data):
        return
    if turn.weather is None:
        turn.weather = await jma_client.fetch_weather_context(settings=ctx.settings)
    payload = edit_unchanged_replies.lunch_place_reply(turn, data, ctx.settings)
    if payload is not None:
        for event in _answer(payload, turn, "lunch_place"):
            yield event


async def leave_as_is(ctx: TurnContext) -> AsyncIterator[dict]:
    """「温泉は外さなくていいよ」に、そのままにすると返す（LLM に任せると、外す案を勧めた）。"""
    turn = ctx.turn
    payload = edit_unchanged_replies.keep_as_is(turn, get_planning_data(ctx.settings))
    if payload is not None:
        for event in _answer(payload, turn, "keep_as_is"):
            yield event


async def ask_what_to_change(ctx: TurnContext) -> AsyncIterator[dict]:
    """「別のものにして」「入れ替えたいんだけど」「いい感じにして」に、どれを替えるか・どこを変えたいかを聞く（「反映します」と言って何もしない返答にしない）。"""
    turn = ctx.turn
    if (
        not turn.prev_assistant
    ):  # 履歴を読む前の段なので、直前の返答を自分で取る（「別のものにして」の対象を、直前の話題から決める）
        turn.prev_assistant = next(iter(reversed(assistant_texts(ctx.messages))), "")
    kind = edit_unchanged_replies.unaimed_kind(turn)
    if kind is None:
        return
    if kind in ("ask", "offer") and turn.weather is None:  # 替え先の候補を確かめるときだけ天気が要る
        turn.weather = await jma_client.fetch_weather_context(settings=ctx.settings)
    payload = edit_unchanged_replies.unaimed_reply(turn, get_planning_data(ctx.settings))
    if payload is not None:
        for event in _answer(payload, turn, "ask_what_to_change"):
            yield event
