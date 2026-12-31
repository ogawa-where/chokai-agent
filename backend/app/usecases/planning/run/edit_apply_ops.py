"""操作を 1 つずつ読み、指定（EditSpec）や時刻の条件に変える段。"""

from __future__ import annotations

import re
from typing import Any

from app.schemas.plan import Dismissed, PlanAction
from app.usecases.i18n import t
from app.usecases.planning.apply.apply_args import apply_time_texts
from app.usecases.planning.apply.preferences import apply_action
from app.usecases.planning.core.dates import parse_time_text, sun_times
from app.usecases.planning.core.gates import evaluate, required_minutes
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import Named, clock, period, title
from app.usecases.planning.core.scoring import base_score, penalty, weighted
from app.usecases.planning.core.travel import travel_minutes
from app.usecases.planning.core.turn_args import Applied, EditSpec, PlanDayArgs
from app.usecases.planning.read.edit_parse import mentioned_tags, mentions
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import edit_satisfied, prepare
from app.usecases.planning.run.edit_state import FACILITY_KINDS, TAG_KINDS, TIME_OPS, EditRun, near_sea, resolve_target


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


def _facility_candidates(run: EditRun) -> list:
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


def _resolve_facility_kind(run: EditRun, op, target):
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
            target = resolve_target(run, op.target)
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


def _rejected(run: EditRun, op, target, tags) -> bool:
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
    if op.op == "replace" and not resolve_target(run, op.with_) and not (mentioned_tags(op.with_ or "") or tags):
        failures.append({"op": op.op, "reason": "unresolved_replacement"})
        return True
    return False


def _set_condition(run: EditRun, applied: Applied, k, value) -> bool:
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


def _time_condition(run: EditRun, op) -> bool:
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


def _extend_evening_spec(run: EditRun, op):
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


def _single_fewer_spec(run: EditRun, op):
    """1 か所しかないときの「減らす」。短いコースがあれば短くし、無ければ失敗にする。"""
    aid = next(iter(run.old))
    activity = run.data.activities[aid]
    if activity.dmin and activity.dmax and activity.dmin < activity.dmax and aid not in run.st.day.short_activities:
        return True, EditSpec(op="shorten", target=aid)
    run.failures.append({"op": op.op, "reason": "single_stop"})
    return False, None


def _fewer_spec(run: EditRun, op):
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


def _named_spec(run: EditRun, op, target, tags):
    """場所を名指しした追加・外す・替える・移すの操作と、残す体験の表への反映。"""
    spec = EditSpec(
        op=op.op,
        target=target,
        with_id=resolve_target(run, op.with_),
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


def _lunch_op(run: EditRun, op) -> None:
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


def _spec_for_op(run: EditRun, op, target, tags):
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
        keep = [resolve_target(run, v.strip(), allow_kind=True) for v in (op.target or "").split(",")]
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


def _commit_spec(run: EditRun, op, spec) -> None:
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


def _apply_op(run: EditRun, op) -> None:
    """操作を 1 つ読み、組み直す内容（specs）・成立した操作（valid）・失敗（failures）・「もうそうなっている」の文へ振り分ける。"""
    if op.op == "remove" and not op.target and op.kind in run.absent_kinds:
        return
    tags = [x for x in (op.kind or "").split(",") if x in TAG_KINDS] or mentioned_tags(op.kind or "")
    target = resolve_target(run, op.target, allow_kind=True)
    if op.op in ("add", "replace") and (
        op.kind in FACILITY_KINDS or (op.kind and re.search(r"屋内|室内|\bindoor(?:s)?\b", op.kind, re.I))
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
    elif op.op not in TIME_OPS:
        run.failures.append({"op": op.op, "reason": "unresolved_target"})
        return
    run.valid.append(op)


def apply_ops(run: EditRun) -> None:
    """時刻の変更を先に、内容はまとめて一度だけ組む。"""
    for op in sorted(run.ops, key=lambda o: o.op not in TIME_OPS):
        _apply_op(run, op)
