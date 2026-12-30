"""1 回の編集の状態（_EditRun）と、段が共有する記録・解決・場所の近さの補助。"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from app.schemas.plan import PlanPayload
from app.schemas.weather import WeatherContext
from app.usecases.planning.apply.condition_phrases import apply_conditions
from app.usecases.planning.apply.preferences import push_edit
from app.usecases.planning.core import assemble
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.origin import explicit_origin
from app.usecases.planning.core.plan_view import activities, minutes
from app.usecases.planning.core.travel import distance_km
from app.usecases.planning.core.turn_args import EditOutcome, EditSpec, PlanTurn
from app.usecases.planning.read.edit_parse import mentioned_tags, mentions, narrow_to_kind, resolve_reference
from app.usecases.planning.read.edit_request import PlanEditOp, PlanEditResult, late_consent, ops_from_text

if TYPE_CHECKING:
    from app.core.settings import Settings


def near_sea(activity, data) -> bool:
    """海の近くの場所：海沿いの区分、海沿いの場所のすぐそば（0.6km 以内：あぽん西浜）、または 2km 以内で
    データの説明が海に触れる場所（日本海を望むねむの丘）。距離だけだと内陸の事務所の体験まで入る。"""
    site = data.site_of(activity)
    if site.zone == "coast":
        return True
    distance = min(
        (
            distance_km(site.lat, site.lon, other.lat, other.lon)
            for other in data.sites.values()
            if other.zone == "coast"
        ),
        default=99.0,
    )
    text = activity.title + str(activity.raw.get("summary") or "")
    return distance <= 0.6 or (
        distance <= 2.0 and bool(re.search(r"日本海|海岸|海辺|海沿い|\b(?:sea|coast)\b", text, re.I))
    )


def _record(turn, shown, result, reply, changed, ops, read_ops, valid_ops, failures=()):
    """単純な直し（お昼を外す など）の記録を、通常の直しと同じ形で残す。"""
    failures = list(failures)
    record = PlanEditResult(
        status="applied" if changed else "unchanged",
        applied=[o.op for o in valid_ops] if changed else [],
        not_applied=failures,
        reply=reply,
        changed=changed,
    )
    result.change_note = reply
    result.first_ok = False
    result.question = None
    result.edit_result = record.model_dump()
    result.plan_state.edits.append(record.model_dump())
    result.plan_state.edits = result.plan_state.edits[-10:]
    push_edit(result.plan_state, "ops", record.status, record.model_dump(), reply)
    turn.edit = EditOutcome("applied" if changed else "offered", result, reply, "ops", [])
    turn.payloads.append(result)
    return result


_TAG_KINDS = ("mountain", "wetland_forest", "water", "faith_history", "food", "onsen", "snow", "drive_cycle")


_FACILITY_KINDS = ("sea", "waterfall", "other", "indoor", "scenic", "short_walk", "water_break", "shorter")


_TIME_OPS = ("set_start", "set_end", "extend_evening")


@dataclass
class _EditRun:
    """edit_plan 1 回分の作業状態。段の関数（_STAGES）が順に読み書きする。
    st・included・result・reply・options は段をまたいで作り直されるので、必ず run の属性として読む。
    included は st.day.include と同じ dict を指すことがある（コピーせず共有する）。"""

    # --- 入力（_start_run で決まり、以後は読むだけ。ops・st は _start_run のあとも段が書き換える）---
    turn: PlanTurn
    settings: Settings | None
    text: str
    shown: PlanPayload
    data: Any  # PlanningData。dmin・dmax・op.target が Optional で、型を付けると検査が要る
    now: datetime
    weather: WeatherContext
    lang: str
    read_ops: list[PlanEditOp]
    ops: list[PlanEditOp]
    old: dict[str, Any]  # activities(shown)
    lunch: Any  # LunchInfo | None（表示中のお昼）。spot_id が Optional で、型を付けると辞書引きに None の検査が要る
    scoped_replace: bool
    consent: bool  # 延長への同意（文・直前の返答・操作から）
    # --- 作業状態（段が順に書く。書く段は各フィールドの右に）---
    st: Any  # PlanState。_start_run で作り、_apply_ops・_commit_spec が作り直す。day.edit_protected が Optional で、型を付けると None の検査が要る
    included: dict[str, Any]  # 残す体験の表。_start_run で作り、_apply_ops が書き換える
    result: Any  # PlanPayload。_first_build まで shown の写し。以後、段が差し替える。question・return_leg などが Optional で、型を付けると検査が要る
    baseline: PlanPayload  # _make_baseline まで shown（外す体験を除いた行程は、そこで作る）
    ctx: Any = None  # _read_context（edit_context の結果）
    specs: list[tuple[PlanEditOp, EditSpec]] = field(default_factory=list)  # _apply_ops
    valid: list[PlanEditOp] = field(default_factory=list)  # _apply_ops
    failures: list[dict[str, Any]] = field(default_factory=list)  # _apply_ops 以降
    time_notes: list[str] = field(default_factory=list)  # _apply_ops
    already_notes: list[str] = field(default_factory=list)  # _apply_ops
    requested_removals: set[str] = field(default_factory=set)  # _first_build
    time_removals: set[str] = field(default_factory=set)  # _fit_time_change
    kind_excluded: set[str] = field(
        default_factory=set
    )  # _first_build（種類で外したときの、同じ種類の別の体験。この編集の組み直しだけで除く）
    stable: bool = False  # _first_build
    lunch_requested: bool = False  # _decide_flags
    scenic_lunch: bool = False  # _decide_flags
    wants_more: bool = False  # _decide_flags
    options: list[Any] = field(default_factory=list)  # _lunch_options 以降
    refusal_text: str = ""
    guarded: EditOutcome | None = None  # _guard_result
    changed: bool = False  # _compose_reply（_offer_proposal が書き換えることがある）
    reply: str = ""  # _compose_reply 以降
    pristine: bool = False  # _start_run（文の条件が状態を何も変えなかった）
    lead: str = ""  # _absent_kind_note（外す対象がもう無い、の文。ほかの操作の返答の前に付ける）
    absent_kinds: set[str] = field(
        default_factory=set
    )  # _absent_kind_note（もう入っていない種類・名前を外す操作。_apply_op は何もしない）
    recent: list[str] = field(default_factory=list)  # _propose_addition
    lunch_failure: str | None = None  # _lunch_failure_reply
    time_ack: str | None = None  # _time_ack_reply


@dataclass
class _Proposal:
    """足す（短くして足す）案の探索で見つかった 1 件。"""

    label: str
    spec: EditSpec
    button: str
    lead: str
    candidate: Any
    shortened_ids: list[str]
    used_tags: list[str] = field(default_factory=list)


def _start_run(ops, turn, settings, user_text) -> _EditRun:
    """表示中の行程・計画データ・文から読み直した操作・文の条件を反映した状態を用意する。"""
    from app.catalog.activity_store import get_planning_data

    shown = turn.latest or turn.plan_payload
    if shown is None:
        raise ValueError("A shown plan is required")
    data = get_planning_data(settings) if settings else get_planning_data()
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    weather = turn.weather or WeatherContext(fetched_at=now)
    text = user_text or turn.user_text
    read_ops = ops_from_text(text, turn)
    if read_ops and ops and read_ops != ops:
        logging.getLogger(__name__).info("edit_plan readers=%s llm=%s", read_ops, ops)
    # 提示済みの追加案への同意は、単なる延長の許可に読み替えない
    if (
        any(o.op == "extend_evening" and o.target for o in ops)
        and read_ops
        and all(o.op == "extend_evening" and not o.target for o in read_ops)
    ):
        read_ops = []
    if any(o.proposal is not None for o in ops):
        read_ops = []  # 確認済みの案の対象・時間帯・件数を、ボタンの短い文で読み直さない。
    ops = read_ops or ops
    ops = [
        PlanEditOp(op="set_lunch", target="packed" if o.op == "remove" else o.with_)
        if o.target == "L" and o.op in ("remove", "replace")
        else o
        for o in ops
    ]
    st = turn.current_state().model_copy(deep=True)
    st = apply_conditions(st, text, now.date(), data, turn.lang)
    found = explicit_origin(text, data, turn.lang)
    if found:
        st.origin = found
    if shown.mode == "rain" and st.weather_mode == "auto":
        st.weather_mode = "rain"
    old = activities(shown)
    scoped_replace = any(o.op == "replace" and o.when for o in ops)
    prev = turn.prev_assistant
    consent = (
        (
            ("移しましょうか？" in prev or "Shall I move it to the evening?" in prev)
            and bool(re.search(r"はい|yes", text, re.I))
        )
        or late_consent(text)
        or any(o.op in ("extend_evening", "set_end") for o in ops)
    )
    pristine = st == turn.current_state()
    return _EditRun(
        turn=turn,
        settings=settings,
        text=text,
        shown=shown,
        data=data,
        now=now,
        weather=weather,
        lang=turn.lang,
        pristine=pristine,
        read_ops=read_ops,
        ops=ops,
        old=old,
        lunch=next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id), None),
        scoped_replace=scoped_replace,
        consent=consent,
        st=st,
        included={
            a: row.slot if scoped_replace and row.slot in ("morning", "afternoon") else "any" for a, row in old.items()
        },
        result=shown.model_copy(deep=True),
        baseline=shown,
    )


def _unchanged_record(run: _EditRun, note: str) -> PlanPayload:
    """表示中の行程のまま、理由の一文だけを記録して返す。"""
    return _record(run.turn, run.shown, run.shown.model_copy(deep=True), note, False, run.ops, run.read_ops, [])


def _resolve(run: _EditRun, value, allow_kind=False):
    """操作の対象（ID・番号・名前・種類・「そこ」）を、今の行程の体験 ID へ読む。読めなければ None。"""
    data, old = run.data, run.old
    if not value:
        return None
    if value in data.activities:
        return value
    if value.isdigit():
        return list(old)[int(value) - 1] if 0 < int(value) <= len(old) else None
    names = mentions(value, data, run.ctx)
    if not names and allow_kind:
        tags = mentioned_tags(value)
        if tags:
            same = [a for a in old if {data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(tags)]
            return next(iter(narrow_to_kind(value, tags, same, data)), None)  # 海・神社は、語に当たる体験だけ
    return (
        names[0]
        if names
        else resolve_reference(value, run.ctx, data)
        if re.search(r"そこ|there|that|it", value)
        else None
    )


def _slot_signature(plan: PlanPayload) -> list:
    """行程が変わったかを比べるための、枠ごとの（体験・時刻・お昼）の並び。"""
    return [(s.activity_id, s.start, s.end, (s.lunch.spot_id, s.lunch.packed) if s.lunch else None) for s in plan.slots]


def on_route(payload, spot, ctx, limit=30):
    """代案は名指しによる移動上限の緩和を使わず、往路と帰路も確かめる。"""
    rows = sorted(payload.slots, key=lambda s: minutes(s.start))
    lunch = next((s for s in rows if s.lunch and s.lunch.spot_id == spot.id), None)
    if not lunch:
        return False
    prev = next((s for s in reversed(rows[: rows.index(lunch)]) if s.activity_id), None)
    nxt = next((s for s in rows[rows.index(lunch) + 1 :] if s.activity_id), None)
    a = ctx.data.activities[prev.activity_id].first_site if prev else None
    b = ctx.data.activities[nxt.activity_id].first_site if nxt else None
    am = assemble.travel_leg(ctx, a, spot.site_id)[0]
    mb = assemble.travel_leg(ctx, spot.site_id, b)[0]
    ab = assemble.travel_leg(ctx, a, b)[0]
    return (
        am + mb - ab <= limit
        and minutes(lunch.start) >= (minutes(prev.end) if prev else ctx.start) + am
        and minutes(lunch.end) + mb <= (minutes(nxt.start) if nxt else ctx.end)
    )
