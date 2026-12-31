"""/plan（apply_plan_action）と元に戻す。

合成した最新状態に操作（チップ・条件の変更・編集・undo）を適用して組み直し、snapshot（trigger="plan"／"undo"）と
会話に残す 1 行（plan_note）・返信を書く。LLM・天気を待つ組み立てを先に済ませ、保存は最後に 1 つのトランザクションで行う。
Web フレームワークは知らない。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date as Date
from datetime import datetime
from time import monotonic
from typing import Any

from app.catalog.activity_store import PlanningData, get_planning_data
from app.core.settings import Settings, get_settings
from app.crud.repos import PLAN_NOTE_KIND, Repos, SnapshotRow, UserRow
from app.schemas.coordinates import LatLon
from app.schemas.plan import ConditionItem, Highlight, PlanAction, PlanPayload, PlanState, PlanTraceRow
from app.usecases.answers.highlights import compute_highlights
from app.usecases.answers.thought import plan_thought
from app.usecases.backends.chat_limit import ChatBusy, get_chat_limiter, user_state_lock
from app.usecases.backends.llm_profile import message_meta
from app.usecases.dialogue.question_writer import write_question
from app.usecases.i18n import t
from app.usecases.planning.apply.preferences import ActionError
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.origin import device_origin, remember_origin
from app.usecases.planning.core.out_of_area import outside_origin, rejected_plan
from app.usecases.planning.core.peak import append_answer
from app.usecases.planning.core.progress import capture_actions, recorded_keys, stage
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn
from app.usecases.planning.read.date_proposals import carry_period
from app.usecases.planning.read.edit_request import PlanEditOp, PlanEditResult
from app.usecases.planning.run.engine import (
    build_plan,
    day_is_over,
    infer_cross_area,
    needs_date,
    rebuild_for_direction,
)
from app.usecases.planning.run.pending_answers import pending_intake_action
from app.usecases.planning.run.plan_edit import run_edit, run_plan_edit
from app.usecases.planning.write.answer_text import pending_question_text
from app.usecases.planning.write.condition_text import SHEET_KEYS, condition_reply_text, condition_request_text
from app.usecases.planning.write.experience import more_payload
from app.usecases.planning.write.intake_cards import first_premise
from app.usecases.planning.write.render_assumptions import TIME_NOW_CHIP
from app.usecases.records.conversations import get_own_conversation
from app.usecases.records.snapshot_store import (
    UNDO_TRIGGER,
    current_plan_index,
    current_state,
    latest_payload,
    previous_state,
    save_snapshot,
)
from app.usecases.records.state_merge import merge_state
from app.usecases.records.turn_prep import (
    TurnPrep,
    last_thought,
    persist_pending_question,
    previous_activities,
    record_plan,
    thought_meta,
)
from app.usecases.records.user_preferences import get_preferences, preferences_of
from app.usecases.records.visit_date import in_range, reset_unusable, today_jst

logger = logging.getLogger(__name__)


def plan_note_text(change_note: str | None, lang: str = "ja") -> str | None:
    """/plan 成功時に会話へ残す1行。変化の文が None・空白だけなら残さない（None）。フロントの表示と同じ文面。

    lang は書く時の利用者の言語（保存した文は後で言語を切り替えても変わらない）。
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


def plan_action_trace(
    payload: PlanPayload,
    previous: PlanPayload | None,
    action: PlanAction | None,
    answered: bool,
    *,
    now: datetime | None = None,
) -> list[PlanTraceRow]:
    """エンジンの分岐に合わせる。体験の選択では候補を採点し直さない。

    build_plan は呼ぶたびに天気を取る。日付つきの payload は PlanContext（季節・日の出入りの窓）も作る。
    聞き取りは Evaluator・組み立ての前に返る。
    """
    keys = ["read"] if answered else []
    if payload.status == "need_experience" and payload.question and payload.question.options:
        keys.append("experience")
    if payload.date is not None and not (payload.question and payload.question.key == "values"):
        keys.append("weather")
    # 完了済みのプランも、変更前後の比較のために組み立ててよい
    compared = (
        previous is not None
        and previous.status == "ok"
        and action is not None
        and action.kind != "undo"
        and not (action.kind == "chip" and (action.chip_id or "").startswith("time:"))
    )
    if compared and now is not None and previous is not None:
        from app.catalog.activity_store import get_planning_data

        before = previous.plan_state
        local_now = now.astimezone(JST)
        compared = (
            not needs_date(before, local_now.date())
            and not day_is_over(before, local_now, get_planning_data())
            and (not before.intake or before.weather_sig is not None)
        )
    if payload.status == "ok" or compared:
        keys.append("availability")
    if payload.status == "ok":
        # お昼への移動も含め、組み立てが記録した0分の移動も数える。
        if (
            payload.departure is not None
            or sum(s.kind == "activity" for s in payload.slots) >= 2
            or any(s.travel_minutes is not None for s in payload.slots)
        ):
            keys.append("travel")
        if any(s.kind == "lunch" for s in payload.slots):
            keys.append("lunch")
    if payload.status in ("need_date", "need_time", "need_question"):
        keys.append("next_question")
    if payload.status == "ok":
        keys.append("plan")
    keys.append("compose")
    return [PlanTraceRow(key=key) for key in keys]


