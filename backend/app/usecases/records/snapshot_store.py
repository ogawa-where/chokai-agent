"""snapshot（プランの履歴）の読み書きと、前後の差から作る events。

読む側：最新の payload・会話の今の状態（最新 snapshot の state を土台に嗜好を上書き）・「元に戻す」の行き先（previous_state）。
書く側：save_snapshot が proposal_no・can_undo などを求めて snapshot と嗜好を書き、その差から events を作る。
/chat のターン（turn_prep.record_plan）と /plan・undo（plan_action）が同じ保存を通る。Web フレームワークは知らない。
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import chain
from types import SimpleNamespace
from typing import Any, Protocol

from pydantic import ValidationError

from app.catalog.activity_store import get_planning_data
from app.crud.repos import Repos, SnapshotRow
from app.schemas.plan import Origin, PlanAction, PlanPayload, PlanState
from app.usecases.planning.core.assemble import pace_for
from app.usecases.planning.run.engine import infer_cross_area
from app.usecases.records.event_log import add_event_quietly
from app.usecases.records.state_merge import merge_state, split_state
from app.usecases.records.user_preferences import get_preferences, save_preferences
from app.usecases.records.visit_date import reset_unusable
from app.usecases.text import clip_words

UNDO_TRIGGER = "undo"


logger = logging.getLogger(__name__)


def proposal_heading(change_note: str | None, limit: int = 24) -> str:
    """案の見出し：変更の文の先頭の文。長いときは日本語は読点で、英語は語の切れ目で切る（"…for r" のように語の途中で切らない）。"""
    first = re.split(r"[。\n]|\.\s", change_note or "")[0]
    if len(first) <= limit:
        return first
    cut = first[:limit]
    if not re.search(r"[ぁ-ヿ一-鿿]", first):
        return clip_words(first, limit)
    return cut.rsplit("、", 1)[0] if "、" in cut else cut


async def latest_payload(repos: Repos, conv_id: int) -> PlanPayload | None:
    snap = await repos.latest_snapshot(conv_id)
    if snap is not None:
        try:
            payload = PlanPayload.model_validate(snap.payload)
            reset_unusable(payload.plan_state)  # 扱えない訪問日（保存済み）は未定へ
            return payload
        except ValidationError:
            logger.warning("snapshot %s の payload が今のスキーマで読めない（表示中のプランなしとして進める）", snap.id)
    return None


async def current_state(
    repos: Repos, user_id: int, conversation_id: int
) -> tuple[PlanState | None, SnapshotRow | None]:
    """会話の今の状態：最新 snapshot の state を土台に嗜好を上書きする。

    snapshot も嗜好も無ければ None（プランの要約をプロンプトに足さない、今までの「plan_state 無し」と同じ）。
    """
    snap = await repos.latest_snapshot(conversation_id)
    prefs = await get_preferences(repos, user_id)
    if snap is None and not prefs:
        return None, None
    state = reset_unusable(merge_state(snap.state if snap else None, prefs or None))
    if snap is not None:
        infer_cross_area(
            state, snap.payload, get_planning_data()
        )  # 古い保存状態（印が無い）でも、地域をまたいだ追加を組み直せる
    return state, snap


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


# 「変えていない一巡」の判定に使う項目（出発・日付などの条件・好み・外した体験・一日の形）。
# 履歴・聞いたことの記録・天気の署名のような、読み取りのたびに変わる記録は含めない。
_PLAN_KEYS = (
    "origin",
    "destination",
    "conditions",
    "interests",
    "values",
    "chosen_values",
    "weather_mode",
    "dismissed",
    "pinned",
    "focus",
    "difficulty_cap",
    "excluded_areas",
    "day",
)


def _pending_payload(payload: PlanPayload) -> dict:
    return payload.model_dump(mode="json", include={"status", "slots", "plan_state"})


def _plan_signature(payload: dict) -> tuple[Any, ...]:
    state = payload.get("plan_state") or {}
    slots = [(s.get("activity_id"), s.get("title"), s.get("start"), s.get("end")) for s in payload.get("slots") or []]
    return (slots, *(json.dumps(state.get(k), sort_keys=True, default=str) for k in _PLAN_KEYS))


def _plan_walk(rows: Sequence[_HistoryRow]):
    """rows の「同じプランの行」(same) と「1つ前の行」(before) を求める関数の組。

    undo の行 U は「U.undo_of の1つ前」と同じプラン。プランも条件も変わらなかった一巡（聞き返しだけ・変更なしの返事）は、
    その前のプランと同じ行として数える（取り消しの1手にしない）。
    """
    pos = {r.id: k for k, r in enumerate(rows)}

    @cache
    def same(k: int) -> int | None:  # rows[k] と同じプランの、undo でない行の位置
        while rows[k].trigger == UNDO_TRIGGER:
            undo_of = rows[k].undo_of
            target = pos.get(undo_of) if undo_of is not None else None
            if target is None or target >= k:
                return None
            prev = before(target)
            if prev is None:
                return None
            k = prev
        payload = getattr(rows[k], "payload", {})
        if payload.get("status", "ok") != "ok":
            return same(k - 1) if k > 0 else None
        if k > 0 and payload.get("slots") is not None:
            earlier = same(k - 1)
            if earlier is not None and _plan_signature(getattr(rows[earlier], "payload", {})) == _plan_signature(
                payload
            ):
                return earlier
        return k

    @cache
    def before(k: int) -> int | None:  # rows[k] の1つ前
        if rows[k].trigger != UNDO_TRIGGER and getattr(rows[k], "payload", {}).get("status", "ok") != "ok":
            return same(k - 1) if k > 0 else None
        base = same(k)
        if base is None or base == 0:
            return None
        return same(base - 1)

    return same, before


def _previous_index(rows: Sequence[_HistoryRow], i: int) -> int | None:
    """rows[i] の「1つ前」に当たる行の位置。

    undo の行 U は「U.undo_of の1つ前」と同じプランなので、その1つ前を返す（undo を2回押すと2つ前）。
    undo でない行 R の1つ前は、R の直前の行（それが undo ならそれと同じプラン）。返す行は undo でない行。
    位置は必ず小さくなる方へ進むので止まる（同じ位置は一度だけ数える）。
    """
    return _plan_walk(rows)[1](i)


def current_plan_index(rows: Sequence[_HistoryRow]) -> int | None:
    """最新の行が表しているプランの、undo でない行の位置（取り消すのはこの行の変更）。"""
    return _plan_walk(rows)[0](len(rows) - 1) if rows else None


async def previous_state(repos: Repos, conversation_id: int) -> tuple[dict, int] | None:
    """最新 snapshot の「1つ前」のプランの state と snapshot_id。戻せなければ None。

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


