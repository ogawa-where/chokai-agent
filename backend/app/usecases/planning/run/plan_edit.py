"""表示中の行程をコードで検証して直す共通の入口（edit_plan ツールの run_plan_edit と、ボタン適用側の run_edit）。
操作の型と文からの読み取りは read/edit_request.py、EditSpec の検査は run/edit_check.py。"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import datetime
from itertools import combinations
from typing import TYPE_CHECKING, Any

from app.schemas.plan import Dismissed, Notice, PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.schemas.weather import WeatherContext
from app.usecases.i18n import msg_text, t
from app.usecases.planning.apply.apply_args import apply_time_texts
from app.usecases.planning.apply.condition_phrases import apply_conditions, read_conditions
from app.usecases.planning.apply.preferences import apply_action, push_edit
from app.usecases.planning.core import assemble
from app.usecases.planning.core.dates import JST, parse_time_text, sun_times
from app.usecases.planning.core.gates import evaluate, evening_ok, required_minutes
from app.usecases.planning.core.origin import explicit_origin, return_point
from app.usecases.planning.core.plan_context import PlanContext, area_name
from app.usecases.planning.core.plan_view import (
    Named,
    activities,
    by_period,
    clock,
    describe_change,
    minutes,
    period,
    title,
)
from app.usecases.planning.core.scoring import base_score, penalty, weighted
from app.usecases.planning.core.travel import distance_km, origin_minutes, round5, travel_minutes
from app.usecases.planning.core.turn_args import Applied, EditOutcome, EditSpec, PlanDayArgs, PlanTurn
from app.usecases.planning.read.edit_parse import (
    mentioned_tags,
    mentions,
    narrow_to_kind,
    removal_requested,
    resolve_reference,
)
from app.usecases.planning.read.edit_request import (
    CLAUSES,
    PlanEditOp,
    PlanEditResult,
    absent_kind_removal,
    boundary_request,
    edit_context,
    late_consent,
    ops_from_text,
    starts,
    unmatched_wishes,
)
from app.usecases.planning.read.kind_words import said_kind
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import edit_satisfied, prepare
from app.usecases.planning.write.change_notes import logistics_note
from app.usecases.planning.write.compound_requests import dropped_note, dropped_requests, origin_note, pieces
from app.usecases.planning.write.condition_text import natural_condition_note
from app.usecases.planning.write.render import rule_text
from app.usecases.text import reply_key

if TYPE_CHECKING:
    from app.core.settings import Settings


def _minutes(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def unchanged_time_reply(before, after, ops, lang="ja"):
    """行程が既に時刻の条件を満たす場合は、好みや変更不能として返さない。"""
    if (
        not before
        or before.status != "ok"
        or after.status != "ok"
        or before.date != after.date
        or before.slots != after.slots
        or not ops
        or any(o.op not in ("set_start", "set_end") for o in ops)
    ):
        return None
    notes = []
    for op in ops:
        parsed = parse_time_text(op.time or "", sun_times(after.date))
        if not parsed:
            return None
        if (
            parsed[0] is not None and parsed[1] is not None
        ):  # 「午前中だけ」「9時から14時」は両方が満たされているときだけ
            if (
                after.departure is None
                or after.return_leg is None
                or _minutes(after.departure.time) != parsed[0]
                or _minutes(after.return_leg.time) > parsed[1]
            ):
                return None
        value = parsed[0] if op.op == "set_start" else parsed[1] if parsed[1] is not None else parsed[0]
        leg = after.departure if op.op == "set_start" else after.return_leg
        if value is None or leg is None:
            return None
        h, m = map(int, leg.time.split(":"))
        actual = h * 60 + m
        if op.op == "set_start":
            if actual != value:
                return None
            notes.append(
                f"The current departure is already {leg.time}." if lang == "en" else f"出発はすでに{leg.time}です。"
            )
        else:
            if actual > value:
                return None
            notes.append(
                f"The current return is {leg.time}, so you can be back by {clock(value)}."
                if lang == "en"
                else f"今の帰着は{leg.time}なので、{clock(value)}までに戻れます。"
            )
    return (" " if lang == "en" else "").join(notes) + (
        " The itinerary stays as it is." if lang == "en" else "行程はそのままです。"
    )


_FAILURE_SAID = re.compile(r"入れられませんでした|could not be added")
_SHORTFALL = re.compile(r"足せたのは\d+か所|\bstops? could be added")


def compact_edit_reply(reply, lang, shortfall=True):
    """変更の文だけを結び、理由や部分成立の文は独立させる。"""
    if lang == "ja":
        reply = re.sub(r"^(帰りを[0-9:]+ごろまで)延ばしました。(?=[^。]+を入れました。)", r"\1延ばして、", reply)
    else:
        reply = re.sub(r"^(Extended your return to around [0-9:]+)\. Added ", r"\1 and added ", reply)
    sentences = [s.strip() for s in re.split(r"(?<=[。？])|(?<=[.!?])\s+", reply.strip()) if s.strip()]
    questions = [s for s in sentences if s.endswith(("?", "？"))]
    statements = [s for s in sentences if not s.endswith(("?", "？"))]
    # 頼みの一部が入らなかった、の文は、三文に収めるときも落とさない（落とすと黙って落ちた頼みになる）。ほかの文が入らない理由（期間外・締切）を言っていればそちらで足りる
    explained = any(_FAILURE_SAID.search(s) for s in statements)
    must = [] if explained or not shortfall else [s for s in statements if _SHORTFALL.search(s)][-1:]
    keep = [s for s in statements if s not in must][: 3 - bool(questions) - len(must)]
    statements = [s for s in statements if s in keep or s in must]
    return (" " if lang == "en" else "").join(statements + questions[-1:])


def distinct_edit_reply(text, previous, lang="ja"):
    """最終表示文で比較する。句読点や空白だけが違う返答も反復とみなす。"""
    if previous and reply_key(text) == reply_key(previous):
        return (
            "Changing the departure time or choosing another area may help; the current plan stays while you choose."
            if lang == "en"
            else "出発時刻や地域を変える方法があります。選び直す間は今のプランを残します。"
        )
    return text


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


def failure_text(failures, shown, data, now, weather, lang):
    """変えられなかった理由を一節で返す（理由の無い「この直しを入れられません」を出さない）。"""
    reasons = [f.get("reason") for f in failures]
    en = lang == "en"
    if "missing_pair" in reasons:
        return (
            "There is no activity in both periods to switch; you could move the existing stop instead."
            if en
            else "午前と午後の両方に体験がないため入れ替えられませんが、今ある体験を別の時間帯へ移す案があります。"
        )
    if "move_not_in_plan" in reasons:
        target = next(f.get("target") for f in failures if f.get("reason") == "move_not_in_plan")
        name = data.activities[target].name(lang) if target in data.activities else ""
        return (
            f"{name} is not in the plan, so there is nothing to move. To add it, say “Add {name}”."
            if en
            else f"{name}は今のプランに入っていないので、移せません。入れたいときは「{name}を入れて」と言ってください。"
        )
    if "swap_same_period" in reasons:
        failure = next(f for f in failures if f.get("reason") == "swap_same_period")
        rows = {s.activity_id: s for s in shown.slots if s.activity_id}
        a, b = (title(rows[x], data, lang) for x in (failure.get("target"), failure.get("with")) if x in rows)
        label = period(rows[failure["target"]], "en")
        label = label if en else {"morning": "午前", "afternoon": "午後", "evening": "夕方"}[label]
        return (
            f"{a} and {b} are both in the {label}, and the order within the same part of the day is set by travel, so I cannot swap them. "
            f"To separate them, say “Move {a} to the {'afternoon' if label == 'morning' else 'morning'}”."
            if en
            else f"{a}と{b}はどちらも{label}で、同じ時間帯の中の順番は移動の少ない順に決めているため、入れ替えられません。"
            f"分けたいときは「{a}を{'午後' if label == '午前' else '午前'}に移して」と言ってください。"
        )
    if "swap_lunch" in reasons:
        return (
            "Lunch is set by the flow of the day, so it cannot be swapped with a stop. To change the order, say for example “Move the hot spring to the morning”."
            if en
            else "お昼は行程の流れに合わせて決まるので、体験とは入れ替えられません。順番を変えるなら「温泉を午前に移して」のように、体験の時間帯を言ってください。"
        )
    if "swap_unresolved" in reasons:
        return (
            "To swap two stops, both need to be in the plan. Tell me their numbers or names, for example “swap the 1st and 2nd”."
            if en
            else "入れ替えるには、2つともプランに入っている体験が要ります。「1番目と2番目を入れ替えて」のように、番号か名前で教えてください。"
        )
    if "pinned" in reasons:
        return (
            "Every remaining stop is one you chose, so I did not remove any."
            if en
            else "残っているのはどれも選んでいただいた体験なので、外していません。"
        )
    if "single_stop" in reasons:
        return (
            "There is only one stop now, so there is nothing more to remove."
            if en
            else "今は1か所だけなので、これ以上は減らせません。"
        )
    if "missing_period" in reasons:
        return (
            "Which part of the day should it move to: morning, afternoon or evening?"
            if en
            else "いつ（午前・午後・夕方）に移すかを教えてください。"
        )
    if any(r and r.startswith("unresolved") and r != "unresolved_or_unchanged_time" for r in reasons):
        return (
            "I could not tell which place you meant; tell me its number or name in the plan."
            if en
            else "どの場所のことか読み取れませんでした。プランの番号か名前で教えてください。"
        )
    if "unresolved_or_unchanged_time" in reasons:
        return (
            "I could not read a new time, or it is the same as now."
            if en
            else "新しい時刻が読み取れないか、今と同じ時刻でした。"
        )
    if "no_shorter" in reasons:
        return (
            "No experience shorter than the current one fits this time window."
            if en
            else "今の体験より短く済む体験で、今の時間に入るものは見つかりませんでした。"
        )
    if "no_matching_place" in reasons:
        target = next((f.get("target") for f in failures if f.get("reason") == "no_matching_place"), None)
        slot = (
            next((s for s in shown.slots if s.activity_id == target), None) if target else None
        )  # 対象なし（追加）で、体験でない昼食の枠を拾わない
        if not target and any(f.get("op") == "add" for f in failures):
            return (
                "There is no room to add it within the current time window and travel times."
                if en
                else "今の時間と移動の条件では、追加できる余地がありません。"
            )
        if slot:
            name = title(slot, data, lang)
            state = shown.plan_state
            if (
                slot.pinned
                or target in state.pinned.values()
                or target in (state.day.edit_protected if state.day.edit_protected is not None else state.day.include)
            ):
                return (
                    f"{name} is an experience you chose. To replace it, say “Remove {name}”."
                    if en
                    else f"{name}は選んでいただいた体験なので、替えるなら「{name}を外して」と言ってください。"
                )
            return (
                f"No replacement for {name} fits the current time window."
                if en
                else f"{name}の代わりに入る体験が、今の時間には見つかりませんでした。"
            )
        return (
            "No replacement fits the current time window."
            if en
            else "代わりに入る体験が、今の時間には見つかりませんでした。"
        )
    ctx = PlanContext.build(data, shown.plan_state, now, weather)
    return (
        f"Including travel and opening hours, this change does not fit in {clock(ctx.start)}–{clock(ctx.end)}."
        if en
        else f"移動と営業時間を含めると、今の時間（{clock(ctx.start)}〜{clock(ctx.end)}）にはこの直しが入りません。"
    )


_TAG_NAMES = {
    "mountain": ("山", "mountain"),
    "wetland_forest": ("森・湿原", "forest or wetland"),
    "water": ("水辺", "water"),
    "faith_history": ("歴史・信仰", "history"),
    "food": ("食", "food"),
    "onsen": ("温泉", "hot spring"),
    "snow": ("雪", "snow"),
    "drive_cycle": ("ドライブ・サイクリング", "drive or cycling"),
}


def short_name(name):
    """ボタン用の短い名前（「遊佐町の無料レンタサイクル」→「無料レンタサイクル」）。"""
    if len(name) > 12 and "の" in name:
        tail = name.rsplit("の", 1)[1]
        if len(tail) >= 4:
            return tail
    return name


def _tag_none_note(tags, lang):
    ja = "・".join(_TAG_NAMES[x][0] for x in tags)
    en = " / ".join(_TAG_NAMES[x][1] for x in tags)
    if lang == "en":
        return f"No {en} experience fits this day: it is closed for the season or does not fit the time window, so I did not add one."
    return f"{ja}の体験は、この時期・この時間では季節の閉鎖や営業・移動の条件で入れられないため、足していません。"


def _tag_fallback_note(tags, lang):
    ja = "・".join(_TAG_NAMES[x][0] for x in tags)
    en = " / ".join(_TAG_NAMES[x][1] for x in tags)
    if lang == "en":
        return f"{en.capitalize()} experiences do not fit this day (season or time), so here is a nearby alternative, a forest or wetland walk."
    return f"{ja}の体験は、この時期・この時間には入れられません。近い代わりに、麓の森・湿原の散策を選びました。"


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


def _skip_lunch(ops, turn, shown, st, old, data, now, weather, lang, read_ops, packed=False):
    """「お昼いらない」：お昼の枠を外して組み直す。体験はそのまま、空いた時間は空きのまま。"""
    en = lang == "en"
    lunch_row = next((s for s in shown.slots if s.lunch), None)
    if packed:
        if lunch_row is not None and lunch_row.lunch.packed:
            return _record(
                turn,
                shown,
                shown.model_copy(deep=True),
                "Lunch is already a packed lunch." if en else "お昼はもうお弁当になっています。",
                False,
                ops,
                read_ops,
                [],
            )
    elif lunch_row is None:
        reply = "There is already no lunch slot in the plan." if en else "お昼の枠はもう入っていません。"
        return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    trial = st.model_copy(deep=True)
    trial.day.lunch_skip = not packed
    trial.day.lunch_spot = None
    trial.day.lunch_packed = packed
    trial.day.lunch_near = None
    trial.day.include = dict.fromkeys(old, "any")
    candidate = engine.plan(trial, now, weather, data=data, lang=lang)
    got = next((s for s in candidate.slots if s.lunch), None)
    if packed and (
        candidate.status == "ok" and set(old) <= set(activities(candidate)) and got is not None and got.lunch.packed
    ):
        reply = (
            "Lunch is now a packed lunch you bring along. The stops stay as they are."
            if en
            else "お昼はお弁当を持っていく形にしました。立ち寄りはそのままです。"
        )
        return _record(turn, shown, candidate, reply, True, ops, read_ops, ops)
    if packed:
        # お弁当の枠（長い体験の中で食べる形）に収まらないときは、お昼の枠を外して持参の一言にする。
        trial.day.lunch_skip, trial.day.lunch_packed = True, False
        candidate = engine.plan(trial, now, weather, data=data, lang=lang)
        if (
            candidate.status == "ok"
            and set(old) <= set(activities(candidate))
            and not any(s.lunch for s in candidate.slots)
        ):
            same = [(x.activity_id, x.start) for x in candidate.slots if x.activity_id] == [
                (x.activity_id, x.start) for x in shown.slots if x.activity_id
            ]
            reply = (
                (
                    "You will bring your own lunch, so I took the lunch slot out."
                    + (" The stops stay at the same times." if same else " The following stops moved up.")
                )
                if en
                else "お弁当を持っていくので、お昼の枠を外しました。"
                + ("ほかの予定は同じ時刻のままです。" if same else "あとの予定を詰めました。")
            )
            return _record(turn, shown, candidate, reply, True, ops, read_ops, ops)
        reply = (
            "A packed lunch does not fit without moving other stops, so the plan stays as it is."
            if en
            else "お弁当にするとほかの予定が動いてしまうため、今のプランのままにしました。"
        )
        return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    if candidate.status != "ok" or not set(old) <= set(activities(candidate)) or any(s.lunch for s in candidate.slots):
        reply = (
            "I could not take lunch out without moving other stops, so the plan stays as it is."
            if en
            else "お昼の枠を外すとほかの予定が動いてしまうため、今のプランのままにしました。"
        )
        return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    same = [(s.activity_id, s.start) for s in candidate.slots if s.activity_id] == [
        (s.activity_id, s.start) for s in shown.slots if s.activity_id
    ]
    if same:
        reply = (
            "I took the lunch slot out. The other stops stay at the same times, and the time is left free."
            if en
            else "お昼の枠を外しました。ほかの予定は同じ時刻のままで、空いた時間は自由に使えます。"
        )
    else:
        reply = (
            "I took the lunch slot out and moved the following stops up."
            if en
            else "お昼の枠を外して、あとの予定を詰めました。"
        )
    return _record(turn, shown, candidate, reply, True, ops, read_ops, ops)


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


def _confirmed_proposal(run: _EditRun) -> PlanPayload | None:
    """ボタンで確認済みの案（proposal）が、そのまま成立するならその行程を返す。"""
    ops = run.ops
    if len(ops) == 1 and ops[0].proposal is not None:
        spec = ops[0].proposal
        trial = prepare(spec, run.st, run.shown, run.data)
        trial.day.edit_area = run.shown.area.id if run.shown.area else None
        candidate = engine.plan(trial, run.now, run.weather, data=run.data, lang=run.turn.lang)
        if edit_satisfied(spec, run.shown, candidate, run.data):
            return _record(
                run.turn,
                run.shown,
                candidate,
                describe_change(run.shown, candidate, run.data, run.turn.lang, spec.op),
                True,
                ops,
                run.read_ops,
                ops,
            )
    return None


def _read_context(run: _EditRun) -> None:
    """ペースと地域の指定、文の指示語を読むための文脈を用意する。"""
    if any(o.kind == "relaxed" for o in run.ops) or re.search(r"ゆったり|詰まっている", run.text):
        run.st.day.pace = "slow"
    run.st.day.edit_area = run.shown.area.id if run.shown.area else None
    run.ctx = edit_context(run.shown, run.turn)


def _already_in_plan(run: _EditRun) -> PlanPayload | None:
    """入っている場所をまた入れてと言われたら、入っている時刻だけを言う。"""
    ops, data, lang, old = run.ops, run.data, run.lang, run.old
    if len(ops) == 1 and ops[0].op == "add" and ops[0].target and not ops[0].when:
        named = (
            ops[0].target
            if ops[0].target in data.activities
            else next(iter(mentions(ops[0].target, data, run.ctx)), None)
        )
        if named in old:
            # もう入っている場所を入れてと言われたら、入っている時刻だけを言う（延ばす案を出さない）
            row = old[named]
            name = title(row, data, lang) if lang == "en" else row.title
            reply = (
                f"{name} is already in your plan ({row.start}–{row.end})."
                if lang == "en"
                else f"{name}はもうプランに入っています（{row.start}〜{row.end}）。"
            )
            return _unchanged_record(run, reply)
    return None


def _unresolved_wish_only(run: _EditRun) -> PlanPayload | None:
    """「神社を入れて」「カヌーを入れて」で、語に当たる体験が無い・複数あるために操作が1つも読めなかったとき、そのことだけを答える
    （無ければ聞き返す）。語から離れた体験を入れない。1つに決まった体験が季節外・予約締切などで入らないときは、その理由と代わりの案を言う。"""
    if run.read_ops:
        return None
    wishes = unmatched_wishes(run.text, [], run.turn, run.shown, run.data, alone=True)
    texts, question = [], None
    for kind, value in wishes:
        if kind == "missing":
            texts.append(t("edit.no_wish", run.lang, word=value))
        elif kind == "ask":
            sentence, question = _which_question(
                value,
                run.data,
                run.lang,
                PlanContext.build(run.data, run.shown.plan_state, run.now, run.weather),
                set(activities(run.shown)),
                rain=run.shown.mode == "rain",
            )
            texts.append(sentence)
    blocked: list[str] = []
    ops = [PlanEditOp(op="add", target=v) for k, v in wishes if k == "wished"]
    texts.extend(_blocked_add_notes(ops, run.shown, run.turn, run.data, run.now, blocked_ids=blocked))
    if not texts:
        if ops and len(ops) == len(
            wishes
        ):  # 「add a horse riding」：入れたい体験が1つに決まり、入れられるなら、その追加として進める
            run.ops = run.read_ops = ops
        return None
    if blocked and question is None:
        offer, question = _alternatives_offer(blocked[0], run.shown, run.turn, run.data, run.now)
        texts.extend([offer] if offer else [])
    result = _unchanged_record(run, (" " if run.lang == "en" else "").join(texts))
    result.question = question
    return result


def _ask_what_to_change(run: _EditRun) -> PlanPayload | None:
    """文からも LLM の操作からも、変える操作が1つも読めない（条件も変わらない）ときは、どこを変えたいかを聞く（無関係な体験を外す案を出さない）。"""
    markers = bool(run.ops) and all(
        o.op == "replace" and o.kind in ("vague", "ask", "offer", "absent") for o in run.ops
    )  # 聞き返しの段（chat_turn/edit_asks）が答えなかったときの備え
    if (run.ops and not markers) or not run.pristine:
        return None
    return _unchanged_record(run, t("edit.ask_change", run.lang))


def _lunch_shortcuts(run: _EditRun) -> PlanPayload | None:
    """「お昼いらない」「お昼はお弁当」は、お昼の枠だけを組み直して返す。"""
    ops = run.ops
    if any(o.op != "set_lunch" for o in ops):
        return None  # 外す・時刻などと一緒の頼みは、お昼の枠だけの組み直しにせず、ほかの操作と一緒に組む
    if any(o.op == "set_lunch" and o.kind == "none" for o in ops):
        return _skip_lunch(
            ops, run.turn, run.shown, run.st, run.old, run.data, run.now, run.weather, run.lang, run.read_ops
        )
    if len(ops) == 1 and ops[0].op == "set_lunch" and ops[0].target == "packed" and run.read_ops:
        return _skip_lunch(
            ops,
            run.turn,
            run.shown,
            run.st,
            run.old,
            run.data,
            run.now,
            run.weather,
            run.lang,
            run.read_ops,
            packed=True,
        )
    return None


def _init_edit_state(run: _EditRun) -> None:
    """状態（st）へ、表示中のお昼の希望と、保護する体験（edit_protected）を書く。お昼の組み直しの段より後に行う。"""
    st, old = run.st, run.old
    if run.lunch:
        st.day.lunch_spot = run.lunch.spot_id
    if st.day.edit_protected is None:
        # 追加済み→固定→表示中の固定の順（重複は最初の位置）。set で作ると並びが PYTHONHASHSEED で変わる
        st.day.edit_protected = list(
            dict.fromkeys([*st.day.include, *st.pinned.values(), *(a for a, s in old.items() if s.pinned)])
        )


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


def _absent_kind_note(run: _EditRun) -> PlanPayload | None:
    """外す体験（種類・名前）が、もうプランに入っていないとき、そう言う（ほかの操作が無ければ、それだけを返す）。端に寄せる種類の依頼で、その種類がもう入っていないときも。"""
    # 種類を端に寄せる依頼は、同種が複数あっても端の実際の場所を先に確認する。
    gone = absent_kind_removal(run.text, run.shown, run.data)
    marked = next(
        (o.kind[7:] for o in run.ops if o.op == "remove" and o.kind and o.kind.startswith("absent:") and not o.target),
        None,
    )
    if not ((gone and any(o.op == "remove" and o.kind and not o.target for o in run.ops)) or marked):
        return None
    if marked:
        word = marked
    else:
        word = (" / " if run.lang == "en" else "・").join(
            [said]
            if (said := said_kind(run.text, removal=True))
            else [_TAG_NAMES[x][1 if run.lang == "en" else 0] for x in gone or ()]
        )  # 海・神社は言った語のまま
    note = t("edit.absent", run.lang, word=word)
    absent = {o.kind for o in run.ops if o.op == "remove" and o.kind and not o.target}
    if absent == {o.kind for o in run.ops}:
        return _unchanged_record(run, note)
    run.lead, run.absent_kinds = note, absent  # 入れる側などの操作は、そのまま実行する
    return None


def _part_of_day(row, lang) -> str:
    """行の開始時刻を「午前・午後の早い時間・午後」で言う。"""
    minutes = int(row.start[:-3] or 0) * 60 + int(row.start[-2:]) if ":" in row.start else 0
    return (
        ("morning" if minutes < 720 else "early afternoon" if minutes < 840 else "afternoon")
        if lang == "en"
        else ("午前" if minutes < 720 else "午後の早い時間" if minutes < 840 else "午後")
    )


def _boundary_note(run: _EditRun) -> PlanPayload | None:
    """「最初／最後を〇〇に」で、端がもうその種類なら、そう言って直さない。"""
    data, lang = run.data, run.lang
    requested = boundary_request(run.text, data)
    if requested:
        requested_tags, first = requested
        ordered = sorted(run.old.values(), key=starts)
        edge = ordered[0 if first else -1] if ordered else None
        matching = [
            row
            for row in ordered
            if {data.activities[row.activity_id].primary_tag, data.activities[row.activity_id].secondary_tag}
            & set(requested_tags)
        ]
        if edge is not None and edge in matching:
            name = title(edge, data, lang)
            edge_act = data.activities[edge.activity_id]
            shared = next(
                (x for x in requested_tags if x in (edge_act.primary_tag, edge_act.secondary_tag)), requested_tags[0]
            )
            kind_name = _TAG_NAMES[shared][1 if lang == "en" else 0]
            position = ("first" if first else "last") if lang == "en" else ("最初" if first else "最後")
            note = (
                f"The {position} stop is already {name} ({kind_name})."
                if lang == "en"
                else f"{position}はもう{name}（{kind_name}）です。"
            )
            others = [row for row in matching if row != edge]
            if others:
                names = [title(row, data, lang) for row in others]
                if lang == "en":
                    note += f" {', '.join(names)} {'is' if len(names) == 1 else 'are'} also {kind_name}, but stays in the {_part_of_day(others[0], lang)} because of travel and opening hours."
                else:
                    note += f"{'、'.join(names)}も{kind_name}ですが、移動と営業時間の都合で{_part_of_day(others[0], lang)}のままです。"
            return _unchanged_record(run, note)
    return None


def _facility_matches(op, activity, target, data) -> bool:
    """施設属性の依頼（滝・海・散策・景色・水辺・短い体験・屋内）に、この体験が合うか。"""
    if op.kind == "waterfall":
        return bool(re.search(r"滝|\b(?:waterfalls?|falls)\b", activity.title, re.I))
    if op.kind == "sea":
        return bool(near_sea(activity, data))
    if op.kind == "short_walk":
        return not (
            not re.search(r"散策|散歩|遊歩|フットパス|walk", activity.title, re.I)
            or not activity.dmax
            or activity.dmax > 60
        )
    if op.kind == "scenic":
        return bool(data.value_tags.get(activity.id, {}).get("view"))
    if op.kind == "water_break":
        return not (
            not {activity.primary_tag, activity.secondary_tag} & {"water"} or not activity.dmax or activity.dmax > 60
        )
    if op.kind == "shorter":
        return not (
            not target
            or target not in data.activities
            or required_minutes(activity) >= required_minutes(data.activities[target])
        )
    return not (op.kind != "other" and activity.indoor_outdoor != "indoor")


def _facility_candidates(run: _EditRun) -> list:
    """施設属性の依頼で試す体験を、今の行程の最初の場所に近い順（好みがあれば好み順）に並べる。"""
    data, st = run.data, run.st
    anchor = next((data.activities[a].first_site for a in run.old), None)
    candidates = sorted(
        data.activities.values(), key=lambda a: travel_minutes(data, anchor, a.first_site)[0] if anchor else 0
    )
    if st.preferences:
        pref_ctx = PlanContext.build(data, st, run.now, run.weather)
        candidates.sort(
            key=lambda a: -weighted(base_score(a, pref_ctx), 0) * penalty(a, pref_ctx, [], run.shown.mode == "rain")
        )
    return candidates


def _resolve_facility_kind(run: _EditRun, op, target):
    """海沿い・屋内などの施設属性を、実際に入る候補の ID へ解決する。入る場所が無ければ失敗を記録して None。
    戻り値は (op, target, tags)。施設属性で決めた場所は種類の条件で絞り直さないので tags は空。"""
    data, st, shown, old, lang = run.data, run.st, run.shown, run.old, run.lang
    matching = []
    # 「温泉を別のにして」の「別の」は、言った種類（温泉）のままの別の体験（名前で言ったときは、どんな体験でもよい）
    said_tags = (
        mentioned_tags(run.text) if op.kind == "other" and op.op == "replace" and not mentions(run.text, data) else []
    )
    for activity in _facility_candidates(run):
        if activity.id in old or activity.id in {d.id for d in st.dismissed}:
            continue
        if said_tags and not {activity.primary_tag, activity.secondary_tag} & set(said_tags):
            continue
        if not _facility_matches(op, activity, target, data):
            continue
        matching.append(activity)
        trial_spec = EditSpec(
            op=op.op,
            target=target if op.op == "replace" else activity.id,
            with_id=activity.id if op.op == "replace" else None,
            when=op.when,
        )
        trial = prepare(trial_spec, st, shown, data)
        if run.scoped_replace:
            trial.day.include.update(
                {a: row.slot for a, row in old.items() if a != target and row.slot in ("morning", "afternoon")}
            )
        if op.kind == "sea":
            trial.day.edit_area = data.site_of(activity).area
        candidate = engine.plan(trial, run.now, run.weather, data=data, lang=lang)
        if edit_satisfied(trial_spec, shown, candidate, data):
            op = op.model_copy(
                update={"kind": None, "with_": activity.id}
                if op.op == "replace"
                else {"kind": None, "target": activity.id}
            )
            target = _resolve(run, op.target)
            st.day.edit_area = trial.day.edit_area
            # 施設属性で決めた場所は種類の条件で絞り直さない（「海」が滝・湧水の種類に読まれると温泉が落ちる）
            return op, target, []
    if op.kind == "sea" and matching:
        # 入らない場合も海沿いの名指し操作として扱い、成立を確認した代案だけを示す。
        # 季節・営業で閉じている場所（10月の海水浴場）は名指しにしない（理由が「移動」ではなくなる）。
        sea_ctx = PlanContext.build(data, st, run.now, run.weather)
        open_sea = [a for a in matching if not evaluate(a, sea_ctx, rain_mode=shown.mode == "rain").block]
        if not open_sea:
            run.failures.append({"op": op.op, "reason": "sea_closed"})
            return None
        activity = open_sea[0]
        op = op.model_copy(update={"kind": None, "target": activity.id})
        st.day.edit_area = data.site_of(activity).area
        return op, activity.id, []
    run.failures.append(
        {"op": op.op, "target": target, "reason": "no_shorter" if op.kind == "shorter" else "no_matching_place"}
    )
    return None


def _rejected(run: _EditRun, op, target, tags) -> bool:
    """この操作を読めない・もう満たしている場合に、失敗か「もうそうなっている」の一文を記録して True を返す。"""
    old, lang, failures, already_notes = run.old, run.lang, run.failures, run.already_notes
    if op.kind and op.kind != "one" and not tags and op.op in ("add", "more", "replace"):
        failures.append({"op": op.op, "reason": "unresolved_kind"})
        return True
    if op.kind == "missing_pair":
        failures.append({"op": op.op, "reason": "missing_pair"})
        return True
    if op.kind in (
        "swap_same_period",
        "swap_unresolved",
        "swap_lunch",
    ):  # 「AとBを入れ替えて」：同じ時間帯の中の順番は決められない／2 つともプランに入っていない
        failures.append({"op": op.op, "target": op.target, "with": op.with_, "reason": op.kind})
        return True
    if op.op == "set_lunch" and op.kind in ("longer", "earlier", "local", "light"):
        failures.append({"op": op.op, "reason": "lunch_" + op.kind})
        return True
    if op.op == "fewer" and op.when and not any(row.slot == op.when for row in old.values()):
        already_notes.append(
            "There is no stop in that period to remove." if lang == "en" else "その時間帯には減らす体験がありません。"
        )
        return True
    if op.op == "fewer" and op.kind == "one" and sum(row.slot == op.when for row in old.values()) <= 1:
        already_notes.append(
            "There is already at most one afternoon stop." if lang == "en" else "午後の立ち寄りはすでに1か所以下です。"
        )
        return True
    if op.op == "move" and op.when and target in old:
        slots_in_order = sorted(old.values(), key=lambda x: int(x.start.replace(":", "")))
        last = slots_in_order[-1].activity_id == target
        if period(old[target], "en") == op.when and (
            last or not re.search(r"最後|後回し|\b(?:last|at the end)\b", run.text, re.I)
        ):
            # もう望みの時間帯（と最後）にあるなら、直さずにそう言う（行き止まりの拒否文にしない）
            slot = old[target]
            name = title(slot, run.data, lang)
            label = op.when if lang == "en" else {"morning": "午前", "afternoon": "午後", "evening": "夕方"}[op.when]
            already_notes.append(
                (
                    f"{name} is already in the {label} ({slot.start}–{slot.end})"
                    + (", as the last stop." if last else ".")
                )
                if lang == "en"
                else f"{name}はもう{label}（{slot.start}〜{slot.end}）に入っています"
                + ("。最後の立ち寄りです。" if last else "。")
            )
            return True
    if (
        op.op == "move" and target and target not in old and op.when
    ):  # プランに入っていない体験を「午後に移して」：移すものが無い（時刻の読み取りの失敗にしない）
        failures.append({"op": op.op, "target": target, "reason": "move_not_in_plan"})
        return True
    if op.op == "move" and not op.when:
        failures.append({"op": op.op, "reason": "missing_period"})
        return True
    if op.op == "replace" and not _resolve(run, op.with_) and not (mentioned_tags(op.with_ or "") or tags):
        failures.append({"op": op.op, "reason": "unresolved_replacement"})
        return True
    return False


def _set_condition(run: _EditRun, applied: Applied, k, value) -> bool:
    """時刻の条件を 1 つ状態へ反映する（apply_time_texts に渡す act）。反映できなければ False。"""
    if k == "end_time" and run.consent:
        run.st.day.evening_until = min(value, 1290)
    try:
        run.st = apply_action(
            run.st,
            PlanAction(kind="set_condition", key=k, value=value),
            today=run.now.date(),
            data=run.data,
            current_area=run.shown.area.id if run.shown.area else None,
            current_slots={},
        ).state
        if k == "end_time" and run.consent:
            run.st.conditions.end_time.value = min(value, 1290)
        applied.state = run.st
        return True
    except ValueError:
        return False


def _time_condition(run: _EditRun, op) -> bool:
    """出発・帰りの時刻の操作を条件へ反映する。読めない・変わらないときは失敗を記録して False。"""
    now, lang, text = run.now, run.lang, run.text
    key = "start" if op.op == "set_start" else "end"
    applied = Applied(state=run.st)
    time_phrase = op.time or text
    resolved_time = parse_time_text(time_phrase, sun_times(run.st.conditions.visit_date.value or now.date()))
    if key == "end" and resolved_time and resolved_time[1] is None and resolved_time[0] is not None:
        time_phrase = "until " + clock(resolved_time[0])
    day_args: dict[str, Any] = {key + "_text": time_phrase}
    apply_time_texts(
        PlanDayArgs(**day_args),
        applied,
        now.date(),
        now.hour * 60 + now.minute,
        lambda k, value: _set_condition(run, applied, k, value),
        lang=lang,
    )
    if applied.warnings and any(x.startswith("start_time:") for x in applied.dropped):
        run.failures.append({"op": op.op, "reason": "start_early"})
        return False
    # 「9時から14時にして」「午前中だけ」は出発と終了の両方を言う。言われた側のうち変わったものを直しとして数える
    said = {key, *(k for k, v in zip(("start", "end"), resolved_time or (None, None)) if v is not None)}
    changed = {
        k: getattr(run.st.conditions, k + "_time").value
        for k in ("start", "end")
        if k in said
        and getattr(run.st.conditions, k + "_time").value is not None
        and getattr(run.st.conditions, k + "_time").value != getattr(run.shown.plan_state.conditions, k + "_time").value
    }
    if not changed:
        run.failures.append({"op": op.op, "reason": "unresolved_or_unchanged_time"})
        return False
    if op.op == "extend_evening" and op.target:
        run.included = {a: "any" for a in op.target.split(",") if a in run.data.activities}
    for k, value in changed.items():
        if k == "end":
            run.st.day.evening_until = (
                value if value > PlanContext.build(run.data, run.st, now, run.weather).base_end else None
            )
        run.time_notes.append(
            (f"Set departure to {clock(value)}." if k == "start" else f"Set return to {clock(value)}.")
            if lang == "en"
            else (f"出発を{clock(value)}にしました。" if k == "start" else f"帰りを{clock(value)}までにしました。")
        )
    return True


def _extend_evening_spec(run: _EditRun, op):
    """時刻のない「遅くなってもいい」。許可だけでは新しい体験を足さない。(続けるか, 試す操作) を返す。"""
    if not re.search(r"もっと|入れて|足して|寄りたい|追加|\b(?:more|add|visit)\b", run.text, re.I) and not any(
        x.op in ("more", "add") for x in run.ops
    ):
        run.st.day.evening_until = 1290
        run.valid.append(op)
        return False, None
    if any(x.op == "more" for x in run.ops):
        run.valid.append(op)
        return False, None
    return True, EditSpec(op="add_one")


def _single_fewer_spec(run: _EditRun, op):
    """1 か所しかないときの「減らす」。短いコースがあれば短くし、無ければ失敗にする。"""
    aid = next(iter(run.old))
    activity = run.data.activities[aid]
    if activity.dmin and activity.dmax and activity.dmin < activity.dmax and aid not in run.st.day.short_activities:
        return True, EditSpec(op="shorten", target=aid)
    run.failures.append({"op": op.op, "reason": "single_stop"})
    return False, None


def _fewer_spec(run: _EditRun, op):
    """複数あるときの「減らす」。名指しや選んだ体験を残し、後ろの時間帯から外す。"""
    st, old, data = run.st, run.old, run.data
    protected = set(st.day.edit_protected or []) | set(st.pinned.values())
    removable = sorted(
        old,
        key=lambda a: (
            a in protected,
            not bool(re.search(r"散策|散歩|遊歩|フットパス|walk", data.activities[a].title, re.I))
            if op.kind == "relaxed"
            else False,
            -int(old[a].start.replace(":", "")),
        ),
    )
    in_period = [a for a in removable if not op.when or old[a].slot == op.when]
    removable = [a for a in in_period if a not in protected or len(old) == 1][: (op.count or 1)]
    if not removable and len(old) > 1:
        # 残りがどれも名指しの場所（「主な体験はこの2か所」）でも、減らす依頼は通す。カードで選んだ
        # 体験（pinned）は残し、名指しの中では後の時間帯のもの（終わりの側）から外す
        card = set(st.pinned.values()) | {a for a, s in old.items() if s.pinned}
        removable = [a for a in in_period if a not in card][: min(op.count or 1, len(old) - 1)]
    if not removable:
        run.failures.append({"op": op.op, "reason": "pinned"})
        return False, None
    for aid in removable:
        run.included.pop(aid, None)
    return True, EditSpec(op="keep", keep=list(run.included))


def _named_spec(run: _EditRun, op, target, tags):
    """場所を名指しした追加・外す・替える・移すの操作と、残す体験の表への反映。"""
    spec = EditSpec(
        op=op.op,
        target=target,
        with_id=_resolve(run, op.with_),
        tags=mentioned_tags(op.with_ or "") or tags,
        when=op.when,
    )
    if op.op in ("remove", "replace"):
        run.included.pop(target, None)
    if op.op in ("add", "move"):
        run.included[target] = op.when or "any"
    if spec.with_id:
        run.included[spec.with_id] = op.when or "any"
        run.st.day.edit_protected.append(spec.with_id)
    if op.op == "add":
        run.st.day.edit_protected.append(target)
    return spec


def _lunch_op(run: _EditRun, op) -> None:
    """お昼の操作を条件へ反映して valid に積む。読めないお昼の名前は失敗にする。"""
    st, data, lunch = run.st, run.data, run.lunch
    st.day.lunch_skip = False
    spot = lunch.spot_id if op.target == "L" and lunch else op.target if op.target in data.lunch_spots else None
    if not spot and op.target:
        spot = next(
            (
                x.id
                for x in data.lunch_spots.values()
                if any(op.target.casefold() in name.casefold() for name in x.name.values())
            ),
            None,
        )
    if op.target and op.target != "packed" and not spot:
        run.failures.append({"op": op.op, "reason": "unresolved_lunch"})
        return
    if (
        spot and lunch and spot == lunch.spot_id and op.target != "L"
    ):  # お昼をもうその場所にしている：組み直さず（体験の並びを動かさず）、そう言う
        run.already_notes.append(t("edit.lunch_already", run.lang, name=lunch.name))
        return
    if op.target == "packed":
        st.day.lunch_packed = True
        st.day.lunch_spot = None
    if spot:
        st.day.lunch_spot = spot
    elif not lunch:
        st.day.lunch_search_extra = 30
    run.valid.append(op)


def _spec_for_op(run: _EditRun, op, target, tags):
    """操作の種類ごとに、組み直しで試す操作（EditSpec）を作る。
    戻り値は (共通の後処理へ進むか, spec)。False のときは失敗の記録か valid への追加までこの中で済んでいる。"""
    old = run.old
    if op.op in ("set_start", "set_end") or (op.op == "extend_evening" and op.time):
        return _time_condition(run, op), None
    if op.op == "extend_evening":
        return _extend_evening_spec(run, op)
    if op.op == "fewer" and len(old) == 1:
        return _single_fewer_spec(run, op)
    if op.op == "fewer":
        return _fewer_spec(run, op)
    if op.op == "keep_only":
        keep = [_resolve(run, v.strip(), allow_kind=True) for v in (op.target or "").split(",")]
        keep = [a for a in keep if a]
        if keep:
            run.included = dict.fromkeys(keep, "any")
            return True, EditSpec(op="keep", keep=keep)
        return True, None
    if op.op == "more" or (op.op == "add" and not target and tags):
        return True, EditSpec(op="add_one", tags=tags, when=op.when)
    if op.op == "remove" and target and target not in old:
        run.st.dismissed = [x for x in run.st.dismissed if x.id != target] + [Dismissed(id=target)]
        name = title(Named(target, run.data.activities[target].title), run.data, run.lang)
        run.already_notes.append(
            f"{name} is not in the current plan. I will leave it out in this conversation."
            if run.lang == "en"
            else f"{name}は今のプランに入っていません。この会話では入れないようにしますね。"
        )
        return False, None
    if op.op in ("add", "remove", "replace", "move") and target:
        return True, _named_spec(run, op, target, tags)
    if op.op == "set_lunch":
        _lunch_op(run, op)
        return False, None
    return True, None


def _commit_spec(run: _EditRun, op, spec) -> None:
    """試す操作を状態へ反映し、組み直しの対象（specs）に積む。"""
    run.st = prepare(spec, run.st, run.shown, run.data)
    st = run.st
    if op.op == "fewer":
        for dismissed in st.dismissed:
            if dismissed.id in run.old and dismissed.id not in spec.keep:
                dismissed.automatic = True
    if spec.op == "add_one" and (op.count or 1) > 1:
        for _ in range((op.count or 1) - 1):
            run.st = prepare(spec, run.st, run.shown, run.data)
    if spec.op == "keep":
        run.included = dict(run.st.day.include)
    run.specs.append((op, spec))


def _apply_op(run: _EditRun, op) -> None:
    """操作を 1 つ読み、組み直す内容（specs）・成立した操作（valid）・失敗（failures）・「もうそうなっている」の文へ振り分ける。"""
    if op.op == "remove" and not op.target and op.kind in run.absent_kinds:
        return
    tags = [x for x in (op.kind or "").split(",") if x in _TAG_KINDS] or mentioned_tags(op.kind or "")
    target = _resolve(run, op.target, allow_kind=True)
    if op.op in ("add", "replace") and (
        op.kind in _FACILITY_KINDS or (op.kind and re.search(r"屋内|室内|\bindoor(?:s)?\b", op.kind, re.I))
    ):
        # 海沿い・屋内などの施設属性は、実際に入る候補のIDへ解決する。
        resolved = _resolve_facility_kind(run, op, target)
        if resolved is None:
            return
        op, target, tags = resolved
    if _rejected(run, op, target, tags):
        return
    proceed, spec = _spec_for_op(run, op, target, tags)
    if not proceed:
        return
    if spec:
        _commit_spec(run, op, spec)
    elif op.op not in _TIME_OPS:
        run.failures.append({"op": op.op, "reason": "unresolved_target"})
        return
    run.valid.append(op)


def _apply_ops(run: _EditRun) -> None:
    """時刻の変更を先に、内容はまとめて一度だけ組む。"""
    for op in sorted(run.ops, key=lambda o: o.op not in _TIME_OPS):
        _apply_op(run, op)


def _retry_with_readers(run: _EditRun) -> PlanPayload | None:
    """LLM の操作が 1 つも成り立たず、文から読んだ操作が別にあるときは、そちらでやり直す。"""
    if not run.valid and run.ops and (fallback := ops_from_text(run.text, run.turn)) and fallback != run.ops:
        return run_plan_edit(fallback, run.turn, run.settings, user_text=run.text)
    return None


def _decide_flags(run: _EditRun) -> None:
    """成立した操作（valid）から、お昼の依頼・景色のお昼・「もっと」を決める。_apply_ops のあと、以降の段より前に行う。"""
    run.lunch_requested = any(o.op == "set_lunch" for o in run.valid)
    run.scenic_lunch = run.lunch_requested and bool(re.search(r"景色|scenic|view", run.text, re.I))
    run.wants_more = any(o.op in ("more", "add") for o in run.valid)


def _kind_removed(run: _EditRun) -> set[str]:
    """利用者が名前でなく種類で外した（「温泉を外して」）体験の種類のうち、同じ文で入れたいと言っていないもの。"""
    data, ctx = run.data, run.ctx
    kinds: set[str] = set()
    wanted: set[str] = set()
    for clause in re.split(CLAUSES, unicodedata.normalize("NFKC", run.text).casefold()):
        if removal_requested(clause, data):
            if not mentions(clause, data, ctx):
                kinds.update(mentioned_tags(clause))
        else:
            wanted.update(mentioned_tags(clause))
    wanted.update(x for o in run.valid if o.op in ("add", "more") for x in (o.kind or "").split(","))
    return kinds - wanted


def _exclude_same_kind(run: _EditRun) -> None:
    """種類で外して別のものを入れるとき、組み直しの空きに、外した種類の別の体験を自動で足さない（この編集の組み直しの間だけ）。"""
    if not any(o.op in ("add", "more") for o in run.valid):
        return
    removed = {a for o in run.valid if o.op == "remove" and (a := _resolve(run, o.target)) in run.old}
    kinds = _kind_removed(run) & {
        x for a in removed for x in (run.data.activities[a].primary_tag, run.data.activities[a].secondary_tag)
    }
    if not kinds:
        return
    named = set(run.old) | set(run.included) | {d.id for d in run.st.dismissed}
    run.kind_excluded = {
        a.id for a in run.data.activities.values() if a.id not in named and {a.primary_tag, a.secondary_tag} & kinds
    }
    run.st.dismissed = [
        *run.st.dismissed,
        *(Dismissed(id=a) for a in sorted(run.kind_excluded)),
    ]  # automatic にしない（先ほど外した体験を戻す案に出さない）


def _rebuild_without_unplaceable(run: _EditRun) -> None:
    """外して名指しで入れる・名指しの体験に替える依頼で、入れたい体験が入らなかった（季節外など）とき、その空きに頼んでいない体験を足さない。
    入れたい体験を除き、外すだけの依頼と同じに、残る体験の数を保って組み直す（入らない理由は _say_what_was_dropped が言う）。"""
    st, old = run.st, run.old
    wanted = {o.target for o in run.valid if o.op == "add"} | {
        _resolve(run, o.with_) for o in run.valid if o.op == "replace"
    }
    missing = {a for a in wanted if a in run.included and a not in old} - set(activities(run.result))
    if (
        not missing
        or run.result.status != "ok"
        or not any(o.op in ("remove", "replace") for o in run.valid)
        or any(o.op == "more" for o in run.valid)
    ):
        return
    st.day.include = {a: slot for a, slot in run.included.items() if a not in missing}
    st.day.counts = {p: sum(old[a].slot == p for a in st.day.include if a in old) for p in ("morning", "afternoon")}
    st.day.addon = None
    rebuilt = engine.plan(st, run.now, run.weather, data=run.data, lang=run.lang)
    if rebuilt.status == "ok":
        run.result = rebuilt


def _first_build(run: _EditRun) -> None:
    """成立した操作をまとめて 1 回組み、最初の result を作る（時刻だけの変更は条件だけを更新する）。"""
    st, old, shown, ops, lang = run.st, run.old, run.shown, run.ops, run.lang
    st.day.include = run.included
    run.requested_removals = set(old) - set(run.included)
    if any(
        o.op in ("add", "more") for o in run.valid
    ):  # 外して入れる操作では、組み直しの空きに外した体験が戻らないよう、外したものを却下にする
        removed = {a for o in run.valid if o.op == "remove" and (a := _resolve(run, o.target)) in old}
        st.dismissed = [x for x in st.dismissed if x.id not in removed] + [Dismissed(id=a) for a in sorted(removed)]
        _exclude_same_kind(run)
    if any(o.op in ("fewer", "remove", "keep_only") for o in run.valid) and not any(
        o.op in ("more", "add") for o in run.valid
    ):
        st.day.counts = {p: sum(old[a].slot == p for a in run.included if a in old) for p in ("morning", "afternoon")}
        st.day.addon = None
    run.stable = (
        bool(run.valid)
        and all(o.op in ("set_start", "set_end") or (o.op == "extend_evening" and not o.target) for o in run.valid)
        and not run.specs
    )
    if run.stable:
        st.day.keep_only = list(old)
        # 保持候補は必須条件にしない。新しい時間に入らない分は外せる。
        st.day.include = {}
    if unchanged_time_reply(shown, shown, ops, lang):
        # 既に間に合う行程を組み直すと、滞在時間などまで変わり得る。条件だけを更新する。
        run.result = shown.model_copy(deep=True)
        run.result.plan_state.conditions = st.conditions.model_copy(deep=True)
        run.result.plan_state.day.evening_until = st.day.evening_until
    else:
        run.result = (
            engine.plan(st, run.now, run.weather, data=run.data, lang=lang)
            if run.valid
            else shown.model_copy(deep=True)
        )
        _rebuild_without_unplaceable(run)


def _rebuild_keeping_chosen(run: _EditRun):
    """時間に収まる利用者の選択を優先し、収まらない体験を外して組み直せた行程を返す（無ければ None）。"""
    st, shown, lang = run.st, run.shown, run.lang
    included = run.included
    chosen = set(st.pinned.values()) | set(st.day.edit_protected or [])
    priorities = sorted(included, key=lambda a: a not in chosen)
    subsets = [kept for size in range(len(priorities), -1, -1) for kept in combinations(priorities, size)]
    subsets.sort(key=lambda kept: (-len(set(kept) & chosen), -len(kept)))
    for kept in subsets:
        for area in (shown.area.id if shown.area else None, None):
            trial = st.model_copy(deep=True)
            trial.day.include = {a: included[a] for a in kept}
            trial.pinned = {p: a for p, a in trial.pinned.items() if a in kept}
            trial.day.counts = {}
            trial.day.edit_area = area
            candidate = engine.plan(trial, run.now, run.weather, data=run.data, lang=lang)
            if candidate.status == "ok" and activities(candidate) and set(kept) <= set(activities(candidate)):
                return candidate
    return None


def _fit_time_change(run: _EditRun) -> None:
    """時刻を変えて行程が収まらなくなったとき、体験を外して組み直す（選んだものは最後まで残す）。"""
    result = run.result
    if run.time_notes and (
        result.status != "ok" or not activities(result) or not set(run.included) <= set(activities(result))
    ):
        rebuilt = _rebuild_keeping_chosen(run)
        if rebuilt:
            run.result = rebuilt
            run.time_removals = set(run.old) - set(activities(rebuilt))
    if run.result.status != "ok" and run.time_notes:
        st, old = run.st, run.old
        protected = set(st.pinned.values()) | set(st.day.edit_protected or [])
        for aid in sorted(
            run.included, key=lambda a: (a in protected, -int(old[a].start.replace(":", "")) if a in old else 0)
        ):
            if aid in protected:
                continue
            st.day.include.pop(aid, None)
            run.result = engine.plan(st, run.now, run.weather, data=run.data, lang=run.lang)
            if run.result.status == "ok":
                break


def _lunch_options(run: _EditRun) -> None:
    """お昼の依頼（lunch_requested）で、行程の途中で寄れるお昼の場所を最大 2 つ試して、選べる案（options）にする。
    先頭の案で result を差し替えることがある。"""
    st, data, lunch, lang = run.st, run.data, run.lunch, run.lang
    if not run.lunch_requested:
        return
    anchor = next((data.activities[a].first_site for a in run.old), None)
    ranked = sorted(
        data.lunch_spots.values(), key=lambda x: travel_minutes(data, anchor, x.site_id)[0] if anchor else 0
    )
    if run.scenic_lunch:
        ranked = [
            x
            for x in ranked
            if x.value_tags.get("view", 0) or re.search(r"景色|眺|展望|海|view|scen", str(x.experience), re.I)
        ]
    current_scenic = run.scenic_lunch and lunch and any(x.id == lunch.spot_id for x in ranked)
    for spot in ranked:
        if lunch and spot.id == lunch.spot_id:
            continue
        trial = st.model_copy(deep=True)
        trial.day.lunch_spot = spot.id
        trial.day.lunch_search_extra = 30
        candidate = engine.plan(trial, run.now, run.weather, data=data, lang=lang)
        found = next((s.lunch for s in candidate.slots if s.lunch and s.lunch.spot_id == spot.id), None)
        if (
            candidate.status != "ok"
            or not found
            or not set(run.included) <= set(activities(candidate))
            or not on_route(candidate, spot, PlanContext.build(data, trial, run.now, run.weather))
        ):
            continue
        run.options.append((found.name or spot.id, EditSpec(op="lunch", target=spot.id)))
        if (run.scenic_lunch and not current_scenic and len(run.options) == 1) or (
            not lunch and not any(s.lunch and s.lunch.spot_id for s in run.result.slots)
        ):
            run.result = candidate
        if len(run.options) >= 2:
            break
    if not run.options:
        run.options.append(
            ("Bring a packed lunch" if lang == "en" else "お弁当を持っていく", EditSpec(op="lunch", target="packed"))
        )
    if not run.specs and not run.time_notes:
        selected_lunch = next(
            (s.lunch for s in run.result.slots if s.lunch and (s.lunch.spot_id or s.lunch.packed)), None
        )
        explicit_lunch = next((o for o in run.valid if o.op == "set_lunch" and o.target), None)
        if not selected_lunch or (lunch and not explicit_lunch and (not run.scenic_lunch or current_scenic)):
            run.result = run.shown.model_copy(deep=True)


def _base_for(run: _EditRun, spec):
    """spec の成立を確かめる基準の行程（追加・移動・延長・短縮は、外す体験を除いた行程）。"""
    return run.baseline if spec.op in ("add", "add_one", "move", "extend", "shorten") else run.shown


def _satisfied(run: _EditRun, spec, after) -> bool:
    return edit_satisfied(spec, _base_for(run, spec), after, run.data)


def _make_baseline(run: _EditRun) -> None:
    """外す体験を除いた表示中の行程（baseline）を作る。included が確定した（_fit_time_change のあと）で行う。"""
    run.baseline = run.shown.model_copy(deep=True)
    run.baseline.slots = [s for s in run.baseline.slots if not s.activity_id or s.activity_id in run.included]
    removed = set(run.old) - set(run.included)
    if removed:
        # 体験を抜いただけの写しは、帰着・出発の時刻が元のまま（足す頼みが入らず、この行程を返すとき、外したのに帰着が古い）。外すだけで組み直した行程にする
        trial = run.st.model_copy(deep=True)
        trial.day.want_tags = list(run.shown.plan_state.day.want_tags)  # 足す頼みの種類は入れない（外すだけ）
        trial.day.include = dict(run.included)
        trial.day.counts = {
            p: sum(run.old[a].slot == p for a in run.included if a in run.old) for p in ("morning", "afternoon")
        }
        trial.day.addon = None
        rebuilt = engine.plan(trial, run.now, run.weather, data=run.data, lang=run.lang)
        if rebuilt.status == "ok" and set(activities(rebuilt)) == set(activities(run.baseline)):
            run.baseline = rebuilt


def _more_with_consent(run: _EditRun) -> None:
    """複数追加は、昼に一つ入っただけでも残りを同意済みの夕方まで試す。"""
    st, data, lang = run.st, run.data, run.lang
    baseline = run.baseline
    requested_more = sum(o.count or 1 for o in run.valid if o.op == "more")
    if run.consent and requested_more and len(activities(run.result)) < len(activities(baseline)) + requested_more:
        trial = st.model_copy(deep=True)
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        candidate = engine.plan(trial, run.now, run.weather, data=data, lang=lang)
        if (
            candidate.status == "ok"
            and set(activities(baseline)) <= set(activities(candidate))
            and len(activities(candidate)) > len(activities(run.result))
            and candidate.return_leg
        ):
            h, m = map(int, candidate.return_leg.time.split(":"))
            until = ((h * 60 + m + 9) // 10) * 10
            trial.day.evening_until = until
            trial.conditions.end_time.value = until
            verified = engine.plan(trial, run.now, run.weather, data=data, lang=lang)
            if verified.status == "ok" and set(activities(candidate)) <= set(activities(verified)):
                run.result = verified


def _verify_specs(run: _EditRun) -> None:
    """追加が入らなければ既存の延長試行を使う。同意がある場合だけ自動で採用する。"""
    st, shown, data, lang = run.st, run.shown, run.data, run.lang
    baseline = run.baseline
    for op, spec in run.specs:
        if spec.op in ("add_one", "add", "move") and (
            not _satisfied(run, spec, run.result) or (spec.op == "add" and spec.target in run.old)
        ):
            outcome = run_edit(spec, st, _base_for(run, spec), run.now, run.weather, data, lang)
            run.options = outcome.options
            run.refusal_text = re.sub(r"\.([A-Z])", r". \1", outcome.text) if lang == "en" else outcome.text
            extension = next((s for _, s in run.options if s and s.op == "extend"), None)
            if run.consent and extension:
                outcome = run_edit(extension, st, _base_for(run, spec), run.now, run.weather, data, lang)
            candidate = outcome.payload
            if all(_satisfied(run, other, candidate) for _, other in run.specs if other.op != "add_one"):
                run.result = candidate
            elif outcome.status != "applied" and run.result.status != "ok" and not run.time_notes:
                # 名指しの追加が入らないときは、まとめて組んだ失敗の行程（no_plan）で一般の拒否文に
                # 置き換えない。その場所の理由（「丸池様は今の時間では入りません」）と確かめた案を残す。
                run.result = shown.model_copy(deep=True)
        if not _satisfied(run, spec, run.result) or (
            spec.op == "add_one" and len(activities(run.result)) - len(activities(baseline)) < (op.count or 1)
        ):
            run.failures.append({"op": op.op, "reason": "time_window_or_gate"})
    # あとの頼みの案（足す）で行程が差し替わったとき、途中の行程（空）で「成立しない」と数えた頼み（外した）は、最後に採った行程で成立している。失敗に残さない
    settled = {
        op.op
        for op, spec in run.specs
        if _satisfied(run, spec, run.result)
        and not (spec.op == "add_one" and len(activities(run.result)) - len(activities(baseline)) < (op.count or 1))
    }
    run.failures = [f for f in run.failures if not (f["reason"] == "time_window_or_gate" and f["op"] in settled)]


def _guard_result(run: _EditRun) -> None:
    """成立済みの行程を失敗した組み直しで置き換えない。地域が変わる・組めないときは表示中の行程のままにする。"""
    shown = run.shown
    run.guarded = guard_rebuild(
        shown,
        run.result,
        run.st,
        run.now,
        run.weather,
        run.data,
        run.lang,
        allowed_removals=run.requested_removals | run.time_removals,
        timed=bool(run.time_notes) or any(o.op in _TIME_OPS for o in run.ops),
    )
    if run.guarded:
        run.result = run.guarded.payload
        run.refusal_text = run.guarded.text
        run.options = run.guarded.options
        run.failures += [{"op": o.op, "reason": "no_feasible_plan"} for o in run.valid]
    if run.result.status != "ok" or (
        shown.area and run.result.area and shown.area.id != run.result.area.id and not run.time_notes
    ):
        run.result = shown.model_copy(deep=True)
        run.failures += [{"op": o.op, "reason": "no_feasible_plan"} for o in run.valid]


def _keep_lunch_nearby(run: _EditRun) -> None:
    """元のお昼だけが営業時間・移動に合わなくなったら、体験を保持して近くを探す。"""
    result = run.result
    if run.lunch and result.status == "ok" and not any(s.lunch and s.lunch.spot_id for s in result.slots):
        alternate = result.plan_state.model_copy(deep=True)
        alternate.day.lunch_spot = None
        alternate.day.lunch_search_extra = 30
        candidate = engine.plan(alternate, run.now, run.weather, data=run.data, lang=run.lang)
        if (
            candidate.status == "ok"
            and set(activities(result)) <= set(activities(candidate))
            and any(s.lunch and s.lunch.spot_id for s in candidate.slots)
        ):
            run.result = candidate


def _slot_signature(plan: PlanPayload) -> list:
    """行程が変わったかを比べるための、枠ごとの（体験・時刻・お昼）の並び。"""
    return [(s.activity_id, s.start, s.end, (s.lunch.spot_id, s.lunch.packed) if s.lunch else None) for s in plan.slots]


def _change_summary(run: _EditRun) -> None:
    """変えた内容（短縮・変更の説明・帰りの延長）を reply に足す。"""
    shown, result, data, lang, old, specs = run.shown, run.result, run.data, run.lang, run.old, run.specs
    shortened = next(
        (spec.target for _, spec in specs if spec.op == "shorten" and spec.target in activities(result)), None
    )
    if shortened:
        slot = activities(result)[shortened]
        run.reply += (
            f"Shortened {title(slot, data, lang)} to {data.activities[shortened].dmin} minutes."
            if lang == "en"
            else f"{title(slot, data, lang)}を{data.activities[shortened].dmin}分の短いコースにしました。"
        )
    elif set(activities(result)) != set(old) or (not run.time_notes and not run.lunch_requested):
        run.reply += (" " if run.reply and lang == "en" else "") + describe_change(
            shown,
            result,
            data,
            lang,
            "remove" if any(o.op in ("remove", "fewer") for o in run.valid) else "time" if run.time_notes else None,
        )
    if (
        result.plan_state.day.evening_until
        and result.plan_state.day.evening_until != shown.plan_state.day.evening_until
        and not any(o.op == "set_end" or (o.op == "extend_evening" and o.time) for o in run.valid)
    ):
        until = result.return_leg.time if result.return_leg else clock(result.plan_state.day.evening_until)
        run.reply = re.sub(
            r"（帰着 [0-9:]+）| \(back at [0-9:]+\)| Back at [0-9:]+\.|帰着は[0-9:]+です。", "", run.reply
        )
        run.reply = (
            f"Extended your return to around {until}. " if lang == "en" else f"帰りを{until}ごろまで延ばしました。"
        ) + run.reply


def _lunch_sentences(run: _EditRun) -> None:
    """お昼がそのまま・替わった・選んだ・お弁当になったことを reply に足す。"""
    result, data, lang, lunch = run.result, run.data, run.lang, run.lunch
    new_lunch = next((s.lunch for s in result.slots if s.lunch and s.lunch.spot_id), None)
    if (
        lunch
        and new_lunch
        and lunch.spot_id == new_lunch.spot_id
        and any(o.op in ("fewer", "remove", "set_lunch") for o in run.valid)
    ):
        run.reply += (
            f" Lunch stays at {data.lunch_spots[lunch.spot_id].name.get(lang, lunch.name)}."
            if lang == "en"
            else f"お昼は{lunch.name}のままです。"
        )
    elif lunch and new_lunch and lunch.spot_id != new_lunch.spot_id:
        run.reply += (
            f" Lunch moved to {new_lunch.name} to fit the route and opening hours."
            if lang == "en"
            else f"お昼は移動と営業時間に合う{new_lunch.name}に替えました。"
        )
    elif new_lunch and any(o.op == "set_lunch" for o in run.valid):
        run.reply += (
            f" Lunch is at {new_lunch.name}, along your route."
            if lang == "en"
            else f"お昼を{new_lunch.name}にしました（行程の途中で寄れます）。"
        )
    if run.lunch_requested and any(s.lunch and s.lunch.packed for s in result.slots) and not new_lunch:
        run.reply += " Lunch will be a packed lunch." if lang == "en" else "お昼はお弁当を持っていく形にしました。"


def _after_sunset_sentence(run: _EditRun) -> None:
    """日の入り後に入る屋内の体験へ注意書きを付ける。"""
    lang = run.lang
    evening = [title(s, run.data, lang) for s in run.result.slots if s.activity_id and s.after_sunset]
    if evening:
        for name in evening:
            if name in run.reply:
                run.reply = run.reply.replace(
                    name, name + (" (indoors, after sunset)" if lang == "en" else "（屋内・日の入り後）"), 1
                )
        if not any(name in run.reply for name in evening):
            run.reply += (
                " After sunset: " + ", ".join(evening) + " (indoors)."
                if lang == "en"
                else "日の入り後の" + "と".join(evening) + "は屋内です。"
            )


def _offer_restore(run: _EditRun, dismissed_night) -> None:
    """同意があるとき、先ほど外した体験を夕方に戻せるなら、その案を質問にして reply に足す。"""
    result, data, lang, now, weather = run.result, run.data, run.lang, run.now, run.weather
    for activity in dismissed_night[:2]:
        restore = EditSpec(op="add", target=activity.id)
        trial = prepare(restore, result.plan_state, result, data)
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        candidate = engine.plan(trial, now, weather, data=data, lang=lang)
        if (
            candidate.status != "ok"
            or not set(activities(result)) < set(activities(candidate))
            or not edit_satisfied(restore, result, candidate, data)
        ):
            continue
        name = title(Named(activity.id, activity.title), data, lang)
        arrival = candidate.return_leg.time if candidate.return_leg else clock(trial.day.evening_until)
        # 確かめた延長時間を操作にも保存する。
        restore = EditSpec(
            op="extend",
            keep=list(activities(candidate)),
            until=int(arrival.split(":")[0]) * 60 + int(arrival.split(":")[1]),
        )
        run.reply = run.reply.replace("ごろまで延ばしました。", "ごろまで延ばして、")
        run.reply = re.sub(
            r"^(Extended your return to around [0-9:]+)\. ([A-Z])", lambda m: m[1] + " and " + m[2].lower(), run.reply
        )
        run.options = [(f"Restore {name}" if lang == "en" else name + "を戻す", restore)]
        result.question = Question(
            kind="edit",
            key="edit",
            text="",
            free_text=False,
            options=[QuestionOption(label=run.options[0][0], action=PlanAction(kind="edit", value=restore.dumps()))],
        )
        run.reply += (
            f" One more stop fits if you restore the removed {name} in the evening (back around {arrival}); restore it?"
            if lang == "en"
            else f"もう1か所は、先ほど外した{name}を夕方に戻せば入ります（帰着 {arrival}ごろ）。戻しますか？"
        )
        break


def _shortfall_note(run: _EditRun) -> None:
    """頼まれたことの一部が入らなかったとき、足せた数と理由（日の入り後の施設・時間の窓）を reply に足す。"""
    result, data, lang, old = run.result, run.data, run.lang, run.old
    context = PlanContext.build(data, result.plan_state, run.now, run.weather)
    added = len(set(activities(result)) - set(old))
    remaining = [
        a
        for a in data.activities.values()
        if a.id not in activities(result) and (not result.area or data.site_of(a).area == result.area.id)
    ]
    night = [
        a
        for a in remaining
        if not evaluate(a, context, rain_mode=result.mode == "rain").block
        and evening_ok(a, context, context.base_end, context.base_end + (a.dmin or 60))
    ]
    dismissed_night = [
        data.activities[d.id]
        for d in result.plan_state.dismissed
        if d.automatic
        and d.id in data.activities
        and evening_ok(
            data.activities[d.id], context, context.base_end, context.base_end + (data.activities[d.id].dmin or 60)
        )
    ]
    if run.consent and dismissed_night:
        _offer_restore(run, dismissed_night)
    elif run.consent and not night:
        run.reply += (
            f" Only {added} "
            + ("stop" if added == 1 else "stops")
            + f" could be added: no other nearby indoor venue is open after sunset ({clock(context.sun.sunset)})."
            if lang == "en"
            else f"日の入り（{clock(context.sun.sunset)}）後に利用できる屋内施設がこの近くにほかに無いため、足せたのは{added}か所です。"
        )
    else:
        run.reply += (
            f" Only {added} "
            + ("stop" if added == 1 else "stops")
            + f" could be added within {clock(context.start)}–{clock(context.end)}, including travel and opening hours."
            if lang == "en"
            else f"移動と営業時間を含めると{clock(context.start)}〜{clock(context.end)}に足せたのは{added}か所です。"
        )


def _free_time_notice(run: _EditRun) -> None:
    """行程が変わって、朝いちばん（出発を動かした直しなら途中も）に新しく 1 時間以上の自由時間の行が入ったら、黙らずに言う。朝いちばんの空きは、出発を遅らせる案も添える（出発は変えない）。"""
    result, shown, lang = run.result, run.shown, run.lang
    if not run.changed:
        return
    before = {(s.start, s.end) for s in shown.slots if s.kind == "free"}
    moved_start = any(
        o.op == "set_start" for o in run.valid
    )  # 出発を動かした直しは、途中の空きも言う。それ以外は朝いちばん（先頭）の空きだけ
    new = [
        (i, s)
        for i, s in enumerate(result.slots)
        if s.kind == "free"
        and (s.start, s.end) not in before
        and minutes(s.end) - minutes(s.start) >= 60
        and (i == 0 or moved_start)
    ]
    for index, row in new[:1]:
        text = (
            f"{row.start}–{row.end} is free time." if lang == "en" else f"{row.start}〜{row.end}は自由時間になります。"
        )
        if index == 0 and result.departure:
            later = clock(minutes(result.departure.time) + minutes(row.end) - minutes(row.start))
            text += (
                f' If you leave at {later} instead, the gap goes away (say "Leave at {later}").'
                if lang == "en"
                else f"出発を{later}にすれば空きはなくなります（「出発を{later}にして」と送ってください）。"
            )
        run.reply += (" " if run.reply and lang == "en" else "") + text


def _reply_for_change(run: _EditRun) -> None:
    """行程が変わったときの reply の続き（変更・お昼・日の入り・入らなかった分）。"""
    _change_summary(run)
    _lunch_sentences(run)
    _after_sunset_sentence(run)
    if any(
        f["op"] in ("more", "add", "add_one") for f in run.failures
    ):  # 足す頼みが入らなかったときだけ（出発を戻す・お昼の頼みの失敗に「足せたのは0か所」と言わない）
        _shortfall_note(run)


def _reply_for_refusal(run: _EditRun) -> None:
    """行程が変わらなかったときの reply と、選べる案の質問を作る。result は表示中の行程の写しに差し替える。"""
    shown, data, lang, lunch, options = run.shown, run.data, run.lang, run.lunch, run.options
    run.reply = failure_text(run.failures, shown, data, run.now, run.weather, lang)
    if run.refusal_text:
        run.reply = run.refusal_text + (" Choose an option below." if lang == "en" else "下の候補から選べます。")
    if any(o.op == "set_lunch" for o in run.valid):
        run.reply = (
            (
                f"Lunch is already at {data.lunch_spots[lunch.spot_id].name.get(lang, lunch.name)}."
                if lang == "en"
                else f"お昼は{lunch.name}です。"
            )
            if lunch
            else (
                "No reachable lunch spot is open in this window. You can bring a packed lunch."
                if lang == "en"
                else "この時間に寄れるお昼の場所がないため、お弁当を持っていく案があります。"
            )
        )
    if run.lunch_requested and lunch:
        spot = data.lunch_spots[lunch.spot_id]
        name = spot.name.get(lang, lunch.name)
        reason = spot.experience.get(lang, "")
        reason = (reason or "").strip().rstrip("。.")
        run.reply = (
            f"Lunch stays at {name}" + (f" ({reason})" if reason else "") + "."
            if lang == "en"
            else f"お昼は{name}のままです" + (f"（{reason}）" if reason else "") + "。"
        )
    if run.lunch_requested and not any(spec and spec.target != "packed" for _, spec in options):
        run.reply += (
            " No other reachable experience lunch spot was found nearby; you can bring a packed lunch."
            if lang == "en"
            else "この近くで体験と結びついたお昼の場所はほかに見つかりませんでした（お弁当を持っていく案もあります）。"
        )
    run.result = shown.model_copy(deep=True)
    run.result.question = Question(
        kind="edit",
        key="edit",
        text="",
        free_text=False,
        options=[
            QuestionOption(
                label=label,
                action=PlanAction(kind="edit", value=s.dumps()) if s else PlanAction(kind="skip_question", key="edit"),
            )
            for label, s in options
        ]
        or [
            QuestionOption(
                label="Keep as is" if lang == "en" else "このままで",
                action=PlanAction(kind="skip_question", key="edit"),
            )
        ],
    )


def _compose_reply(run: _EditRun) -> None:
    """行程が変わったかを決め、時刻の変更の文を土台に、変わった場合・変わらなかった場合の reply を作る。"""
    result, shown, lang = run.result, run.shown, run.lang
    run.time_notes = list(
        dict.fromkeys(run.time_notes)
    )  # 同じ時刻の直しを 2 つの読みで拾っても、同じ文を 2 回言わない（「出発を9:30に、出発を9:30に」）
    run.changed = (
        _slot_signature(result) != _slot_signature(shown)
        or result.plan_state.conditions != shown.plan_state.conditions
        or (run.stable and result.plan_state.day.evening_until != shown.plan_state.day.evening_until)
    )
    if lang == "en":
        run.reply = "; ".join(n.rstrip(".") for n in run.time_notes) + ("." if run.time_notes else "")
    else:
        run.reply = "、".join([*(n.removesuffix("しました。") for n in run.time_notes[:-1]), *run.time_notes[-1:]])
    if run.changed:
        _reply_for_change(run)
    else:
        _reply_for_refusal(run)


def _explicit_lunch_note(run: _EditRun) -> None:
    """お昼の場所を名指しされたのに、その場所に決まらなかったとき、表示中のお昼のままだと言う。"""
    data, lang = run.data, run.lang
    explicit_lunch = next((o for o in run.ops if o.op == "set_lunch" and o.target in data.lunch_spots), None)
    if explicit_lunch:
        selected = next((s.lunch.spot_id for s in run.result.slots if s.lunch and s.lunch.spot_id), None)
        if selected != explicit_lunch.target:
            name = data.lunch_spots[explicit_lunch.target].name.get(lang, explicit_lunch.target)
            run.reply = (
                f"{name} does not fit the current route and opening hours. Lunch stays as shown."
                if lang == "en"
                else f"{name}は今の移動と営業時間に合わないため、お昼は表示中の場所のままです。"
            )


def _question_for_lunch(run: _EditRun) -> None:
    """「もうそうなっている」の文だけを返す場合と、お昼の案を選ぶ質問を決める。"""
    result = run.result
    if run.already_notes and not run.valid:
        run.reply = (" " if run.lang == "en" else "").join(run.already_notes)
        result.question = None
    if run.lunch_requested and run.options and not result.question:
        result.question = Question(
            kind="edit",
            key="edit",
            text="",
            free_text=False,
            options=[
                QuestionOption(label=label, action=PlanAction(kind="edit", value=spec.dumps()))
                for label, spec in run.options
                if spec
            ],
        )


def _offer_removal(run: _EditRun) -> None:
    """何も変えられないとき、実際に成立した最小の削除案を一つ示す。時刻の変更には削除の案を出さない。"""
    result, shown, old, data, lang, st = run.result, run.shown, run.old, run.data, run.lang, run.st
    # 時刻の変更には削除の案を出さない（入らなければ新しい時間で組み直す）。
    # 頼みと関係のない体験を外す案は出さない：替える・移す頼みが成り立たなかったときだけ、その体験自体を外す案を出す。
    if (
        not run.changed
        and result.question
        and all(x.action.kind == "skip_question" for x in result.question.options)
        and len(old) > 1
        and not any(f["reason"] == "no_shorter" for f in run.failures)
        and not run.time_notes
        and not any(o.op in ("set_start", "set_end") for o in run.ops)
    ):
        protected = set(st.pinned.values()) | set(st.day.edit_protected or [])
        for aid in dict.fromkeys(o.target for o in run.valid if o.op in ("replace", "move") and o.target in old):
            if aid in protected:
                continue
            alternative = EditSpec(op="remove", target=aid)
            candidate = engine.plan(
                prepare(alternative, shown.plan_state, shown, data), run.now, run.weather, data=data, lang=lang
            )
            if edit_satisfied(alternative, shown, candidate, data):
                result.question.options.insert(
                    0,
                    QuestionOption(
                        label=t("edit.remove_pick", lang, name=title(old[aid], data, lang)),
                        action=PlanAction(kind="edit", value=alternative.dumps()),
                    ),
                )
                break


def _only_additions(run: _EditRun) -> None:
    """「もっと」だけの依頼には、足す案だけを残す（外す・替える案は出さない）。"""
    result, lang = run.result, run.lang
    if run.wants_more and not any(o.kind or o.target for o in run.ops):
        run.options = [
            (label, spec) for label, spec in run.options if spec and spec.op not in ("remove", "keep", "replace")
        ]
        if result.question:
            result.question.options = [
                o
                for o in result.question.options
                if o.action.kind == "skip_question"
                or (o.action.kind == "edit" and EditSpec.loads(o.action.value).op not in ("remove", "keep", "replace"))
            ]
            if not result.question.options:
                result.question.options = [
                    QuestionOption(
                        label="Keep as is" if lang == "en" else "このままで",
                        action=PlanAction(kind="skip_question", key="edit"),
                    )
                ]


def _tidy_result(run: _EditRun) -> None:
    """result の編集用の一時の値を片付け、英語の文の継ぎ目を整える。"""
    result = run.result
    if run.already_notes:
        result.plan_state.dismissed = run.st.dismissed
    if run.kind_excluded:  # 組み直しのためだけの除外は、「外した体験」に残さない
        result.plan_state.dismissed = [d for d in result.plan_state.dismissed if d.id not in run.kind_excluded]
    result.plan_state.day.edit_area = None
    result.first_ok = False
    if not run.stable:
        result.addon_offer = None
    # 移動・時刻の変更では、外れた理由や帰着の文を省略しない。
    # それ以外の編集は、カード用に問いも含めて最大三文に収める。
    if run.lang == "en":
        run.reply = re.sub(r"\.([A-Z])", r". \1", run.reply)


def _offer_choices(run: _EditRun) -> None:
    """変えられなかったとき、理由の一文のあとに、選べる案を二つまで添える。"""
    if run.changed or run.lunch_requested:
        return
    lang, result = run.lang, run.result
    first = re.split(r"(?<=。)|(?<=\.)\s+", run.refusal_text or run.reply)[0]
    choices = [(label, spec) for label, spec in run.options if spec][:2]
    if choices:
        offer = (
            " You can choose " + " or ".join(label for label, _ in choices) + "."
            if lang == "en"
            else "「" + "」か「".join(label for label, _ in choices) + "」なら選べます。"
        )
        if any(spec.op == "extend" for _, spec in choices):
            # 確かめた延長の時刻があれば、その時刻を言う（「終わりを17:50まで延ばせば入れられます」）。
            until = re.search(r"終わりを([0-9:]+)まで延ばせば|extend the day until ([0-9:]+)", run.refusal_text or "")
            if until:
                offer = (
                    f" Extending the day until {until[2] or until[1]} would make it fit."
                    if lang == "en"
                    else f"終わりを{until[1] or until[2]}まで延ばせば入れられます。"
                ) + offer
            else:
                offer = (
                    " Extending the day would make it fit. " if lang == "en" else "帰りを延ばせば入れられます。"
                ) + offer
        run.reply = first + offer
    else:
        labels = (
            [o.label for o in result.question.options if o.action.kind != "skip_question"] if result.question else []
        )
        run.reply = (
            first
            + (
                (" You can choose " + " or ".join(labels[:2]) + ".")
                if lang == "en"
                else "「" + "」か「".join(labels[:2]) + "」なら選べます。"
            )
            if labels
            else first
        )


def _nothing_more_to_add(run: _EditRun) -> None:
    """「もっと」で何も足せず、案も無いとき、この地域の場所がもう全部入っていると言う。"""
    shown, data, lang = run.shown, run.data, run.lang
    if (
        run.wants_more
        and not run.changed
        and not run.options
        and not run.guarded
        and not any(o.kind or o.target for o in run.ops)
    ):
        context = PlanContext.build(data, run.result.plan_state, run.now, run.weather)
        remaining = [
            a
            for a in data.activities.values()
            if a.id not in run.old
            and (not shown.area or data.site_of(a).area == shown.area.id)
            and not evaluate(a, context, rain_mode=shown.mode == "rain").block
        ]
        if not remaining:
            run.reply = (
                f"All available places in this area already fit within {clock(context.start)}–{clock(context.end)}; there are no more to add."
                if lang == "en"
                else f"この地域で、この時間（{clock(context.start)}〜{clock(context.end)}）に入る場所はもう全部入っています。"
            )


def _sea_reply(run: _EditRun) -> None:
    """海の近くの追加が入らないときは、本当の理由（季節・営業か、時間と移動か）と確かめた案を言う。"""
    lang, data, result, failures = run.lang, run.data, run.result, run.failures
    if not run.changed and any(o.kind == "sea" for o in run.ops):
        first, *tail = re.split(r"(?<=。)|(?<=\.)\s+", run.reply)
        sea_choices = [o.label for o in result.question.options if o.action.kind == "edit"] if result.question else []
        if any(f.get("reason") == "sea_closed" for f in failures):
            head = (
                "Places by the sea are closed for the season or not open on this day."
                if lang == "en"
                else "海の近くの場所は、この時期・この日は季節や営業の条件で入れられません。"
            )
        else:
            head = (
                "A coastal stop does not fit the travel time in this window."
                if lang == "en"
                else "海の近くの場所は、この時間では移動が合いません。"
            )
            sea_target = next(
                (
                    o.target
                    for o in run.valid
                    if o.target in data.activities and near_sea(data.activities[o.target], data)
                ),
                None,
            )
            if sea_target:
                window_ctx = PlanContext.build(data, run.shown.plan_state, run.now, run.weather)
                name = title(Named(sea_target, data.activities[sea_target].name(lang)), data, lang)
                head = (
                    f"{name}, by the sea, does not fit in the current time window ({clock(window_ctx.start)}–{clock(window_ctx.end)})."
                    if lang == "en"
                    else f"海の近くの{name}は、今の時間（{clock(window_ctx.start)}〜{clock(window_ctx.end)}）には入りません。"
                )
        tail = [x.strip() for x in tail if x.strip()]
        if not sea_choices:
            tail = [
                (
                    "No other verified option fits, including a later return or another area; the current plan stays."
                    if lang == "en"
                    else "帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。"
                )
            ]
        run.reply = head + (" " if lang == "en" else "") + (" " if lang == "en" else "").join(tail)


def _guarded_time_reply(run: _EditRun) -> None:
    """時刻の変更で組み直せなかったとき、成立しなかった理由を言い、表示中のプランを残す。"""
    if run.guarded and run.time_notes:
        data, lang, result = run.data, run.lang, run.result
        run.reply = run.guarded.text
        if not result.question or not any(o.action.kind != "skip_question" for o in result.question.options):
            result.question = Question(
                kind="edit",
                key="edit",
                text="",
                options=[
                    QuestionOption(
                        label="Keep as is" if lang == "en" else "このままで",
                        action=PlanAction(kind="skip_question", key="edit"),
                    )
                ],
            )
        if any(o.op == "set_end" for o in run.ops):
            end = clock(run.st.conditions.end_time.value or 0)
            names = (" / ").join(title(row, data, lang) for row in run.old.values())
            run.reply = (
                f"{names} cannot fit before {end}, including travel from the current departure. No shorter itinerary was verified; the displayed plan stays."
                if lang == "en"
                else f"今の出発から{end}までには、移動を含めて{names}が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。"
            )


def _proposal_for(run: _EditRun, activity, single_fewer: bool) -> _Proposal | None:
    """この体験を足す（1 か所だけのときは短い体験へ替える）案が成立するか試す。成立すれば案を返す。"""
    shown, old, data, lang, now, weather = run.shown, run.old, run.data, run.lang, run.now, run.weather
    spec = (
        EditSpec(op="replace", target=next(iter(old)), with_id=activity.id)
        if single_fewer
        else EditSpec(op="add", target=activity.id)
    )
    trial = prepare(spec, shown.plan_state, shown, data)
    trial.day.edit_area = shown.area.id if shown.area else data.site_of(activity).area
    candidate = engine.plan(trial, now, weather, data=data, lang=lang)
    if not edit_satisfied(spec, shown, candidate, data) and run.wants_more:
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        candidate = engine.plan(trial, now, weather, data=data, lang=lang)
        if edit_satisfied(spec, shown, candidate, data) and candidate.return_leg:
            spec = EditSpec(
                op="extend",
                until=minutes(candidate.return_leg.time),
                keep=list(activities(candidate)),
                counts=trial.day.counts,
            )
            replay = run_edit(spec, shown.plan_state, shown, now, weather, data, lang)
            candidate = replay.payload
    shortened_ids = []
    if not single_fewer and not edit_satisfied(spec, shown, candidate, data):
        shortened_ids = [
            a
            for a in old
            if data.activities[a].dmin
            and data.activities[a].dmax
            and data.activities[a].dmin < data.activities[a].dmax
            and a not in shown.plan_state.day.short_activities
        ]
        if shortened_ids:
            trial.day.short_activities = list(dict.fromkeys([*trial.day.short_activities, *shortened_ids]))
            candidate = engine.plan(trial, now, weather, data=data, lang=lang)
            if edit_satisfied(spec, shown, candidate, data) and candidate.return_leg:
                spec = EditSpec(
                    op="extend",
                    until=minutes(candidate.return_leg.time),
                    keep=list(activities(candidate)),
                    short_ids=shortened_ids,
                    counts=trial.day.counts,
                )
                candidate = run_edit(spec, shown.plan_state, shown, now, weather, data, lang).payload
    if not activities(candidate) or not edit_satisfied(spec, shown, candidate, data):
        return None
    name = title(activities(candidate)[activity.id], data, lang)
    duration = required_minutes(activity)
    duration_text = f"{duration // 60}時間" if duration % 60 == 0 else f"{duration}分"
    label = f"{name} ({duration} min)" if lang == "en" else f"{name}（{duration_text}）"
    button = f"Add {name}" if lang == "en" else f"{short_name(name)}を足す"
    lead = ""
    if shortened_ids:
        names = (" and " if lang == "en" else "と").join(title(old[a], data, lang) for a in shortened_ids)
        lead = f"shorten {names}, and add " if lang == "en" else f"{names}を短くして、"
        button = f"Shorten and add {name}" if lang == "en" else f"短くして{short_name(name)}を足す"
    if any(label in p for p in run.recent):
        return None
    return _Proposal(label, spec, button, lead, candidate, shortened_ids)


def _search_proposal(run: _EditRun, single_fewer: bool, wanted_tags: list[str]) -> _Proposal | None:
    """足せる体験を、近い地域・短い順に探す。山の希望は、無ければ森・湿原へ広げる。"""
    shown, old, data = run.shown, run.old, run.data
    candidates = sorted(
        data.activities.values(),
        key=lambda a: (bool(shown.area and data.site_of(a).area != shown.area.id), required_minutes(a), a.id),
    )
    tag_sets = [wanted_tags] + ([["wetland_forest"]] if wanted_tags == ["mountain"] else [])
    for tag_set in tag_sets:
        for activity in candidates:
            if activity.id in old or activity.id in {d.id for d in run.st.dismissed}:
                continue
            if single_fewer and required_minutes(activity) >= required_minutes(data.activities[next(iter(old))]):
                continue
            if not single_fewer and len(old) >= 4:
                continue
            if tag_set and not {activity.primary_tag, activity.secondary_tag} & set(tag_set):
                continue
            proposal = _proposal_for(run, activity, single_fewer)
            if proposal:
                proposal.used_tags = tag_set
                return proposal
    return None


def _offer_proposal(run: _EditRun, proposal: _Proposal, single_fewer: bool, wanted_tags: list[str]) -> None:
    """見つけた案を、options・質問・reply にする。同意があり 1 か所だけなら result を案の行程に替え、changed も True にする。"""
    lang, old = run.lang, run.old
    label, spec, button, lead, candidate = (
        proposal.label,
        proposal.spec,
        proposal.button,
        proposal.lead,
        proposal.candidate,
    )
    run.options = [(button, spec)]
    arrival = (
        candidate.return_leg.time
        if candidate.return_leg
        else max((s.end for s in activities(candidate).values()), key=lambda v: int(v.replace(":", "")))
    )
    run.result.question = Question(
        kind="edit",
        key="edit",
        text="",
        free_text=False,
        options=[QuestionOption(label=button, action=PlanAction(kind="edit", value=spec.dumps()))],
    )
    if single_fewer:
        run.reply = (
            f"There is only one stop now. You can replace it with {label} for a shorter visit. Replace it?"
            if lang == "en"
            else f"今は1か所だけです。短めにするなら、{label}に替えられます。替えますか？"
        )
    elif run.consent and len(old) < 2 and not run.guarded and not proposal.shortened_ids:
        run.result = candidate
        run.changed = True
        run.reply = (
            f"Extended your return to {arrival} and {lead or 'added '}{label}."
            if lang == "en"
            else f"帰りを{arrival}まで延ばして、{lead}{label}を入れました。"
        )
    else:
        run.reply = (
            f"You can {lead or 'add '}{label} (back at {arrival}). Add it?"
            if lang == "en"
            else f"{lead}{label}を足せます（帰着 {arrival}）。入れますか？"
        )
        if wanted_tags and proposal.used_tags != wanted_tags:
            run.reply = _tag_fallback_note(wanted_tags, lang) + (" " if lang == "en" else "") + run.reply
        if run.consent and len(old) >= 2 and run.refusal_text:
            first = re.split(r"(?<=。)|(?<=\.)\s+", run.refusal_text)[0]
            run.reply = first + (" " if lang == "en" else "") + run.reply


def _no_proposal_reply(run: _EditRun, single_fewer: bool, concrete, wanted_tags: list[str]) -> None:
    """足す案が見つからなかったときの reply。確かめた案があればそれを、無ければ入らない理由を言う。"""
    lang = run.lang
    if single_fewer:
        run.reply = (
            "There is only one stop now, and no shorter replacement fits this time window. You can change the departure time or area."
            if lang == "en"
            else "今は1か所だけです。この時間に入る短い代案がないため、出発時刻や地域を変える方法があります。"
        )
    elif run.wants_more and concrete:
        choices = [o.label for o in run.result.question.options if o.action.kind == "edit"]
        run.reply = (
            "The verified option is "
            + " or ".join(choices)
            + "; it includes travel and opening hours. Shall I apply it?"
            if lang == "en"
            else "移動と営業時間を確かめて成立した案は「" + "」か「".join(choices) + "」です。この案で組み直しますか？"
        )
    elif run.wants_more and wanted_tags:
        run.reply = _tag_none_note(wanted_tags, lang)
    elif run.wants_more:
        context = PlanContext.build(run.data, run.result.plan_state, run.now, run.weather)
        window = (
            f"{clock(context.start)}–{clock(context.end)}"
            if lang == "en"
            else f"{clock(context.start)}〜{clock(context.end)}"
        )
        explanation = (
            f"Within {window}, no additional stop anywhere in the park fits travel, opening hours and seasonal access, even with a later return."
            if lang == "en"
            else f"今の時間（{window}）から帰りを延ばして公園全域を調べても、移動・営業時間・季節の通行条件に合う追加の立ち寄り先がありません。"
        )
        run.reply = (
            run.refusal_text.split("。")[0] + "。" + explanation
            if run.guarded and lang == "ja"
            else run.refusal_text.split(".")[0] + ". " + explanation
            if run.guarded
            else explanation
        )


def _propose_addition(run: _EditRun) -> None:
    """足せなかった「もっと」と、1 か所だけの「減らす」には、成立を確かめた案を 1 つ出す。直近と同じ案は避ける。"""
    shown, ops = run.shown, run.ops
    run.recent = [e.get("reply", "") for e in shown.plan_state.edits[-3:]]
    run.recent += run.turn.recent_assistant[-3:] + [run.turn.prev_assistant, shown.change_note or ""]
    single_fewer = len(run.old) == 1 and any(o.op == "fewer" for o in ops) and not run.changed
    repeated = any(reply_key(run.reply) == reply_key(p) for p in run.recent if p)
    concrete = run.result.question and any(o.action.kind == "edit" for o in run.result.question.options)
    if not (
        single_fewer
        or (run.wants_more and not run.changed and (not concrete or repeated) and not any(o.kind == "sea" for o in ops))
    ):
        return
    wanted_tags = [x for o in run.valid for x in (o.kind or "").split(",") if x in _TAG_KINDS] if run.wants_more else []
    proposal = _search_proposal(run, single_fewer, wanted_tags)
    if proposal:
        _offer_proposal(run, proposal, single_fewer, wanted_tags)
    else:
        _no_proposal_reply(run, single_fewer, concrete, wanted_tags)


def _already_reply(run: _EditRun) -> None:
    """頼まれた形にもうなっているときは、その文だけを返し、案のボタンは出さない。"""
    if run.already_notes and not run.changed and not run.specs and not run.time_notes and not run.lunch_requested:
        run.reply = (" " if run.lang == "en" else "").join(run.already_notes)
        run.result.question = None


def _lunch_failure_texts(failure: str, lunch, lang: str) -> tuple[str, str]:
    """お昼だけの変更（長く・早く・軽く・地元料理）ができない理由と、代わりの案の一文。"""
    reason = {
        "lunch_light": ("Lunch cannot be shortened by the current planner.", "昼食だけの時間短縮はできません。"),
        "lunch_longer": (
            "Lunch duration is fixed in the current planner.",
            "今のプランでは昼食の長さが固定のため、昼食だけは延ばせません。",
        ),
        "lunch_earlier": (
            "Lunch time is set by the activity order in the current planner.",
            "今のプランでは体験の順序に合わせて昼食時刻を決めるため、昼食だけは早められません。",
        ),
        "lunch_local": (
            "The lunch data does not confirm which local dishes are served.",
            "昼食のデータでは地元料理の提供を確かめられないため、料理を指定して替えられません。",
        ),
    }[failure]
    alternative = {
        "lunch_light": (
            " No verified light-meal alternative is available.",
            f"昼食は{lunch.name}のままです。軽食の候補は資料にありませんでした。"
            if lunch
            else "軽食の候補は資料にありませんでした。",
        ),
        "lunch_longer": (
            " You could reduce an afternoon stop to leave more time for your meal.",
            "午後の立ち寄りを減らして食事に余裕を作る案があります。",
        ),
        "lunch_earlier": (
            " You could reduce a morning stop to reach lunch sooner.",
            "午前の立ち寄りを減らして昼食に早めに向かう案があります。",
        ),
        "lunch_local": (
            " You could ask the current lunch venue about its local dishes on the day.",
            "今のお昼の施設で、当日の地元料理を確認する案があります。",
        ),
    }[failure][0 if lang == "en" else 1]
    return reason[0 if lang == "en" else 1], alternative


def _lunch_failure_reply(run: _EditRun) -> None:
    """お昼だけの変更ができないときは、その理由と代わりの案だけを返す。"""
    run.lunch_failure = next((f["reason"] for f in run.failures if f["reason"].startswith("lunch_")), None)
    if run.lunch_failure:
        explanation, alternative = _lunch_failure_texts(run.lunch_failure, run.lunch, run.lang)
        run.reply = explanation + alternative
        run.result.question = None


def _time_ack_reply(run: _EditRun) -> None:
    """時刻がもう満たされている返答、時刻だけの変更（stable）の返答を決める。それ以外は最大三文に収める。いずれも reply を書き換える。"""
    lang, result = run.lang, run.result
    run.time_ack = unchanged_time_reply(run.shown, result, run.ops, lang)
    if run.time_ack:
        run.reply = run.time_ack
        result.question = None
        run.failures = [f for f in run.failures if f["reason"] != "unresolved_or_unchanged_time"]
    if run.stable and not run.guarded and not run.time_ack:
        notes = list(run.time_notes)
        until = result.plan_state.day.evening_until
        if not notes and until and until != run.shown.plan_state.day.evening_until:
            # 時刻のない「遅くなってもいい」：夕方まで可という条件を受け取ったことを先に言う（行程が変わらなくても、次の「もっと」で使われる）
            notes.append(f"Set return to {clock(until)}." if lang == "en" else f"帰りを{clock(until)}までにしました。")
        run.reply = (" ".join(notes) + (" " if notes else "") if lang == "en" else "".join(notes)) + logistics_note(
            run.shown, result, [], run.data, lang
        )
        result.question = None
        result.plan_state.day.keep_only = None
    elif not run.stable:
        # 名前の無い足す頼み（「温泉を入れて」）が入らなかった文は落とさない。名前のある頼みは、あとの段が入れられなかった理由を言う
        run.reply = compact_edit_reply(run.reply, lang, shortfall=any(f["op"] == "more" for f in run.failures))


def _avoid_repeat(run: _EditRun) -> None:
    """直近の返答と同じになるときは、言い直す（お昼の依頼は事情と選べる案で、それ以外は一般の案内で）。"""
    lang, lunch = run.lang, run.lunch
    previous = run.recent
    if (
        run.lunch_requested
        and not run.changed
        and lunch
        and any(reply_key(run.reply) == reply_key(p) for p in previous if p)
    ):
        # 同じお昼の依頼の繰り返しは、出発時刻の一般の案ではなく、お昼の事情と選べる案で言い直す。
        data = run.data
        name = (
            data.lunch_spots[lunch.spot_id].name.get(lang, lunch.name)
            if lunch.spot_id in data.lunch_spots
            else lunch.name
        )
        others = [label for label, spec in run.options if spec and spec.target != "packed"]
        if lang == "en":
            variants = [
                f"I'm keeping lunch at {name}: it is the experience-linked lunch spot that fits your route and opening hours."
                + (
                    f" You can switch to {' or '.join(others)} below."
                    if others
                    else " If you prefer, choose a packed lunch below."
                ),
                f"{name} stays as your lunch stop."
                + (
                    f" Other verified choices: {' or '.join(others)}."
                    if others
                    else " The only other verified choice is a packed lunch."
                ),
            ]
        else:
            variants = [
                f"お昼は{name}にしています。行程の途中で、移動と営業時間に合う体験つきのお昼の場所です。"
                + (f"「{'」か「'.join(others)}」にも替えられます。" if others else "お弁当にするなら下から選べます。"),
                f"お昼の場所は{name}のままです。"
                + (
                    f"確かめたほかの案は「{'」か「'.join(others)}」です。"
                    if others
                    else "確かめたほかの案はお弁当だけです。"
                ),
            ]
        run.reply = next(
            (v for v in variants if not any(reply_key(v) == reply_key(p) for p in previous if p)), run.reply
        )
    if run.lunch_failure and any(reply_key(run.reply) == reply_key(p) for p in previous if p):
        explanation, alternative = _lunch_failure_texts(run.lunch_failure, lunch, lang)
        run.reply = alternative.strip() + (" " if lang == "en" else "") + explanation
    if (
        not run.changed
        and not run.time_ack
        and not run.lunch_failure
        and not run.already_notes
        and any(reply_key(run.reply) == reply_key(p) for p in previous if p)
    ):  # 行程を変えたなら、同じ返答でも事実なので言い換えない（外す→戻す→また外す）
        run.reply = distinct_edit_reply(
            run.reply, next(p for p in previous if p and reply_key(run.reply) == reply_key(p)), lang
        )


def _evening_notice(run: _EditRun) -> None:
    """帰路だけが日の入りを越える場合も、同じ注意を一度だけ表示する。"""
    result, lang = run.result, run.lang
    context = PlanContext.build(run.data, result.plan_state, run.now, run.weather)
    if (
        result.return_leg
        and int(result.return_leg.time.split(":")[0]) * 60 + int(result.return_leg.time.split(":")[1])
        > context.sun.sunset
        and not any(n.rule_id == "PLAN-EVENING" for n in result.day_checks)
    ):
        result.day_checks.append(
            Notice(
                rule_id="PLAN-EVENING",
                level="check",
                what=t("note.evening", lang, sunset=clock(context.sun.sunset)),
                do="",
            )
        )


def _refusal_reasons(run: _EditRun) -> None:
    """変えられなかった理由が決まっているもの（出発が早すぎる・守る体験の差し替え・入る場所が無い）は、その文で返す。"""
    shown, data, lang, now, weather, result = run.shown, run.data, run.lang, run.now, run.weather, run.result
    if any(f["reason"] == "start_early" for f in run.failures):
        run.reply = t("err.start_early", lang)
        result.question = None
    if not run.changed:
        protected = set(shown.plan_state.pinned.values()) | set(
            shown.plan_state.day.edit_protected
            if shown.plan_state.day.edit_protected is not None
            else shown.plan_state.day.include
        )
        target = next(
            (
                o.target
                for o in run.valid
                if o.op == "replace"
                and o.target in run.old
                and (_resolve(run, o.with_) or o.target in protected or run.old[o.target].pinned)
            ),
            None,
        )
        if target:
            explicit = next(
                (o for o in run.valid if o.op == "replace" and o.target == target and _resolve(run, o.with_)), None
            )
            run.reply = (
                (
                    "The replacement does not fit the current travel times, opening hours and return time."
                    if lang == "en"
                    else "移動時間・営業時間・帰着時刻の条件に収まらないため、差し替えられません。"
                )
                if explicit
                else failure_text([{"reason": "no_matching_place", "target": target}], shown, data, now, weather, lang)
            )
            result.question = None
    if not run.changed and any(f.get("reason") == "no_matching_place" and f.get("target") for f in run.failures):
        run.reply = failure_text(run.failures, shown, data, now, weather, lang)


def _record_result(run: _EditRun) -> PlanPayload:
    """結果を edit_result・編集の履歴・turn に記録して返す。"""
    result, valid, failures, ops = run.result, run.valid, run.failures, run.ops
    if run.lead:  # 外す対象がもう無い、の文を、実行したほかの操作の返答の前に付ける（記録の reply にも入れる）
        run.reply = run.lead + (" " if run.lang == "en" else "") + run.reply
    failed = {f["op"] for f in failures}
    applied_ops = [o.op for o in valid if o.op not in failed] if run.changed else []
    if run.changed:
        for op in valid:
            added_count = len(set(activities(result)) - set(run.old))
            if op.op == "more" and op.op in failed and added_count:
                applied_ops.append(f"more:{added_count}")
    if not run.changed:
        failures.extend({"op": o.op, "reason": "unchanged"} for o in valid if o.op not in failed)
    record = PlanEditResult(
        status="partial"
        if run.changed and failures
        else "applied"
        if run.changed
        else "offered"
        if result.question
        else "unchanged",
        applied=applied_ops,
        not_applied=failures,
        reply=run.reply,
        changed=run.changed,
    )
    if run.already_notes and not valid:
        run.reply = (" " if run.lang == "en" else "").join(run.already_notes)
    result.change_note = run.reply
    result.edit_result = record.model_dump()
    result.__pydantic_private__ = dict(
        result.__pydantic_private__ or {},
        _edit_tool_log={
            "request": {
                "source": "text" if run.read_ops else "llm",
                "ops": [o.model_dump(mode="json", by_alias=True, exclude_none=True) for o in ops],
            },
            "result": record.model_dump(exclude={"reply", "changed"}),
        },
    )
    result.plan_state.edits.append(record.model_dump())
    result.plan_state.edits = result.plan_state.edits[-10:]
    push_edit(result.plan_state, "ops", record.status, record.model_dump(), run.reply)
    run.turn.edit = EditOutcome("applied" if run.changed else "offered", result, run.reply, "ops", run.options)
    run.turn.payloads.append(result)
    return result


# 段の並び。「返す」と書いた段（-> PlanPayload | None）は、結果が決まれば PlanPayload を返してそこで終わる。
# ほかの段（-> None）は run の状態を書くだけ。順序に依存するもの:
#   _init_edit_state は _lunch_shortcuts のあと（お昼の組み直しは、お昼の希望を書く前の st を使う）
#   _decide_flags は _apply_ops のあと（valid から決める。以降の段が lunch_requested・wants_more を読む）
#   _make_baseline は _fit_time_change のあと（included の確定後に作る。_more_with_consent 以降が読む）
#   _compose_reply が changed・reply を作る。それ以降の段は reply を書き換える
_STAGES = (
    # 読む：状態と文脈を用意し、直さず答えられる場合は返す
    _confirmed_proposal,  # 返す：確認済みの案がそのまま成立するなら、その行程
    _read_context,
    _already_in_plan,  # 返す：入っている場所をまた入れてと言われた
    _unresolved_wish_only,  # 返す：入れたい語に当たる体験が無い・複数ある（操作が読めない）
    _lunch_shortcuts,  # 返す：お昼いらない・お弁当
    _init_edit_state,
    _absent_kind_note,  # 返す：端に寄せる種類がもう入っていない
    _boundary_note,  # 返す：端がもうその種類
    _ask_what_to_change,  # 返す：変える操作が1つも読めない
    # 組む：操作を読み、まとめて一度だけ組む
    _apply_ops,  # 操作を 1 つずつ読む（specs・valid・failures・時刻の条件）
    _retry_with_readers,  # 返す：成立した操作が無ければ、文から読んだ操作でやり直した結果
    _decide_flags,
    _first_build,
    _fit_time_change,
    _lunch_options,
    _make_baseline,
    _more_with_consent,
    # 検証：組んだ行程が頼まれた形か確かめ、成立済みの行程を守る
    _verify_specs,
    _guard_result,
    _keep_lunch_nearby,
    # 返答：changed と reply を決め、質問・案・言い直しを整える
    _compose_reply,
    _explicit_lunch_note,
    _question_for_lunch,
    _offer_removal,
    _only_additions,
    _tidy_result,
    _offer_choices,
    _nothing_more_to_add,
    _sea_reply,
    _guarded_time_reply,
    _propose_addition,
    _already_reply,
    _lunch_failure_reply,
    _time_ack_reply,
    _avoid_repeat,
    _evening_notice,
    _free_time_notice,
    _refusal_reasons,
    # 記録は表のあと（_record_result が result を返す）
)


def _run_plan_edit(
    ops: list[PlanEditOp], turn: PlanTurn, settings: Settings | None = None, *, user_text: str = ""
) -> PlanPayload:
    """_STAGES を順に走らせ、結果を返す段があればそこで終わる。最後は _record_result の結果を返す。"""
    run = _start_run(ops, turn, settings, user_text)
    for stage in _STAGES:
        done = stage(run)
        if done is not None:
            return done
    return _record_result(run)


def plan_context_block(payload: PlanPayload, state: PlanState, data, *, now, weather, lang: str = "ja") -> str:
    """表示中のプラン（番号つきの体験・お昼・足せる候補）を、LLM に渡す文脈の文章にする。"""
    ctx = PlanContext.build(data, state, now, weather)
    en = lang == "en"
    lines = ["## Current plan (edit_plan)" if en else "## 表示中のプラン（edit_plan）"]
    # 「最初の場所」「午後の散策」は前の会話のプランではなく、この番号で読む
    lines.append(
        '"first stop", "the walk" etc. mean the numbered stops below, not earlier versions.'
        if en
        else "「最初の場所」「午後の散策」などは下の番号のこと（前のプランではない）。"
    )
    lines.append(
        f"{payload.date} / {('rain version / ' if en else '雨の日版 / ') if payload.mode == 'rain' else ''}{payload.departure.time if payload.departure else clock(ctx.start)} → {payload.return_leg.time if payload.return_leg else clock(ctx.end)} / "
        + (
            f"day end {clock(ctx.base_end)}, sunset {clock(ctx.sun.sunset)}"
            if en
            else f"日の終わり {clock(ctx.base_end)}・日の入り {clock(ctx.sun.sunset)}"
        )
        + f" / {area_name(data, payload.area.id, lang) if payload.area else ''}"
    )
    origin = state.origin.label if state.origin else ("default origin" if en else "既定の出発地")
    if en and re.search(r"[ぁ-んァ-ヶ一-龥]", origin):
        origin = "current location" if state.origin and state.origin.kind == "here" else "chosen origin"
    pace = state.day.pace or "normal"
    transport = (
        ("car" if state.conditions.has_car.value else "public transport")
        if en
        else ("車" if state.conditions.has_car.value else "公共交通")
    )
    lines.append(
        f"{origin} / {transport} / {state.conditions.party_size.value} "
        + (
            "people / pace " + pace
            if en
            else "人・ペース " + {"slow": "のんびり", "normal": "ふつう", "full": "しっかり"}[pace]
        )
    )
    if payload.weather.available:
        lines.append(
            (f"Rain probability {payload.weather.pop}%" if en else f"降水確率{payload.weather.pop}%")
            if payload.weather.pop is not None
            else ""
        )
    n = 0
    for s in sorted(payload.slots, key=lambda s: int(s.start.replace(":", ""))):
        if s.activity_id:
            n += 1
            a = data.activities[s.activity_id]
            flags = (
                [a.primary_tag, a.indoor_outdoor]
                if en
                else [t("tag." + a.primary_tag, lang), "屋内" if a.indoor_outdoor == "indoor" else "屋外"]
            )
            if (
                s.pinned
                or s.activity_id
                in (state.day.edit_protected if state.day.edit_protected is not None else state.day.include)
                or s.activity_id in state.pinned.values()
            ):
                flags.append("user chosen" if en else "利用者が選んだ")
            lines.append(f"{n} {s.start}–{s.end} {a.name(lang) if en else s.title} [{','.join(flags)}]")
        elif s.lunch:
            lines.append(
                f"L {s.start}–{s.end} "
                + ("Lunch " if en else "お昼 ")
                + (
                    data.lunch_spots[s.lunch.spot_id].name.get(lang, "")
                    if s.lunch.spot_id in data.lunch_spots
                    else ("packed lunch" if en else "お弁当")
                )
            )
    if not en:
        lines.append(
            "施設の状態は次の体験データを優先する。検索資料の別施設の状態と混同しない。駐車場・トイレの質問には、各施設について資料に明記された設備だけを短く答える。"
        )
        for slot in payload.slots:
            a = data.activities.get(slot.activity_id)
            if a:
                hours = (
                    "・".join(
                        f"{h['open']}〜{h['close']}"
                        for h in a.raw.get("operating_hours", [])
                        if h.get("open") and h.get("close")
                    )
                    or "営業時間の指定なし"
                )
                status = "営業中" if a.status == "active" else a.status
            elif slot.lunch:
                hours = slot.lunch.hours or "営業時間の指定なし"
                status = "営業中"
            else:
                continue
            lines.append(f"{slot.title}：{status}（資料の営業時間：{hours}）")
    candidates = []
    restored = set()
    # 外した施設は延長への同意があるときだけ、最大二回の試し組みで復帰可能か確かめる。
    if state.day.evening_until:
        for removed in state.dismissed[:2]:
            if not removed.automatic or removed.id not in data.activities or removed.id in activities(payload):
                continue
            spec = EditSpec(op="add", target=removed.id)
            trial = prepare(spec, state, payload, data)
            trial.day.evening_until = 1290
            trial.conditions.end_time.value = 1290
            candidate = engine.plan(trial, now, weather, data=data, lang=lang)
            if edit_satisfied(spec, payload, candidate, data):
                restored.add(removed.id)
    for a in data.activities.values():
        if (
            a.id in {d.id for d in state.dismissed if not d.automatic}
            or a.id in activities(payload)
            or (payload.area and data.site_of(a).area != payload.area.id and a.id not in restored)
        ):
            continue
        if (
            a.id not in restored
            and evaluate(a, replace(ctx, dismissed=frozenset()), rain_mode=payload.mode == "rain").block
        ):
            continue
        candidates.append((weighted(base_score(a, ctx), 0), a))
    candidates.sort(key=lambda x: (x[1].id in restored, x[0]), reverse=True)
    if candidates:
        lines.append(
            ("Candidates: " if en else "足せる候補：")
            + " / ".join(
                a.name(lang)
                + ((" (removed)" if en else "（外した）") if a.id in {d.id for d in state.dismissed} else "")
                for _, a in candidates[:3]
            )
        )
    night = [
        a
        for a in data.activities.values()
        if (not payload.area or data.site_of(a).area == payload.area.id)
        and evening_ok(a, ctx, ctx.base_end, ctx.base_end + (a.dmin or 60))
    ]
    if state.day.evening_until or ctx.base_end < ctx.end or night:
        lines.append(
            "After day end: open indoor town/coast venues only."
            if en
            else "日の終わり後は、営業中の屋内施設（町・海沿い）だけ。"
        )
    if payload.edit_result:
        last = payload.edit_result.get("reply", "")
        if en and re.search(r"[ぁ-んァ-ヶ一-龥]", last):
            last = payload.edit_result.get("status", "") + ": " + ", ".join(payload.edit_result.get("applied", []))
        lines.append(("Last edit: " if en else "直前の直し：") + last)
    return "\n".join(lines)[: 1400 if en else 700]


def _blocked_add_notes(
    ops, result, turn, data, now, wished: Collection[str] = (), blocked_ids: list[str] | None = None
) -> list[str]:
    """名指しで入れたかった体験（add の target）が入らなかったとき、その理由の文。判定で入れられないなら理由、
    「◯◯を入れて」から決めた体験（wished）なら、時間・移動の条件に収まらなかったこと。返答がもうその体験の名前を言っているなら足さない。"""
    from app.usecases.planning.write.render import unavailable_reason

    ctx = PlanContext.build(data, result.plan_state, now, turn.weather)
    placed = set(activities(result))
    notes = []
    for o in ops:
        act = data.activities.get(o.target or "") if o.op == "add" else None
        if (
            act is None
            or act.id in placed
            or any(name in (result.change_note or "") for name in (act.name(turn.lang), act.title))
        ):
            continue
        ev = evaluate(act, ctx, rain_mode=result.mode == "rain")
        if ev.block:
            if blocked_ids is not None:
                blocked_ids.append(act.id)
            notes.append(
                t(
                    "edit.add_blocked",
                    turn.lang,
                    title=act.name(turn.lang),
                    reason=unavailable_reason(ctx, act, ev, turn.lang),
                )
            )
        elif act.id in wished:
            notes.append(t("edit.add_no_fit", turn.lang, title=act.name(turn.lang)))
    return notes


def _alternatives_offer(blocked_id: str, result, turn, data, now) -> tuple[str, Question | None]:
    """入れたかった体験が入らなかったとき、同じ種類（subcategory）かタグで、今日実際に入れられるものを案として出す（プランには足さない）。
    判定で入れられ、足したプランが条件に収まると確かめたものだけ。無ければ出さない。"""
    want = data.activities[blocked_id]
    sub = str(want.raw.get("subcategory") or "")
    state = result.plan_state
    ctx = PlanContext.build(data, state, now, turn.weather)
    skip = set(activities(result)) | {blocked_id} | {d.id for d in state.dismissed}
    pool = [
        a
        for a in data.activities.values()
        if a.id not in skip
        and evaluate(a, ctx, rain_mode=result.mode == "rain").block is None
        and ((sub and a.raw.get("subcategory") == sub) or want.primary_tag == a.primary_tag)
    ]
    pool.sort(key=lambda a: (not (sub and a.raw.get("subcategory") == sub), -weighted(base_score(a, ctx), 0)))
    fits = []
    for a in pool[:8]:
        spec = EditSpec(op="add", target=a.id)
        if edit_satisfied(
            spec,
            result,
            engine.plan(prepare(spec, state, result, data), now, turn.weather, data=data, lang=turn.lang),
            data,
        ):
            fits.append(a)
    if not fits:
        return "", None
    names = [a.name(turn.lang) for a in fits[:3]]
    listed = ", ".join(f"“{n}”" for n in names) if turn.lang == "en" else "・".join(f"「{n}」" for n in names)
    options = [
        QuestionOption(
            label=t("edit.wish_pick", turn.lang, name=n),
            action=PlanAction(kind="edit", value=EditSpec(op="add", target=a.id).dumps()),
        )
        for a, n in zip(fits, names, strict=False)
    ]
    return t("edit.alt_offer", turn.lang, names=listed), Question(
        kind="edit", key="wish", text="", free_text=False, options=options
    )


def _which_question(
    value: str, data, lang: str, ctx: PlanContext, placed: Collection[str], *, rain: bool = False
) -> tuple[str, Question | None]:
    """複数の候補がある語（unmatched_wishes の 'ask'）の聞き返しの文と、候補を入れるボタン。
    今回は入れられない候補（季節・予約期限）と、もうプランに入っている候補は、押しても入らないので出さない。どれも入れられないときは、聞き返さず理由を言う。"""
    from app.usecases.planning.write.render import unavailable_reason

    word, ids = value.split("|")
    found = [
        (data.activities[a], evaluate(data.activities[a], ctx, rain_mode=rain))
        for a in ids.split(",")
        if a not in placed
    ]
    open_acts = [a for a, ev in found if ev.block is None][:3]
    if not found:  # 候補がどれももうプランに入っている
        return t(
            "edit.wish_present", lang, name=" / ".join(data.activities[a].name(lang) for a in ids.split(",")[:2])
        ), None
    if not open_acts:
        reasons = [
            t("edit.add_blocked", lang, title=a.name(lang), reason=unavailable_reason(ctx, a, ev, lang))
            for a, ev in found[:3]
        ]
        return (" " if lang == "en" else "").join([t("edit.wish_none_open", lang, word=word), *reasons]), None
    names = [a.name(lang) for a in open_acts]
    listed = ", ".join(f"“{n}”" for n in names) if lang == "en" else "・".join(f"「{n}」" for n in names)
    options = [
        QuestionOption(
            label=t("edit.wish_pick", lang, name=n),
            action=PlanAction(kind="edit", value=EditSpec(op="add", target=a.id).dumps()),
        )
        for a, n in zip(open_acts, names, strict=True)
    ]
    return t(
        "edit.wish_which" if len(open_acts) > 1 else "edit.wish_only_open", lang, word=word, names=listed
    ), Question(kind="edit", key="wish", text="", free_text=False, options=options)


def _say_what_was_dropped(ops, result, turn, shown, data, text) -> None:
    """一部だけ実行して残りを黙って捨てない。外すだけ入ったとき・名指しの体験が入らなかったとき・「◯◯を入れて」が決まらなかったときに、
    入れられなかったことと理由を返答に添える（入らず案だけのときは、案より先に）。"""
    record = result.edit_result
    if not record:
        return
    en = turn.lang == "en"
    now = turn.now or datetime.now(JST)
    logged = ((result.__pydantic_private__ or {}).get("_edit_tool_log") or {}).get("request", {}).get("ops")
    ops = [PlanEditOp.model_validate(o) for o in logged] if logged else ops  # 実行した操作（文から読み直したものが先）
    wishes = unmatched_wishes(text, ops, turn, shown, data)
    after, before = [], []
    lost = [
        f
        for f in record.get("not_applied", [])
        if f.get("op") == "add" and f.get("reason") == "no_matching_place" and not f.get("target")
    ]
    if lost and record["changed"]:
        after.append(failure_text(lost[:1], shown, data, now, turn.weather, turn.lang))
    wished = {w for kind, w in wishes if kind == "wished"}
    asked = {o.target for o in ops if o.op == "add"}
    # 決めた体験の追加が操作に無い（言い方が読み取れなかった）ときも、入ったか確かめて、入っていなければ言う
    replaced_with = {
        a
        for o in ops
        if o.op == "replace"
        and o.with_
        and (a := o.with_ if o.with_ in data.activities else next(iter(mentions(o.with_, data)), None))
    }  # 「A を B に替えて」の B も、入らなかった理由を言う
    blocked: list[str] = []
    notes = _blocked_add_notes(
        [*ops, *(PlanEditOp(op="add", target=w) for w in sorted((wished | replaced_with) - asked))],
        result,
        turn,
        data,
        now,
        wished,
        blocked,
    )
    (after if record["changed"] else before).extend(notes)
    for kind, w in wishes:
        if kind == "missing":
            after.append(t("edit.no_wish", turn.lang, word=w))
        elif kind == "present":
            after.append(t("edit.wish_present", turn.lang, name=data.activities[w].name(turn.lang)))
        elif kind == "ask":
            sentence, result.question = _which_question(
                w,
                data,
                turn.lang,
                PlanContext.build(data, result.plan_state, now, turn.weather),
                set(activities(result)),
                rain=result.mode == "rain",
            )
            after.append(sentence)
    if blocked and result.question is None and (after or before) and result.change_note:
        offer, result.question = _alternatives_offer(blocked[0], result, turn, data, now)
        after.append(offer) if offer else None
    if not (after or before) or not result.change_note:
        return
    glue = " " if en else ""
    result.change_note = (
        glue.join(before) + (glue if before else "") + result.change_note + "".join(glue + x for x in after)
    )
    record["reply"] = result.change_note
    if turn.edit:
        turn.edit.text = result.change_note


_TIME_DEPENDENT_SENTENCE = re.compile(
    r"帰着|詰めました|のままです|そのまま|行程は同じ|になります|Back at|back by|moved up|unchanged|stays|same stops",
    re.I,
)


def _applied_sentences(note: str) -> str:
    """変えた内容を言う文（「旧青山本邸を外しました。」「出発を10:00にしました。」）。あとの直しで変わる文（帰着・詰めた・そのまま）は除く。全部が除かれるときは先頭の 1 文。"""
    sentences = [x.strip() for x in re.split(r"(?<=。)|(?<=\.)\s", note) if x.strip()]
    kept = [x for x in sentences if not _TIME_DEPENDENT_SENTENCE.search(x)]
    if not sentences or not kept or any(re.search(r"[？?]$", x) for x in kept):
        return sentences[0] if sentences else ""  # 案を出す返事（「足せます（帰着 …）。入れますか？」）は、案の文を残す
    return (" " if re.search("[a-z]{3}", note) else "").join(kept)


def _run_lunch_apart(turn, settings, text) -> PlanPayload | None:
    """お昼の頼み（枠を外す・お弁当・軽く・場所）が、ほかの直し（外す・入れる・時刻）と一緒に言われたとき、ほかの直しを先に、お昼を続けて直す（お昼の直しは、ほかの操作を抱えられない）。
    順に直した 2 つの結果を 1 つの返答にまとめる。一緒でなければ None。"""
    parts = pieces(text)
    if len(parts) < 2 or (turn.latest or turn.plan_payload) is None:
        return None
    lunch_parts, other_parts = [], []
    for part in parts:
        found = ops_from_text(part, turn)
        if found and all(o.op == "set_lunch" for o in found):
            lunch_parts.append(part)
        else:
            other_parts.append(part)
    if not lunch_parts or not any(ops_from_text(p, turn) for p in other_parts):
        return None
    en = turn.lang == "en"
    glue = " " if en else ""
    first = _run_plan_edit(
        ops_from_text(" ".join(other_parts), turn), turn, settings, user_text=(", " if en else "、").join(other_parts)
    )
    second = _run_plan_edit(ops_from_text(lunch_parts[0], turn), turn, settings, user_text=lunch_parts[0])
    lead = _applied_sentences(
        first.change_note or ""
    )  # あとのお昼の直しで時刻が動くので、最初の直しは変えた内容の文だけ言う（帰着・詰めた・そのままの文は、お昼の直しのあとで変わる）
    notes = [n for n in (lead, second.change_note) if n]
    second.change_note = glue.join(n if n.endswith(("。", ".", "!", "?")) else n + ("." if en else "。") for n in notes)
    if second.edit_result:
        second.edit_result["applied"] = [
            *(first.edit_result or {}).get("applied", []),
            *second.edit_result.get("applied", []),
        ]
        second.edit_result["changed"] = bool(
            (first.edit_result or {}).get("changed") or second.edit_result.get("changed")
        )
        second.edit_result["status"] = "applied" if second.edit_result["changed"] else second.edit_result["status"]
        second.edit_result["reply"] = second.change_note
    if turn.edit:
        turn.edit.text = second.change_note
    return second


def _offered_in_question(part: str, result: PlanPayload, data) -> bool:
    """この頼みの節が名指した体験が、いま出している確認の問いの選択肢（足す・替える）に入っているか。"""
    if result.question is None:
        return False
    offered: set[str | None] = set()
    for option in result.question.options:
        if option.action.kind == "edit" and isinstance(option.action.value, str):
            spec = EditSpec.loads(option.action.value)
            offered |= {spec.target, spec.with_id, *spec.keep}
    named = mentions(unicodedata.normalize("NFKC", part).casefold(), data)
    return bool(named) and all(a in offered for a in named)


def _say_dropped_requests(result, turn, shown, data, text) -> None:
    """1 文に頼みが 2 つ以上あって、片方が反映されなかったとき、反映しなかった頼みを返答に添える（黙って落とさない）。
    反映された出発地の変更が返答に出ていなければ、それも言う。"""
    if result.status != "ok" or not result.change_note:
        return
    lost = dropped_requests(text, shown, result, data, turn.lang, turn)
    lost = [
        part for part in lost if not _offered_in_question(part, result, data)
    ]  # 問い（「あぽん西浜を足す」）で答えた頼みを、「反映していません」と言わない
    extra = [origin_note(text, shown, result, data, turn.lang)] if len(pieces(text)) > 1 else []
    if lost:
        extra.append(dropped_note(lost, turn.lang))
    extra = [x for x in extra if x]
    if not extra:
        return
    glue = " " if turn.lang == "en" else ""
    result.change_note = (
        result.change_note.rstrip()
        + (
            ""
            if result.change_note.rstrip().endswith(("。", ".", "!", "?", "？", "！"))
            else ("." if turn.lang == "en" else "。")
        )
        + glue
        + glue.join(x if x.endswith(("。", ".")) else x + ("." if turn.lang == "en" else "。") for x in extra)
    )
    if result.edit_result:
        result.edit_result["reply"] = result.change_note
    if turn.edit:
        turn.edit.text = result.change_note


def run_plan_edit(ops, turn, settings=None, *, user_text=""):
    """条件と直しが同時に言われた場合も、両方の結果を返す。"""
    from app.catalog.activity_store import get_planning_data

    shown = turn.latest or turn.plan_payload
    confirmed = any(o.proposal is not None for o in ops)  # ボタンで確認済みの案は、文から読み直さない
    result = (None if confirmed else _run_lunch_apart(turn, settings, user_text or turn.user_text)) or _run_plan_edit(
        ops, turn, settings, user_text=user_text
    )
    if shown:
        _say_what_was_dropped(ops, result, turn, shown, get_planning_data(settings), user_text or turn.user_text)
        if not confirmed:
            _say_dropped_requests(result, turn, shown, get_planning_data(settings), user_text or turn.user_text)
    if (
        any(o.op == "more" and o.when in ("morning", "afternoon") for o in ops)
        and result.edit_result
        and not result.edit_result["changed"]
    ):
        ctx = PlanContext.build(
            get_planning_data(settings), result.plan_state, turn.now or datetime.now(JST), turn.weather
        )
        window = f"{clock(ctx.start)}–{clock(ctx.end)}"
        rain_note = t("edit.rain", turn.lang, target="Another experience" if turn.lang == "en" else "もう1つ")
        needs_rain = shown.mode == "rain" and not (result.change_note or "").startswith(rain_note)
        if needs_rain or (shown.mode != "rain" and window not in (result.change_note or "")):
            prefix = (
                rain_note + (" " if turn.lang == "en" else "")
                if needs_rain
                else f"Another stop does not fit within the current time window ({window}). "
                if turn.lang == "en"
                else f"今の時間（{window}）には、もう1か所は入りません。"
            )
            result.change_note = prefix + (result.change_note or "")
            result.edit_result["reply"] = result.change_note
            push_edit(result.plan_state, "ops", result.edit_result["status"], result.edit_result, result.change_note)
            if turn.edit:
                turn.edit.text = result.change_note
    values = read_conditions(user_text or turn.user_text)
    if shown and values:
        note = natural_condition_note(result, shown, values, get_planning_data(settings), turn.lang)
        if note and note != result.change_note:
            result.change_note = note + (" " if turn.lang == "en" else "") + (result.change_note or "")
            if result.edit_result:
                result.edit_result["reply"] = result.change_note
            if turn.edit:
                turn.edit.text = result.change_note
    return result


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


def _already_outcome(spec, state, shown, data, lang, old) -> EditOutcome:
    """もう入っている場所を入れてと言われたとき、入っている時刻だけを言う（延ばす・替える案は添えない）。"""
    s = old[spec.target]
    text = (
        f"{title(s, data, lang)} is already in your plan ({s.start}–{s.end})."
        if lang == "en"
        else f"{s.title}はもうプランに入っています（{s.start}〜{s.end}）。"
    )
    # もう入っている場所には、延ばす・替える案を添えない（入っているのに入れる案は矛盾）
    payload = shown.model_copy(deep=True)
    payload.plan_state = state.model_copy(deep=True)
    payload.plan_state.day.edit_area = None
    payload.question = None
    payload.addon_offer = None
    payload.first_ok = False
    payload.change_note = text
    push_edit(payload.plan_state, f"{spec.op}:{spec.target}", "offered", {"reason": "already", "options": []}, text)
    return EditOutcome("offered", payload, text, "already", [])


def _edit_refusal(spec, state, shown, result, st, now, weather, data, lang, old, already) -> tuple[str, str]:
    """入らなかった理由の文と理由の種別（rain・season・closed・travel・time_window・not_found）を決める。"""
    start = clock(state.conditions.start_time.value or 540)
    end = clock(PlanContext.build(data, state, now, weather).end)
    reason = "already" if already else "time_window"
    subject = (
        title(old[spec.target], data, lang)
        if spec.target in old
        else title(Named(spec.target, data.activities[spec.target].name(lang)), data, lang)
        if spec.target in data.activities
        else ("another experience" if lang == "en" else "もう1つ")
    )
    # 雨の日版は屋根のある体験に絞っている。時間の窓ではなく雨を理由に言う（正直な1節）
    # 体験を名指しした頼みは、その体験が雨で外れる（下で evaluate が確かめる）ときだけ雨を理由に言う。屋内の体験が時間の窓に入らないのを、雨のせいにしない（e2e6 H4）
    rainy = shown.mode == "rain" and not spec.target
    snowy = bool(
        shown.weather and re.search(r"雪|snow", str(getattr(shown.weather, "text", "") or ""), re.I)
    )  # 雨の日版は雪の日にも使う。雪の予報の日に「雨の日は」と言わない
    text = t(
        "edit.snow" if rainy and snowy else "edit.rain" if rainy else "edit.time_window",
        lang,
        start=start,
        end=end,
        target=subject,
    )
    reason = "rain" if rainy else reason
    if spec.op == "move" and spec.target in old and shown.mode != "rain":
        # 移す場合、今プランにあるものを「入りません」とは言わない。夕方なら日の終わりを延ばす必要があり、ほかは時間帯に合わない
        key = "edit.move_evening" if spec.when == "evening" else "edit.move_period"
        label = (
            (spec.when if lang == "en" else t(f"slot.{spec.when}", lang))
            if spec.when in ("morning", "afternoon")
            else ""
        )
        text = t(key, lang, target=subject, end=end, period=label)
        if spec.when == "morning" and (state.conditions.start_time.value or 540) >= 720:
            text = t("edit.no_morning", lang, start=start)
    text = text[:1].upper() + text[1:] if lang == "en" else text
    excluded = next((x for x in [*result.excluded, *shown.excluded] if x.activity_id == spec.target), None)
    if excluded:
        rule = excluded.reason.rule_id
        reason = (
            "rain"
            if "WX" in rule
            else "season"
            if "SEASON" in rule
            else "closed"
            if any(k in rule for k in ("HOUR", "CLOSE", "FAC"))
            else "time_window"
        )
        if reason != "time_window":
            text = excluded.reason.text.rstrip("。.") + ("。" if lang != "en" else ".")
    if spec.target and spec.target not in data.activities:
        reason = "not_found"
        text = t("edit.not_found", lang)
    elif spec.target and not already:
        ctx = PlanContext.build(data, st, now, weather)
        evaluated = evaluate(data.activities[spec.target], ctx, rain_mode=shown.mode == "rain")
        if evaluated.block:
            hit = evaluated.block
            rule = hit.rule.id
            reason = (
                "rain" if "WX" in rule else "closed" if any(k in rule for k in ("FAC", "HOUR", "CLOSE")) else "season"
            )
            text = (
                msg_text(hit.what_key, hit.what_args, lang)
                if hit.what_key
                else hit.what
                if hit.what is not None
                else rule_text(hit.rule, lang)[0]
            ).rstrip("。.") + ("." if lang == "en" else "。")
        elif state.origin:
            act = data.activities[spec.target]
            travel = round5(origin_minutes(data, state.origin, act.first_site)[0])
            window = ctx.end - (state.conditions.start_time.value or 540)
            duration = act.dmin or 60
            if (
                duration
                <= window
                < duration
                + travel
                + (round5(origin_minutes(data, return_point(state), act.first_site)[0]) if return_point(state) else 0)
            ):
                reason = "travel"
                text = t("edit.travel", lang, minutes=travel)
    return text, reason


def _extension_offer(spec, state, shown, st, now, weather, data, lang, already, options) -> str:
    """終わりを延ばせば入るなら「延ばす」を options に足し、その説明の一文を返す。"""
    trial_spec = (
        EditSpec(op="add_one", tags=spec.tags) if already or (spec.op == "extend" and spec.until is None) else spec
    )
    trial = prepare(trial_spec, state, shown, data)
    trial.day.evening_until = 1290
    trial.conditions.end_time.value = 1290
    # 昼の体験を残し、屋内の体験を夕方へ動かす組を探索する。
    candidate = engine.plan(trial, now, weather, data=data, lang=lang)
    if (
        spec.op in ("add", "add_one", "move", "extend")
        and edit_satisfied(trial_spec, shown, candidate, data)
        and candidate.return_leg
    ):
        until = ((minutes(candidate.return_leg.time) + 9) // 10) * 10
        trial.day.evening_until = until
        trial.conditions.end_time.value = until
        candidate = engine.plan(trial, now, weather, data=data, lang=lang)
        if edit_satisfied(trial_spec, shown, candidate, data):
            accept = EditSpec(
                op="extend", until=until, tags=trial_spec.tags, target=trial_spec.target, when=trial_spec.when
            )
            # 選択時にも同じ制約を再現するため、組めた体験を明示する。
            accept.keep = list(activities(candidate))
            accept.counts = dict(
                trial.day.counts
            )  # 「もう1つ」の件数も（無いと、押したとき既定の件数に入りきらず組めない）
            options.append(("Extend" if lang == "en" else "延ばす", accept))
            groups = by_period(list(activities(candidate).values()), data, lang)
            names = (
                ", ".join(" and ".join(n) + f" in the {p}" for p, n in groups.items())
                if lang == "en"
                else "、".join(f"{p}に" + "と".join(n) for p, n in groups.items())
            )
            return (
                f" If I extend the day until {clock(until)}, I can fit {names}."
                if lang == "en"
                else f"終わりを{clock(until)}まで延ばせば、{names}を入れられます。"
            )
    return ""


def _replace_offers(spec, state, shown, now, weather, data, lang, old, options) -> str:
    """延長しなくても入れ替えられる相手を、現在の 1 件ずつを外して探し、options に足す。説明の文を返す。"""
    text = ""
    for aid in old:
        if aid in spec.keep or len(options) >= 3:
            continue
        replacement = EditSpec(op="replace", target=aid, with_id=spec.target, tags=spec.tags)
        alternative = engine.plan(prepare(replacement, state, shown, data), now, weather, data=data, lang=lang)
        if not edit_satisfied(replacement, shown, alternative, data):
            continue
        added = set(activities(alternative)) - set(old)
        if not added:
            continue
        new_id = next(a for a in activities(alternative) if a in added)  # 増えた体験のうち、プランの並びで先のもの
        replacement.with_id = new_id
        verified = engine.plan(prepare(replacement, state, shown, data), now, weather, data=data, lang=lang)
        if not edit_satisfied(replacement, shown, verified, data):
            continue
        name = title(activities(verified)[new_id], data, lang)
        options.append(
            (
                f"Replace {title(old[aid], data, lang)} with {name}"
                if lang == "en"
                else f"{title(old[aid], data, lang)}を{name}に替える",
                replacement,
            )
        )
        text += t("edit.replace_offer", lang, old=title(old[aid], data, lang), new=name)
    return text


def _area_offer(spec, state, shown, now, weather, data, lang, options) -> None:
    """別の地域なら入る案があれば、options に足す。"""
    alternate = prepare(spec, state, shown, data)
    # 現在の体験を固定すると別地域の探索を妨げるため、地域案だけは保持を解除する。
    alternate.day.include = {spec.target: spec.when or "any"} if spec.target else {}
    alternate.excluded_areas = list(dict.fromkeys(alternate.excluded_areas + ([shown.area.id] if shown.area else [])))
    alternative = engine.plan(alternate, now, weather, data=data, lang=lang)
    if (
        edit_satisfied(spec, shown, alternative, data)
        and alternative.area
        and not (shown.area and alternative.area.id == shown.area.id)
    ):  # 今と同じ地域への「組み直す」は選択肢にしない
        # 選択時は keep で確かめた体験を保持し、旧行程を外す。
        option = EditSpec(op="keep", keep=list(activities(alternative)))
        verified = engine.plan(prepare(option, state, shown, data), now, weather, data=data, lang=lang)
        if edit_satisfied(option, shown, verified, data) and verified.area and verified.area.id == alternative.area.id:
            options.append((t("edit.area_offer", lang, area=alternative.area.name), option))


def _restore_offers(spec, state, shown, now, weather, data, lang, old, options) -> None:
    """先ほど自動で外した体験を戻せるなら、options の先頭に足す。"""
    for dismissed in state.dismissed:
        if not dismissed.automatic or dismissed.id not in data.activities or dismissed.id in old:
            continue
        restore = EditSpec(op="add", target=dismissed.id)
        trial = prepare(restore, state, shown, data)
        candidate = engine.plan(trial, now, weather, data=data, lang=lang)
        if not edit_satisfied(restore, shown, candidate, data) and state.day.evening_until:
            trial.day.evening_until = 1290
            trial.conditions.end_time.value = 1290
            candidate = engine.plan(trial, now, weather, data=data, lang=lang)
            if edit_satisfied(restore, shown, candidate, data) and candidate.return_leg:
                restore = EditSpec(
                    op="extend",
                    target=dismissed.id,
                    until=minutes(candidate.return_leg.time),
                    keep=list(activities(candidate)),
                )
                candidate = engine.plan(prepare(restore, state, shown, data), now, weather, data=data, lang=lang)
        if edit_satisfied(restore, shown, candidate, data):
            name = title(activities(candidate)[dismissed.id], data, lang)
            options.insert(0, (f"Restore {name}" if lang == "en" else f"先ほど外した{name}を戻す", restore))


def run_edit(spec, state, shown, now, weather, data, lang="ja"):
    """spec を試し組みして、成立すればその行程を、入らなければ理由と選べる案を返す（EditOutcome）。"""
    if spec.op == "lunch":
        # 昼食の操作も、ボタン適用側から文の経路と同じに再生する
        from app.usecases.planning.run.plan_edit import run_plan_edit

        turn = PlanTurn(plan_payload=shown, plan_state=state, now=now, weather=weather, lang=lang)
        run_plan_edit([PlanEditOp(op="set_lunch", target=spec.target)], turn)
        return turn.edit
    old = activities(shown)
    already = spec.op == "add" and spec.target in old
    st = prepare(spec, state, shown, data)
    result = engine.plan(st, now, weather, data=data, lang=lang)
    options = []
    reason = "already" if already else "time_window"
    if not already and edit_satisfied(spec, shown, result, data):
        status, payload, text = "applied", result, describe_change(shown, result, data, lang, spec.op)
    else:
        if already:
            return _already_outcome(spec, state, shown, data, lang, old)
        text, reason = _edit_refusal(spec, state, shown, result, st, now, weather, data, lang, old, already)
        text += _extension_offer(spec, state, shown, st, now, weather, data, lang, already, options)
        if spec.op in ("add", "add_one") and not already and (not spec.target or spec.target in data.activities):
            text += _replace_offers(spec, state, shown, now, weather, data, lang, old, options)
        if (
            len(options) < 3
            and spec.op in ("add", "add_one")
            and not already
            and (not spec.target or spec.target in data.activities)
        ):
            _area_offer(spec, state, shown, now, weather, data, lang, options)
        if spec.op in ("add", "add_one") and not already:
            _restore_offers(spec, state, shown, now, weather, data, lang, old, options)
        status = "offered" if options or already else "refused"

        # 問いは最後に1つ（延ばすだけ→延ばしますか？／替えるだけ→替えますか？／いくつか→どれにしますか？）
        kinds = {s.op for _, s in options if s is not None}
        if kinds:
            key = "extend" if kinds == {"extend"} else "replace" if kinds == {"replace"} else "choose"
            text += t(f"edit.ask_{key}", lang)
        payload = shown.model_copy(deep=True)
        payload.plan_state = state.model_copy(deep=True)
        options.append(("Keep as is" if lang == "en" else "このままで", None))
        payload.question = Question(
            kind="edit",
            key="edit",
            text="",
            free_text=False,
            options=[
                QuestionOption(
                    label=label,
                    action=PlanAction(kind="edit", value=s.dumps())
                    if s
                    else PlanAction(kind="skip_question", key="edit"),
                )
                for label, s in options
            ],
        )
    payload.plan_state.day.edit_area = None
    payload.addon_offer = None
    payload.first_ok = False
    if lang == "en":
        text = re.sub(r"\.([A-Z])", r". \1", text)
    payload.change_note = text
    push_edit(
        payload.plan_state,
        f"{spec.op}:{spec.target or ','.join(spec.tags)}",
        status,
        {"reason": reason, "options": [x[0] for x in options]},
        text,
    )
    return EditOutcome(status, payload, text, reason, options)


def guard_rebuild(
    shown, candidate, state, now, weather, data, lang="ja", *, allow_reset=False, allowed_removals=(), timed=True
):
    """成立済みの行程は、失敗した試し組みで置き換えない。代案は、成立を確かめたものだけ出す。"""
    if allow_reset or shown is None or shown.status != "ok" or candidate.status not in ("ok", "no_plan", "day_over"):
        return None
    protected = set(shown.plan_state.pinned.values()) | set(shown.plan_state.day.edit_protected or [])
    protected |= {a for a, s in activities(shown).items() if s.pinned}
    missing = (protected & set(activities(shown))) - set(activities(candidate)) - set(allowed_removals)
    if candidate.status == "ok" and activities(candidate) and not missing:
        return None
    if missing and candidate.status == "ok":
        names = (", " if lang == "en" else "、").join(title(activities(shown)[a], data, lang) for a in sorted(missing))
        reason = (
            f"The change would remove your chosen stop, {names}."
            if lang == "en"
            else f"この変更では、選んだ{names}が入らなくなります。"
        )
    elif candidate.status == "day_over":
        reason = (
            "There is not enough time left for this itinerary." if lang == "en" else "この行程を回る時間が足りません。"
        )
    else:
        # 時刻を言われていないのに「指定の時間」と言わない
        reason = (
            f"No experiences fit the {'requested' if timed else 'current'} time and conditions."
            if lang == "en"
            else ("指定" if timed else "今") + "の時間と条件では体験を組めません。"
        )
    # 代案だけ探索し、成立した操作と質問を借りる。候補の行程は採用しない。
    outcome = run_edit(EditSpec(op="add_one"), state, shown, now, weather, data, lang)
    payload = shown.model_copy(deep=True)
    payload.question = outcome.payload.question if outcome.status != "applied" else None
    options = outcome.options if outcome.status != "applied" else []
    text = reason + (" I kept your current plan." if lang == "en" else "表示中のプランを残しました。")
    if options:
        labels = [label for label, _ in options[:2]]
        text = reason + (
            (" Your current plan stays; you can choose " + " or ".join(labels) + ".")
            if lang == "en"
            else "表示中のプランのまま、「" + "」か「".join(labels) + "」を選べます。"
        )
    if payload.question is None:
        payload.question = Question(
            kind="edit",
            key="edit",
            text="",
            free_text=False,
            options=[
                QuestionOption(
                    label="Keep as is" if lang == "en" else "このままで",
                    action=PlanAction(kind="skip_question", key="edit"),
                )
            ],
        )
    payload.first_ok = False
    payload.addon_offer = None
    payload.change_note = text
    push_edit(payload.plan_state, "rebuild", "offered" if options else "refused", {}, text)
    return EditOutcome("offered" if options else "refused", payload, text, "infeasible_rebuild", options)