def _plan_highlight_meta(text: str, payload: PlanPayload, lang: str) -> dict:
    highlights = []
    try:
        highlights = compute_highlights(text, "", lang=lang, plan_mode=True, plan_payload=payload)
    except Exception:
        logger.exception("highlights: computation failed")
    logger.info("highlights: %d", len(highlights))
    return {"highlights": highlights, "highlight_count": len(highlights)}


async def _add_plan_reply(
    repos: Repos,
    conv_id: int,
    text: str,
    payload: PlanPayload,
    lang: str,
    *,
    trace: list[PlanTraceRow] | None = None,
    thought: str | None = None,
    elapsed_ms: int | None = None,
) -> dict:
    """assistant の plan_reply 行を書き、その highlights のメタ（highlights・highlight_count）を返す。

    trace を渡したときだけ trace と考えの要約・時間を meta に付ける（渡さない行は今までと同じ形）。
    """
    highlight_meta = _plan_highlight_meta(text, payload, lang)
    meta = {**message_meta(), **highlight_meta, "plan_payload": payload.model_dump(mode="json"), "kind": "plan_reply"}
    if trace is not None:
        meta.update({"trace": [r.model_dump() for r in trace], **thought_meta(thought, elapsed_ms)})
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


async def _plan_for_action(
    repos: Repos,
    user_id: int,
    conv_id: int,
    state: PlanState,
    action: PlanAction | None,
    answer: str | None,
    previous_payload: PlanPayload | None,
    start_plan: bool,
    now: datetime,
    settings: Settings | None,
    lang: str,
    data: PlanningData,
) -> PlanPayload:
    """操作に応じて payload を作る。範囲外の出発点・道順の組み直し・体験の追加候補・編集・通常の組み立ての順に判定する。"""
    outside = next(
        (place for value in _origin_values(action) if (place := outside_origin(str(value), data, bare=True))), None
    )
    if outside and previous_payload and previous_payload.status == "ok":
        return rejected_plan(previous_payload, outside, lang)
    if action is not None and _chip_id_starts(action, "direction:") and previous_payload:
        return await _rebuild_direction(state, action, previous_payload, now, settings, lang, data)
    if (
        action
        and action.kind == "chip"
        and action.chip_id == "experience_more"
        and previous_payload
        and previous_payload.status == "need_experience"
        and previous_payload.question
    ):
        return await _more_experience(state, previous_payload, now, settings, lang, data)
    if action is not None and _is_edit_action(action) and previous_payload:
        return await _edited_plan(repos, user_id, conv_id, state, action, answer, previous_payload, now, settings, lang)
    payload = await build_plan(
        state, None if start_plan else action, now=now.astimezone(JST), settings=settings, lang=lang
    )
    payload = await write_question(
        payload,
        settings or get_settings(),
        lang,
        lambda st: build_plan(st, None, now=now.astimezone(JST), settings=settings, lang=lang),
    )
    payload.first_ok = payload.status == "ok" and (previous_payload is None or previous_payload.status != "ok")
    return payload


async def _rebuild_direction(
    state: PlanState,
    action: PlanAction,
    previous_payload: PlanPayload,
    now: datetime,
    settings: Settings | None,
    lang: str,
    data: PlanningData,
) -> PlanPayload:
    """道順の向き（direction:…）を変えて、前のプランを組み直す。"""
    from app.clients.jma_client import fetch_weather_context

    weather = await fetch_weather_context(settings=settings or get_settings())
    base = previous_payload.model_copy(deep=True)
    base.plan_state = state
    payload = rebuild_for_direction(
        base, (action.chip_id or "")[len("direction:") :], now.astimezone(JST), weather, data, lang
    )
    payload.first_ok = False
    return payload


async def _more_experience(
    state: PlanState,
    previous_payload: PlanPayload,
    now: datetime,
    settings: Settings | None,
    lang: str,
    data: PlanningData,
) -> PlanPayload:
    """体験の問いで「もっと見る」（experience_more）：候補を足した問いを返す。"""
    from app.clients.jma_client import fetch_weather_context

    weather = await fetch_weather_context(settings=settings or get_settings())
    base = previous_payload.model_copy(deep=True)
    base.plan_state = state
    payload = more_payload(base, now.astimezone(JST), weather, data, lang)
    payload.first_ok = False
    return payload