async def _can_undo_after(
    repos: Repos,
    conversation_id: int,
    trigger: str,
    undo_of: int | None,
    payload: PlanPayload,
    rows: Sequence[_HistoryRow] | None = None,
) -> bool:
    """これから書く行が最新になったとき、元に戻せるか（previous_state と同じ数え方）。履歴を読んだ rows があれば読み直さない。"""
    history: list[_HistoryRow] = list(rows if rows is not None else await repos.list_snapshots(conversation_id))
    history.append(_Pending(id=-1, trigger=trigger, undo_of=undo_of, payload=_pending_payload(payload)))
    return _previous_index(history, len(history) - 1) is not None


def _question_key(raw: dict) -> str | None:
    """payload（dict）が今出している問いのキー。日付・開始時刻の問いはその名前、need_question の問いと昼食の問い（kind が lunch）はその question.key、どれでもなければ None。"""
    status = raw.get("status")
    return (
        "visit_date"
        if status == "need_date"
        else "start_time"
        if status == "need_time"
        else (raw.get("question") or {}).get("key")
        if status == "need_question" or (raw.get("question") or {}).get("kind") == "lunch"
        else None
    )


EventSpec = tuple[str, dict]  # (events の kind, data)


def _edit_events(payload: PlanPayload, previous_seq: int) -> Iterator[EventSpec]:
    """編集の依頼と結果のイベント。編集ツールの記録があればそれを、無ければ履歴の edit 行から作る。"""
    edit_log = (payload.__pydantic_private__ or {}).get("_edit_tool_log")
    if edit_log:
        yield "edit_requested", edit_log["request"]
        yield "edit_result", edit_log["result"]
    for entry in payload.plan_state.history:
        if not edit_log and entry.kind == "edit" and entry.seq > previous_seq:
            intent, _, target = (entry.target or "").partition(":")
            detail = json.loads(entry.change or "{}")
            yield "edit_requested", {"source": "text", "ops": detail.get("ops", []), "intent": intent, "target": target}
            yield (
                "edit_result",
                {
                    "status": entry.reason,
                    "applied": detail.get("applied", []),
                    "not_applied": detail.get("not_applied", []),
                    "reason": detail.get("reason", "already"),
                    "options": detail.get("options", []),
                },
            )