async def _edited_plan(
    repos: Repos,
    user_id: int,
    conv_id: int,
    state: PlanState,
    action: PlanAction,
    answer: str | None,
    previous_payload: PlanPayload,
    now: datetime,
    settings: Settings | None,
    lang: str,
) -> PlanPayload:
    """編集の操作：edit は run_edit で前のプランを直し、「編集」の質問の見送りは前のプランのまま。option_chosen を1件書く。"""
    from app.catalog.activity_store import get_planning_data
    from app.clients.jma_client import fetch_weather_context

    if action.kind == "edit":
        try:
            # str 以外は下の TypeError で ActionError にする
            spec = EditSpec.loads(action.value)  # pyright: ignore[reportArgumentType]
        except (ValueError, KeyError, TypeError) as exc:
            raise ActionError("invalid edit") from exc
        weather = await fetch_weather_context(settings=settings or get_settings())
        if spec.op == "remove" and spec.target:
            # 外すボタンは、文の「外して」と同じ経路で外す（外した空きに、頼んでいない体験を足さない）
            turn = PlanTurn(
                plan_payload=previous_payload, plan_state=state, now=now.astimezone(JST), weather=weather, lang=lang
            )
            run_plan_edit([PlanEditOp(op="remove", target=spec.target)], turn)
            assert turn.edit is not None
            payload = turn.edit.payload
        else:
            payload = run_edit(
                spec, state, previous_payload, now.astimezone(JST), weather, get_planning_data(settings), lang
            ).payload
    else:
        payload = previous_payload.model_copy(deep=True)
        payload.question = None
        payload.change_note = "OK, keeping the plan as it is." if lang == "en" else "では、このままにします。"
    payload.first_ok = False
    await repos.add_event(
        user_id, conv_id, "option_chosen", {"label": answer, "spec": action.value if action.kind == "edit" else None}
    )
    return payload


class UndoUnavailable(ActionError):
    """前の案を組み直したら空・聞き返しになる（天気や日付の都合）。取り消さず、今のプランのままにする。"""


class UndoFieldUnchanged(ActionError):
    """値を指した取り消し（「日付を元に戻して」）で、直前の変更がその値の変更ではなかった。"""


def _condition_value(state: PlanState, field: str):
    c = state.conditions
    if field == "origin":
        return state.origin.model_dump() if state.origin else None
    return getattr(c, field).value


@dataclass
class _Built:
    """保存の前に組み上げたもの（LLM・天気を待つ処理はここまで）。action は「今から」などで置き換えた後のもの。"""

    payload: PlanPayload
    trigger: str
    action: PlanAction | None
    undo_of: int | None = None
    answer_via: str | None = None
    premise: str = ""


async def _build_undo(
    repos: Repos,
    user_id: int,
    conversation_id: int,
    action: PlanAction,
    now: datetime,
    settings: Settings | None,
    lang: str,
) -> _Built:
    """元に戻す：1つ前のプランの state を undo 操作で組み直す。天気が変わっていればそれも1行に足す。"""
    latest = await repos.latest_snapshot(conversation_id)
    prev = await previous_state(repos, conversation_id)
    if latest is None or prev is None:
        raise ActionError(t("err.nothing_to_undo", lang))
    prev_state, _ = prev
    if "interests" not in prev_state:  # 会話の項目だけの古い行：嗜好は今のものを使う（消さない）
        restored = merge_state(prev_state, await get_preferences(repos, user_id) or None)
    else:
        restored = PlanState.model_validate(prev_state)
    reset_unusable(restored)  # 履歴に扱えない訪問日があっても落ちない
    target = await repos.get_snapshot(prev[1])
    infer_cross_area(restored, target.payload if target else None, get_planning_data(settings))
    # 直しで決まった行程は、その段の状態から組み直すと別の組になる（日付・出発の直しのあとの自動補充など）。
    # 戻す先で見せた体験を保って組み直し、変更前と同じ行程に戻す（新しい時間・天気に入らない分は外れる）
    kept = (
        [s["activity_id"] for s in (target.payload.get("slots") or []) if isinstance(s, dict) and s.get("activity_id")]
        if target
        else []
    )
    if kept and restored.conditions.visit_date.value is not None:
        restored.day.keep_only = list(dict.fromkeys(kept))
    current, _ = await current_state(repos, user_id, conversation_id)
    restored.asked = list(dict.fromkeys([*(current.asked if current else []), *restored.asked]))
    payload = await build_plan(restored, action, now=now.astimezone(JST), settings=settings, lang=lang)
    if (
        payload.status != "ok" or not payload.slots
    ):  # 前の案を組み直せなかった（空のプランに置き換えない。今のプランのまま）
        raise UndoUnavailable(t("err.undo_unavailable", lang))
    if target is not None:
        stored = PlanPayload.model_validate(target.payload)
        if [(x.activity_id, x.start) for x in stored.slots if x.activity_id] != [
            (x.activity_id, x.start) for x in payload.slots if x.activity_id
        ]:
            # 状態から組み直しても、直しで決まった行程（お昼を外して時間を詰めない、など）にならない。見せた行程そのものに戻す
            stored.plan_state = payload.plan_state
            stored.edit_result, stored.question, stored.first_ok = None, None, False
            payload = stored
    note = t("change.undo_proposal", lang, no=target.proposal_no if target else 1)
    if restored.weather_sig is not None and payload.plan_state.weather_sig != restored.weather_sig:
        note = f"{note}{t('sep.sentence', lang)}{t('note.weather_updated', lang)}"
    payload.change_note = note
    return _Built(payload, UNDO_TRIGGER, action, undo_of=latest.id)