def _start_past_now(payload: PlanPayload, stated: int) -> int:
    """出発時刻が過ぎていると答えた時点の時刻を、履歴から取り出す（無ければ言った時刻）。"""
    return next(
        (
            int(h.change)  # pyright: ignore[reportArgumentType] - start_past 行の change は必ずある
            for h in reversed(payload.plan_state.history)
            if h.kind == "start_past" and h.target == str(stated)
        ),
        stated,
    )


def _origin_set_detail(origin: Origin, mode: str, trigger: str, action: PlanAction | None) -> dict:
    """出発点を決めたイベントの中身（種類・座標・決め方・入力の経路）を組む。"""
    return {
        "kind": origin.kind,
        "ref": origin.ref,
        "lat": round(origin.lat, 2),
        "lon": round(origin.lon, 2),
        "mode": mode,
        "via": "device"
        if origin.status == "device"
        else "text"
        if trigger == "chat"
        or (action and action.key == "origin" and not str(action.value).startswith(("here:", "tap:", "ORG-", "SITE-")))
        else "tap",
    }


def _intake_events(
    payload: PlanPayload,
    previous: SnapshotRow | None,
    trigger: str,
    action: PlanAction | None,
    previous_seq: int,
    old_key: str | None,
) -> Iterator[EventSpec]:
    """前の snapshot との差から作る問いまわりのイベント（質問文の候補・質問の打ち切り要求（question_stop）・見送り・前提の提示（premise_shown）・目的地・出発点・滞在・開始時刻）。

    書く側が途中で失敗したときに、それまでの分は書けているよう、遅延評価の generator にしてある。
    """
    writer_log = (payload.__pydantic_private__ or {}).get("_question_writer_log")
    if writer_log:
        yield (
            "question_candidates",
            {
                "ids": [c["id"] for c in writer_log["candidates"]],
                "kinds": [c["kind"] for c in writer_log["candidates"]],
            },
        )
        yield "question_chosen", writer_log["chosen"]
        yield "question_text", {"text": writer_log["text"], "reason": writer_log["reason"]}
    old_asked = ((previous.payload.get("plan_state") or {}).get("asked") or []) if previous else []
    if "agentq_stop_requested" in payload.plan_state.asked and "agentq_stop_requested" not in old_asked:
        yield "question_stop", {}
    old_asked = set((previous.payload.get("plan_state") or {}).get("asked", [])) if previous else set()
    for marker in payload.plan_state.asked:
        if marker in old_asked:
            continue
        if marker.startswith("skip:"):
            _, skipped_key, reason = marker.split(":", 2)
            if reason != "known":
                yield "question_skipped", {"key": skipped_key, "reason": reason}
        elif marker == "premise_shown":
            yield (
                "premise_shown",
                {
                    "keys": [
                        k
                        for k in ("party_count", "has_car", "effort", "origin")
                        if "premise:" + k in payload.plan_state.asked
                    ]
                },
            )

    def point_mode(key: str, point: Origin | None) -> str:
        value = str(action.value) if action and action.key == key else ""
        if value.startswith(("here:", "tap:")):
            return value.split(":", 1)[0]
        if old_key == key:
            return "question"
        if trigger == "chat":
            return "chat"
        return "here" if point and point.status == "device" else "search"

    destination = payload.plan_state.destination
    old_destination = (previous.payload.get("plan_state") or {}).get("destination") if previous else None
    if (
        (destination.model_dump(mode="json") if destination else None) != old_destination
        or (action and action.key in ("destination", "destination_same"))
        or any(
            h.seq > previous_seq and (h.kind == "destination" or (h.kind == "edit" and h.target == "destination"))
            for h in payload.plan_state.history
        )
    ):
        detail = {"mode": point_mode("destination", destination), "same": destination is None}
        if destination:
            detail.update(ref=destination.ref, lat=round(destination.lat, 2), lon=round(destination.lon, 2))
        yield "destination_set", detail
    origin = payload.plan_state.origin
    old_origin = (previous.payload.get("plan_state") or {}).get("origin") if previous else None
    if origin and origin.model_dump(mode="json") != old_origin:
        yield "origin_set", _origin_set_detail(origin, point_mode("origin", origin), trigger, action)
    for h in payload.plan_state.history:
        if h.seq > previous_seq and h.kind == "stay":
            yield (
                "stay_length_set",
                {
                    "choice": h.target,
                    "start": payload.plan_state.conditions.start_time.value,
                    "end": payload.plan_state.conditions.end_time.value,
                    "capped": h.reason == "capped",
                },
            )
    for marker in dict.fromkeys(
        m for m in payload.plan_state.asked if m not in old_asked
    ):  # 問いを出した順（set の反復順にしない）
        if marker.startswith("start_past:"):
            stated = int(marker.split(":")[1])
            # エンジンが答えた時点の時刻を使う（ここで時計は見ない）
            now_value = _start_past_now(payload, stated)
            yield "start_time_past_asked", {"stated": stated, "now": now_value}