async def undo_in_chat(
    repos: Repos, prep: TurnPrep, now: datetime, settings: Settings | None, fields: tuple[str, ...] = ()
) -> tuple[PlanPayload, str, SnapshotRow] | None:
    """チャットの「さっきの変更を取り消して」：/plan の undo と同じ組み直しと保存（trigger="undo"）。戻せなければ None。
    返すのは（戻したプラン・返す文＝何を取り消してどこへ戻したか・保存した行）。"""
    conv, lang = prep.conversation, prep.lang
    async with user_state_lock(conv.user_id):
        # 取り消すのは、今のプランを作った変更（取り消しの直後なら、その取り消しが戻した先の変更）。取り消し自身の文ではない
        rows = await repos.list_snapshots(conv.id)
        current = current_plan_index(rows)
        latest = rows[current] if current is not None else None
        if rows and rows[-1].trigger != UNDO_TRIGGER and (rows[-1].payload or {}).get("status") == "no_plan":
            latest = rows[
                -1
            ]  # 条件で組めなくなった直後は、その変更（ペット同伴など）を取り消す。その前のプランの変更の名で答えない
        if fields and latest is not None:  # 値を指した取り消しは、直前の変更がその値を変えたときだけ
            before = await previous_state(repos, conv.id)
            now_state = PlanState.model_validate(rows[-1].payload.get("plan_state") or rows[-1].state)
            if before is not None:
                was = PlanState.model_validate(before[0])
                if all(_condition_value(was, f) == _condition_value(now_state, f) for f in fields):
                    raise UndoFieldUnchanged(
                        t("undo.field_unchanged", lang, field="・".join(t(f"undo.field.{f}", lang) for f in fields))
                    )
        try:
            built = await _build_undo(repos, conv.user_id, conv.id, PlanAction(kind="undo"), now, settings, lang)
        except UndoUnavailable:
            raise
        except ActionError:
            return None
        snap = await record_plan(repos, prep, built.payload, UNDO_TRIGGER, undo_of=built.undo_of, action=built.action)
    undone = (
        re.split(r"。|(?<=\.)\s", ((latest.payload.get("change_note") or "") if latest else "").strip())[0]
        .strip()
        .rstrip(".")
    )
    undone = re.sub(
        r"\s*[（(][^（）()]*(?:プランは変わりませんでした|plan did not change)[^（）()]*[）)]$", "", undone
    )  # 「…にしました（プランは変わりませんでした）」の括弧が、返事の括弧の中で二重にならないように
    back = built.payload.change_note or ""
    back = (
        back if not back or back.endswith(("。", ".", "！", "？", "!", "?")) else back + ("." if lang == "en" else "。")
    )  # 「案1に戻しました」の句点（返事の終わりが切れて見えた）
    return built.payload, t("undo.done" if undone else "undo.done_plain", lang, note=undone, back=back), snap


def _now_chip(action: PlanAction, now: datetime) -> PlanAction:
    """「今から」（TIME_NOW_CHIP）を今の時刻（JST）の time:<分> に置き換える。

    計画エンジンは純粋なので、時刻を知るここで直す。問いの文（「今（12時40分ごろ）」）・プランの出発と同じく
    10分単位に切り上げる（返答が「12時34分から」と食い違うのを防ぐ）。
    """
    j = now.astimezone(JST)
    m = j.hour * 60 + j.minute + (1 if j.second or j.microsecond else 0)
    return action.model_copy(update={"chip_id": f"time:{min(-(-m // 10) * 10, 24 * 60 - 10)}"})


async def _initial_state(
    repos: Repos,
    user: UserRow,
    conv_id: int,
    previous_payload: PlanPayload | None,
    action: PlanAction | None,
    start_plan: bool,
    answer: str | None,
    here: LatLon | None,
    settings: Settings | None,
    lang: str,
    data: PlanningData,
) -> PlanState:
    """操作を適用する前の状態：合成した最新状態に、最初の質問の目印・出発点・地域を入れる。"""
    state, _ = await current_state(repos, user.id, conv_id)
    # set_conditions も1回で組み直し、成功後だけ保存する。
    state = state or PlanState()
    if previous_payload is None and (settings or get_settings()).intake_questions:
        state.intake = True
        state.previous_activities = await previous_activities(repos, user.id, conv_id)
        if (settings or get_settings()).intake_agent_questions and "agentq" not in state.asked:
            state.asked.append("agentq")
        if (settings or get_settings()).intake_voi and "voi" not in state.asked:
            state.asked.append("voi")  # 聞き取りの済んだ印（intake_done と同じ）
    device_origin(state, here, lang)
    if start_plan and action and action.areas:
        if any(area not in data.areas for area in action.areas):
            raise ActionError("invalid areas")
        state.conditions.areas.value = list(dict.fromkeys(action.areas))
        state.conditions.areas.status = "confirmed"
    if state.origin is None or state.origin.status == "device":
        remember_origin(state, [r.content for r in await repos.list_messages(conv_id) if r.role == "user"], data, lang)
    remember_origin(state, [answer or ""], data, lang)
    return state


_EMPTY_STATUSES = ("no_plan", "day_over", "need_date", "need_time", "need_question")
_RESET_KEYS = ("youngest", "has_75plus", "pets", "wheelchair")


async def _keep_shown_plan(
    state: PlanState,
    payload: PlanPayload,
    previous: PlanPayload | None,
    action: PlanAction | None,
    start_plan: bool,
    now: datetime,
    settings: Settings | None,
    lang: str,
    data: PlanningData,
) -> PlanPayload | None:
    """表示中のプランがあるのに、操作の結果が空（組めない・時間切れ・日付の聞き返し）になったときは、プランを残して理由と問いを返す。
    チャットの条件変更（plan_build_stages）と同じ決まり：日付・人数・同行者・除いた地域を変えた組めない結果だけは、そのまま置き換える。
    返す payload の plan_state は表示中のプランのもの（変えられなかった条件は残さない）。保つ必要が無ければ None。"""
    from app.usecases.planning.core.plan_view import activities
    from app.usecases.planning.run.edit_unchanged_replies import keep_shown_and_ask
    from app.usecases.planning.run.plan_edit import guard_rebuild

    if (
        action is None
        or start_plan
        or previous is None
        or previous.status != "ok"
        or not previous.slots
        or previous.plan_state.conditions.visit_date.value
        is None  # 保存した日付が使えない（未定へ戻した）プランは残さない
        or action.kind == UNDO_TRIGGER
        or (payload.slots and activities(payload))
    ):
        return None
    if (
        payload.status == "need_time"
    ):  # 出発時刻の聞き返しでプランを消さない（チャットは、日付を変えても聞き返さず既定の出発で組む）
        keep = payload.plan_state.model_copy(deep=True)
        keep.prompted_time = True
        payload = await build_plan(keep, None, now=now.astimezone(JST), settings=settings, lang=lang)
        if payload.status == "ok" and payload.slots:
            payload.first_ok = False
            return payload
    if payload.status not in _EMPTY_STATUSES and not (payload.status == "ok" and not activities(payload)):
        return None
    turn = PlanTurn(plan_payload=previous, plan_state=payload.plan_state, now=now.astimezone(JST), lang=lang)
    if payload.status in ("day_over", "need_date", "need_time", "need_question"):
        kept = keep_shown_and_ask(turn, previous, payload)
        guarded_kept = False
    else:
        guarded_kept = True
        before, after = previous.plan_state, payload.plan_state
        reset = (
            before.conditions.visit_date.value != after.conditions.visit_date.value
            or before.conditions.party_size.value != after.conditions.party_size.value
            or any(getattr(before.conditions, key).value != getattr(after.conditions, key).value for key in _RESET_KEYS)
            or before.excluded_areas != after.excluded_areas
        )
        if reset:
            return None
        from app.clients.jma_client import fetch_weather_context

        weather = await fetch_weather_context(settings=settings or get_settings())
        keys = {action.key} if action.kind == "set_condition" else {i.key for i in action.items or []}
        timed = bool(keys & {"start_time", "end_time"}) or _chip_id_starts(action, "time:")
        guarded = guard_rebuild(previous, payload, after, now.astimezone(JST), weather, data, lang, timed=timed)
        if guarded is None:
            return None
        kept = guarded.payload
    kept.first_ok = False
    if (
        not guarded_kept
    ):  # 問いだけ返す経路（日付・時間切れ）の文には、プランを残したと添える。代案を探す経路の文はもう言っている
        note = (kept.change_note or "").strip()
        end = "." if lang == "en" else "。"
        note = note if note.endswith(("。", ".", "？", "?", "！", "!")) or not note else note + end
        kept.change_note = f"{note}{' ' if lang == 'en' else ''}{t('edit.plan_stays', lang)}"
    if (
        kept.edit_result is None or guarded_kept
    ):  # 理由と問いを返しただけで、プランは変えていない記録（前の変更の記録を引きずらない）
        kept.edit_result = PlanEditResult(
            status="offered" if kept.question else "refused", reply=kept.change_note or "", changed=False
        ).model_dump()
    return kept