def _question_events(
    payload: PlanPayload,
    snapshot_id: int,
    trigger: str,
    action: PlanAction | None,
    answer_via: str | None,
    key: str | None,
    old_key: str | None,
    logged: set[str | None],
) -> Iterator[EventSpec]:
    """問いを出した・答えられたイベント。logged は、これまでの snapshot で記録済みの問いのキー。"""
    if key and key not in logged:
        yield "question_asked", {"key": key, "index": len(logged - {None})}
    if old_key and (
        trigger == "chat" or answer_via or (action and (action.kind == "skip_question" or action.key == "values"))
    ):
        via = (
            "skip"
            if action and action.kind == "skip_question"
            else "text"
            if trigger == "chat"
            else answer_via or "tap"
        )
        yield (
            "question_answered",
            {
                "key": old_key,
                "via": via,
                **(
                    {"snapshot_id": snapshot_id, "chosen_values": payload.plan_state.chosen_values}
                    if old_key == "values"
                    else {}
                ),
            },
        )


def _experience_events(
    payload: PlanPayload, previous: SnapshotRow | None, snapshot_id: int, previous_seq: int, answer_via: str | None
) -> Iterator[EventSpec]:
    """今回の履歴（plan_state.history の新しい行）のうち、体験・選択・価値・昼食の行から作るイベント。"""
    liked = sorted(tag for tag, i in payload.plan_state.interests.items() if i.mean >= 1.0 and not i.avoid)
    for h in payload.plan_state.history:
        if h.seq <= previous_seq or h.kind not in ("experience", "choose", "value", "lunch"):
            continue
        if h.kind == "choose" and h.reason == "values":
            continue  # 価値の問いへの答えは question_answered と value_observed に残る（体験の札の選択と混ぜない）
        event: dict[str, Any] = {"snapshot_id": snapshot_id}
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
            event.update(
                value=h.target,
                v=float(parts[0].removeprefix("v=")),
                w=float(parts[1].removeprefix("w=")),
                status=parts[2],
                source=h.reason,
            )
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
        "snapshot_id": snapshot_id,
        "total": len(activities),
        "morning": sum(x.slot == "morning" for x in activities),
        "afternoon": sum(x.slot == "afternoon" for x in activities),
        "pace": pace_for(
            SimpleNamespace(day_shape=st.day, chosen_values=st.chosen_values, effort=st.conditions.effort.value)
        ),
        "lunch_spot_id": lunch.spot_id if lunch else None,
        "packed": bool(lunch and lunch.packed),
    }