async def _build_new_plan(
    repos: Repos,
    user: UserRow,
    conv_id: int,
    action: PlanAction | None,
    answer: str | None,
    previous_payload: PlanPayload | None,
    start_plan: bool,
    here: LatLon | None,
    now: datetime,
    settings: Settings | None,
    lang: str,
) -> _Built:
    """操作（または回答）から新しいプランを組む。保存はしない。"""
    from app.catalog.activity_store import get_planning_data

    if action is not None and action.kind == "chip" and action.chip_id == TIME_NOW_CHIP:
        action = _now_chip(action, now)
    data = get_planning_data(settings)
    state = await _initial_state(
        repos, user, conv_id, previous_payload, action, start_plan, answer, here, settings, lang, data
    )
    text_shortcut = False
    if action is None and answer and previous_payload:
        action = pending_intake_action(previous_payload, answer, lang, now.astimezone(JST).date())
        text_shortcut = action is not None
    payload = await _plan_for_action(
        repos, user.id, conv_id, state, action, answer, previous_payload, start_plan, now, settings, lang, data
    )
    payload = (
        await _keep_shown_plan(state, payload, previous_payload, action, start_plan, now, settings, lang, data)
        or payload
    )
    prev = await repos.latest_snapshot(conv_id)
    if prev is not None and prev.payload.get("status") in ("need_experience", "need_question"):
        prior = PlanPayload.model_validate(prev.payload)
        if payload.status == "need_experience" and (prior.question and prior.question.key == "values"):
            payload.notes, payload.date_chips = list(prior.notes), list(prior.date_chips)
        else:
            carry_period(prior, payload, lang)
    premise = first_premise(
        payload, previous_payload.plan_state if previous_payload else PlanState(), get_planning_data(settings), lang
    )
    return _Built(
        payload, "plan", action, answer_via="text" if text_shortcut else "tap" if answer else None, premise=premise
    )


@dataclass
class _Turn:
    """1 回の /plan の入力と、保存の前に決まったこと（保存の段 _write_turn が使う）。"""

    user: UserRow
    conv_id: int
    built: _Built
    previous_payload: PlanPayload | None
    answer: str | None
    start_plan: bool
    now: datetime
    settings: Settings | None
    lang: str
    avoid: str | None
    started: float

    @property
    def payload(self) -> PlanPayload:
        return self.built.payload

    @property
    def action(self) -> PlanAction | None:
        return self.built.action


def _request_message(turn: _Turn, data: PlanningData) -> tuple[str | None, Sequence[ConditionItem | PlanAction]]:
    """条件の変更（set_conditions など）を、依頼として会話に残す文と、その項目。地図・現在地の変更も残す。"""
    action, previous_payload = turn.action, turn.previous_payload
    if (
        not turn.answer
        and previous_payload is not None
        and action
        and (
            action.kind == "set_conditions"
            or (
                action.kind == "set_condition"
                and action.key in SHEET_KEYS
                and (
                    action.key not in {"origin", "destination", "destination_same", "return_trip"}
                    or previous_payload.status == "ok"
                )
            )
        )
    ):
        items = (action.items or []) if action.kind == "set_conditions" else [action]
        return condition_request_text(
            items, previous_payload.plan_state, data, turn.lang, turn.payload.plan_state
        ), items
    return None, []


async def _write_user_row(tx: Repos, turn: _Turn, request_message: str | None, note: str | None) -> None:
    """会話に残す user 側の 1 行：条件変更の依頼、または「（プランを更新しました：…）」の行。"""
    conv_id, answer, payload, previous_payload, lang = (
        turn.conv_id,
        turn.answer,
        turn.payload,
        turn.previous_payload,
        turn.lang,
    )
    if request_message:
        await tx.add_message(
            conv_id, "user", request_message, {"kind": PLAN_NOTE_KIND, "answer": request_message, "request": True}
        )
    elif not turn.start_plan and (note is not None or answer):
        meta: dict[str, Any] = {"kind": PLAN_NOTE_KIND}
        if payload.status == "ok":
            meta["plan_payload"] = payload.model_dump(mode="json")
        if answer:
            meta["answer"] = answer
        natural_answer = bool(
            answer
            and previous_payload
            and (
                previous_payload.status in ("need_date", "need_time")
                or (previous_payload.question and any(o.answer == answer for o in previous_payload.question.options))
            )
        )
        if answer and (answer.endswith(("です", "ます", "ください", "。", ".", "?", "？"))):
            natural_answer = True
        content = (
            t("note.answer_text", lang, answer=answer)
            if natural_answer
            else note
            if note is not None
            else t("note.answered", lang, answer=answer)
        )
        await tx.add_message(conv_id, "user", content, meta)


async def _write_replies(
    tx: Repos,
    turn: _Turn,
    data: PlanningData,
    request_message: str | None,
    items: Sequence[ConditionItem | PlanAction],
    premise: str,
    trace: list[PlanTraceRow],
    thought: str | None,
    elapsed_ms: int,
) -> tuple[str | None, dict]:
    """assistant 側の返信（プランの説明・編集の返事・条件変更の結果・ピークの補足）を書く。(返信の文, highlights の meta)。"""
    conv_id, answer, payload, previous_payload, lang, action = (
        turn.conv_id,
        turn.answer,
        turn.payload,
        turn.previous_payload,
        turn.lang,
        turn.action,
    )
    reply_message = None
    reply_highlight_meta = {"highlights": []}

    def with_peak(text: str | None) -> str:
        return append_answer(text or "", payload, previous_payload, data, lang)

    async def add_reply(text: str, *, with_trace: bool = True) -> dict:
        kwargs = {"trace": trace, "thought": thought, "elapsed_ms": elapsed_ms} if with_trace else {}
        return await _add_plan_reply(tx, conv_id, text, payload, lang, **kwargs)

    if (
        not request_message
        and (answer or premise)
        and (payload.status == "ok" or premise)
        and (previous_payload is None or previous_payload.status != "ok")
    ):
        from app.usecases.planning.write.answer_text import plan_answer_text
        from app.usecases.planning.write.intake_cards import values_ack

        reply_message = plan_answer_text(payload, lang=lang, first_ok=True, previous=previous_payload)
        ack = values_ack(
            previous_payload.plan_state if previous_payload else PlanState(), payload.plan_state, data, lang
        )
        if ack:
            reply_message = ack + (" " if lang == "en" else "") + reply_message
        if premise:
            reply_message = premise + (" " if lang == "en" else "") + reply_message
        reply_message = with_peak(reply_message)
        reply_highlight_meta = await add_reply(reply_message)
    if _is_edit_action(action):
        reply_message = payload.change_note
        if reply_message:
            reply_message = with_peak(reply_message)
            reply_highlight_meta = await add_reply(reply_message)
    kept = bool(
        payload.edit_result and payload.edit_result.get("changed") is False
    )  # 組めない条件でプランを残した：理由の文をそのまま返す
    if request_message and kept and payload.change_note:
        reply_message = with_peak(payload.change_note)
        reply_highlight_meta = await add_reply(reply_message)
    elif request_message and payload.status in ("ok", "no_plan"):
        reply_message = (
            condition_reply_text(payload, previous_payload, lang, request_message, [i.key for i in items])
            if payload.status == "ok"
            else payload.notes[0]
            if payload.notes
            else t("req.updated", lang)
        )
        reply_message = with_peak(reply_message)
        reply_highlight_meta = await add_reply(reply_message)
    if reply_message is None and with_peak(""):
        reply_message = with_peak("")
        reply_highlight_meta = await add_reply(reply_message, with_trace=False)
    return reply_message, reply_highlight_meta


async def _write_turn(tx: Repos, turn: _Turn, snap: SnapshotRow) -> PlanActionResult:
    """snapshot を書いた後の、会話への書き込み（user 側の 1 行・返信・保留中の問い・touch）。

    LLM・天気は待たない（DB と純粋な計算だけ）。呼び出し側が snapshot と一緒に 1 つのトランザクションに入れる。
    """
    from app.catalog.activity_store import get_planning_data

    data = get_planning_data(turn.settings)
    conv_id, lang, payload, previous_payload = turn.conv_id, turn.lang, turn.payload, turn.previous_payload
    request_message, items = _request_message(turn, data)
    note = plan_note_text(payload.change_note, lang)
    answer = turn.answer.strip() if turn.answer else None
    turn.answer = answer
    question_message = (
        await persist_pending_question(tx, conv_id, previous_payload, lang) if answer and previous_payload else None
    )
    if answer and previous_payload and question_message is None:
        question_message = pending_question_text(previous_payload, lang)
    stage("compose")
    trace = [PlanTraceRow(key=key) for key in (recorded_keys() or [])]
    thought = plan_thought(
        payload, previous_payload, trace, data, lang, avoid=turn.avoid, user_text=answer, button=True
    )
    elapsed_ms = max(0, int((monotonic() - turn.started) * 1000))
    await _write_user_row(tx, turn, request_message, note)
    reply_message, reply_highlight_meta = await _write_replies(
        tx, turn, data, request_message, items, turn.built.premise, trace, thought, elapsed_ms
    )
    if turn.start_plan:
        reply_message = await persist_pending_question(
            tx, conv_id, payload, lang, trace, thought=thought, elapsed_ms=elapsed_ms
        )
        assert turn.action is not None  # start_plan は chip の操作があるときだけ
        await tx.add_event(turn.user.id, conv_id, "start_plan", turn.action.storage_fields())
    if payload.status != "ok" and (answer or request_message):
        await persist_pending_question(tx, conv_id, payload, lang, trace, thought=thought, elapsed_ms=elapsed_ms)
    await tx.touch_conversation(conv_id, turn.now)
    return PlanActionResult(
        payload,
        snap,
        question_message,
        reply_message,
        trace,
        thought,
        elapsed_ms,
        request_message=request_message,
        reply_highlights=[Highlight(**h) for h in reply_highlight_meta["highlights"]],
    )