def _addon_events(payload: PlanPayload, previous: SnapshotRow | None) -> Iterator[EventSpec]:
    """追加の提案・追加（addon_offered・addon_added）のイベント。組み立てる途中の例外は呼び出し側の try で捕まえる。"""
    st = payload.plan_state
    if payload.addon_offer:
        yield (
            "addon_offered",
            {"activity_id": payload.addon_offer.activity_id, "spare_minutes": payload.addon_offer.spare_minutes},
        )
    if (
        st.day.addon
        and st.day.addon in {x.activity_id for x in payload.slots if x.activity_id}
        and (not previous or st.day.addon not in {x.get("activity_id") for x in previous.payload.get("slots", [])})
    ):
        yield "addon_added", {"activity_id": st.day.addon}


async def _decide_and_add(
    repos: Repos,
    user_id: int,
    conversation_id: int,
    payload: PlanPayload,
    trigger: str,
    action: PlanAction | None,
    undo_of: int | None,
    answer_via: str | None,
    base_preferences: dict | None,
) -> tuple[SnapshotRow, SnapshotRow | None, int]:
    """会話の履歴を読んで proposal_no・can_undo を決め、snapshot と嗜好を書く。(書いた行, 書く前の最新, その履歴の最大 seq) を返す。

    読みから書きまでが 1 つのトランザクションの中で、会話の行を先にロックしている前提（save_snapshot）。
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

        def ids(raw: dict) -> set[str]:
            return {s["activity_id"] for s in raw.get("slots", []) if s.get("activity_id")}

        if prior and ids(prior.payload) == ids(payload.model_dump()):
            payload.proposal_no = prior.proposal_no
            # 同じ案の改訂：番号は引き継ぎ、見出しの note は今回の変更の先頭の文に更新する（変更の文が無ければ前のまま）
            # 何も変えなかった返答（確認の質問・「変更なし」）の文は見出しにしない
            if (
                payload.edit_result is None
                and not payload.suggest_new_conversation
                and _plan_signature(prior.payload) == _plan_signature(_pending_payload(payload))
            ):
                # 前の案と同じ行程・同じ条件（「このままで」・同じ日付をもう一度・変更なしの返事）は、変えていない返答。新しい案のカードにしない
                payload.edit_result = {
                    "status": "unchanged",
                    "applied": [],
                    "not_applied": [],
                    "reply": payload.change_note or "",
                    "changed": False,
                }
            kept = bool(payload.edit_result) and not payload.edit_result.get("changed")
            payload.proposal_note = ("" if kept else proposal_heading(payload.change_note)) or prior.payload.get(
                "proposal_note", ""
            )
        else:
            payload.proposal_no = max((r.proposal_no for r in plans), default=0) + 1
            payload.proposal_note = proposal_heading(payload.change_note) if prior else ""
    pending = [*rows, _Pending(-1, trigger, undo_of, _pending_payload(payload))]
    k = _previous_index(pending, len(pending) - 1)
    payload.undo_proposal_no = rows[k].proposal_no if k is not None else None
    previous_history = ((previous.payload.get("plan_state") or {}).get("history") or []) if previous else []
    previous_seq = max((h["seq"] for h in previous_history), default=0)
    payload.can_undo = payload.status in ("ok", "no_plan") and await _can_undo_after(
        repos, conversation_id, trigger, undo_of, payload, rows
    )
    payload.snapshot_id = None  # 写した payload の古い id を保存しない
    if answer_via and previous and (previous.payload.get("question") or {}).get("key") == "lunch":
        for h in payload.plan_state.history:
            if h.seq > previous_seq and h.kind == "lunch":
                h.reason = "question"
    prefs, conv_state = split_state(payload.plan_state)
    # 嗜好は利用者単位。読み直して書くまでの間、別の保存（別の会話の /plan など）を待たせる。/chat はターンの始めの嗜好
    # （base_preferences）と比べて、このターンが変えた項目だけを最新の嗜好へ当てる（LLM を待つ間の更新を消さない）
    await save_preferences(repos, user_id, base_preferences, prefs)
    snap = await repos.add_snapshot(
        conversation_id,
        payload.model_dump(mode="json"),
        conv_state,
        action.storage_fields() if action is not None else None,
        trigger,
        undo_of,
    )
    return snap, previous, previous_seq


async def save_snapshot(
    repos: Repos,
    user_id: int,
    conversation_id: int,
    payload: PlanPayload,
    trigger: str,
    action: PlanAction | None,
    undo_of: int | None,
    *,
    answer_via: str | None = None,
    base_preferences: dict | None = None,
) -> SnapshotRow:
    """snapshot と嗜好を 1 つのトランザクションで書く（どちらかが書けなければ両方書かない）。

    payload.can_undo は、この行が最新になったときに元に戻せるか。書く前に求めて payload に立てる。
    payload.snapshot_id は書いた後に立てる（保存した payload には入らない：行の id は書くまで決まらない）。
    """
    # 履歴の読みから snapshot と嗜好の書き込みまでを 1 つのトランザクションにし、会話の行を先にロックする。
    # 同じ会話への同時の保存が同じ履歴を読んで同じ proposal_no を取らないように順番に通す（どちらかが書けなければ両方書かない）
    async with repos.transaction() as tx:
        await tx.lock_conversation(conversation_id)
        snap, previous, previous_seq = await _decide_and_add(
            tx, user_id, conversation_id, payload, trigger, action, undo_of, answer_via, base_preferences
        )
    payload.snapshot_id = snap.id  # 応答（/plan・/chat の plan）に載せる。登録はこの id を送る
    await _record_event(repos, user_id, conversation_id, snap, trigger, action, undo_of)
    for kind, data in _edit_events(payload, previous_seq):
        await repos.add_event(user_id, conversation_id, kind, data)
    key = _question_key(payload.model_dump(mode="json"))
    old_key = _question_key(previous.payload) if previous else None
    try:
        for kind, data in _intake_events(payload, previous, trigger, action, previous_seq, old_key):
            await repos.add_event(user_id, conversation_id, kind, data)
        # 前の snapshot はどれも、その問いを記録済みだった証拠になる
        rows = await repos.list_snapshots(conversation_id)
        logged = {_question_key(r.payload) for r in rows if r.id != snap.id}
        for kind, data in _question_events(payload, snap.id, trigger, action, answer_via, key, old_key, logged):
            await repos.add_event(user_id, conversation_id, kind, data)
    except Exception as e:  # noqa: BLE001 - 意図イベントの保存失敗は記録して続ける
        logger.warning("intake event write failed: %s", e)
    for kind, data in _experience_events(payload, previous, snap.id, previous_seq, answer_via):
        await add_event_quietly(
            repos, logger, "experience event write failed: %s", user_id, conversation_id, kind, data
        )
    if payload.status == "ok":
        count_event = _activity_count_event(payload, snap.id)
        try:
            for kind, data in chain([count_event], _addon_events(payload, previous)):
                await repos.add_event(user_id, conversation_id, kind, data)
        except Exception as e:  # noqa: BLE001 - 回数イベントの保存失敗は記録して続ける
            logger.warning("activity count event write failed: %s", e)
    return snap


async def _record_event(
    repos: Repos,
    user_id: int,
    conversation_id: int,
    snap: SnapshotRow,
    trigger: str,
    action: PlanAction | None,
    undo_of: int | None,
) -> None:
    """snapshot 1つにつき events を1件。書けなくてもターンは止めない。

    kind は操作の種類（chip・recompute など）。操作の無いプランは "plan"（/chat のプランのターンも含む）。
    """
    kind = action.kind if action else ("plan" if trigger == "chat" else trigger)
    data = {
        "snapshot_id": snap.id,
        "trigger": trigger,
        "action_kind": action.kind if action else None,
        "undo_of": undo_of,
    }
    await add_event_quietly(repos, logger, "events の書き込みに失敗: %s", user_id, conversation_id, kind, data)