@capture_actions
async def apply_plan_action(
    repos: Repos,
    user: UserRow,
    conversation_id: int,
    action: PlanAction | None,
    now: datetime,
    settings: Settings | None = None,
    lang: str = "ja",
    answer: str | None = None,
    here: LatLon | None = None,
) -> PlanActionResult:
    """/plan：合成した最新状態に操作を適用して組み直し、snapshot（trigger="plan"）と plan_note を書く。

    他人の会話なら ConversationNotFound。操作が不正なら ActionError（何も保存しない）。
    action.kind == "undo" は1つ前の snapshot の state から組み直し、trigger="undo"・undo_of=戻す前の最新で
    書く。戻せる行が無ければ ActionError（「戻せるプランがありません」。何も保存しない）。
    それ以外で chip_id が「今から」（TIME_NOW_CHIP）なら、今の時刻（JST）の time:<分> に置き換えてから組み直す。

    前半（組み立て）は LLM・天気を待つので保存しない。後半は snapshot・嗜好・会話の行・返信・touch を 1 つの
    トランザクションで書く（途中で失敗したら、どれも残さない）。
    """
    # 同じ利用者の /plan は順番に通す。最新の snapshot と嗜好を読んでから書くまでに別の /plan が割り込むと、
    # 片方の変更が上書きで消える・undo が 2 つ戻らない（嗜好は利用者単位なので、会話をまたぐ場合も）。
    # /chat は生成の間は持たない（数十秒の LLM の応答の間 /plan を止めない。画面は /chat の応答中の /plan を止めている）。
    # /chat も前提を読む準備の間だけ同じ鍵を取る（生成中の確認を通った /plan の保存と、/chat の前提の読みが入れ違わない）。単一プロセス前提
    async with user_state_lock(user.id):
        return await _apply_plan_action(repos, user, conversation_id, action, now, settings, lang, answer, here)


def _check_visit_dates(action: PlanAction | None, now: datetime, lang: str) -> None:
    """visit_date に ISO の日付が来たら、今日から前後 1 年の範囲だけ受ける（範囲の外は ActionError）。"""
    if action is None:
        return
    pairs = (
        [(action.key, action.value)]
        if action.kind == "set_condition"
        else [(i.key, i.value) for i in action.items or []]
    )
    today = today_jst(now)
    for key, value in pairs:
        if key != "visit_date" or not isinstance(value, str):
            continue
        try:
            day = Date.fromisoformat(value)
        except ValueError:
            continue  # 「10月18日」のような言い方は、これまでどおり訪問日の解釈に任せる
        if not in_range(day, today):
            raise ActionError(t("err.date", lang, v=repr(value)))


async def _apply_plan_action(
    repos: Repos,
    user: UserRow,
    conversation_id: int,
    action: PlanAction | None,
    now: datetime,
    settings: Settings | None,
    lang: str,
    answer: str | None,
    here: LatLon | None,
) -> PlanActionResult:
    started = monotonic()
    base_preferences = preferences_of(
        await get_preferences(repos, user.id) or None
    )  # 組み立ての前の嗜好（保存で、この操作が変えた項目だけを最新へ当てる基準）
    start_plan = bool(action and action.kind == "chip" and action.key == "start_plan")
    if start_plan and answer:
        raise ActionError("start_plan does not accept an answer")
    _check_visit_dates(action, now, lang)
    conv = await get_own_conversation(repos, user, conversation_id)
    if get_chat_limiter(0).is_generating(user.id, conv.id):
        raise ChatBusy()  # この会話の /chat が生成中：終わるまで待つ（/chat の保存は、生成の前に読んだ前提のまま入るため）
    previous_payload = await latest_payload(repos, conv.id)
    avoid = await last_thought(repos, conv.id)
    if action is not None and action.kind == UNDO_TRIGGER:
        built = await _build_undo(repos, user.id, conv.id, action, now, settings, lang)
    else:
        built = await _build_new_plan(
            repos, user, conv.id, action, answer, previous_payload, start_plan, here, now, settings, lang
        )
    turn = _Turn(user, conv.id, built, previous_payload, answer, start_plan, now, settings, lang, avoid, started)
    async with repos.transaction() as tx:
        snap = await save_snapshot(
            tx,
            user.id,
            conv.id,
            built.payload,
            built.trigger,
            built.action,
            built.undo_of,
            answer_via=built.answer_via,
            base_preferences=base_preferences,
        )
        return await _write_turn(tx, turn, snap)
