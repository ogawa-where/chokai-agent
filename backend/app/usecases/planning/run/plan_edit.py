"""表示中の行程をコードで検証して直す入口（edit_plan ツールの run_plan_edit と、ボタン適用側の run_edit・guard_rebuild）。run_edit と run_plan_edit は互いを呼ぶので、段の並びと、run_edit を呼ぶ段もここに置く。"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING

from app.schemas.plan import PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.usecases.i18n import t
from app.usecases.planning.apply.condition_phrases import read_conditions
from app.usecases.planning.apply.preferences import push_edit
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.gates import evaluate, evening_ok, required_minutes
from app.usecases.planning.core.plan_context import PlanContext, area_name
from app.usecases.planning.core.plan_view import activities, clock, describe_change, minutes, title
from app.usecases.planning.core.scoring import base_score, weighted
from app.usecases.planning.core.turn_args import EditOutcome, EditSpec, PlanTurn
from app.usecases.planning.read.edit_request import PlanEditOp, ops_from_text
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_apply_ops import apply_ops
from app.usecases.planning.run.edit_build_stages import (
    base_for,
    decide_flags,
    first_build,
    fit_time_change,
    keep_lunch_nearby,
    lunch_options,
    make_baseline,
    more_with_consent,
    satisfied,
)
from app.usecases.planning.run.edit_check import edit_satisfied, prepare
from app.usecases.planning.run.edit_closing import (
    already_reply,
    avoid_repeat,
    evening_notice,
    lunch_failure_reply,
    record_result,
    refusal_reasons,
    time_ack_reply,
)
from app.usecases.planning.run.edit_dropped import applied_sentences, say_dropped_requests, say_what_was_dropped
from app.usecases.planning.run.edit_offers import (
    explicit_lunch_note,
    guarded_time_reply,
    no_proposal_reply,
    nothing_more_to_add,
    offer_choices,
    offer_proposal,
    offer_removal,
    only_additions,
    question_for_lunch,
    sea_reply,
    tidy_result,
)
from app.usecases.planning.run.edit_read_stages import (
    absent_kind_note,
    already_in_plan,
    ask_what_to_change,
    boundary_note,
    confirmed_proposal,
    init_edit_state,
    lunch_shortcuts,
    read_context,
    unresolved_wish_only,
)
from app.usecases.planning.run.edit_reply_change import compose_reply, free_time_notice
from app.usecases.planning.run.edit_spec_offers import (
    already_outcome,
    area_offer,
    edit_refusal,
    extension_offer,
    replace_offers,
    restore_offers,
)
from app.usecases.planning.run.edit_state import TAG_KINDS, TIME_OPS, EditRun, Proposal, start_run
from app.usecases.planning.run.edit_texts import short_name
from app.usecases.planning.write.compound_requests import pieces
from app.usecases.planning.write.condition_text import natural_condition_note
from app.usecases.text import reply_key

if TYPE_CHECKING:
    from app.core.settings import Settings


def _retry_with_readers(run: EditRun) -> PlanPayload | None:
    """LLM の操作が 1 つも成り立たず、文から読んだ操作が別にあるときは、そちらでやり直す。"""
    if not run.valid and run.ops and (fallback := ops_from_text(run.text, run.turn)) and fallback != run.ops:
        return run_plan_edit(fallback, run.turn, run.settings, user_text=run.text)
    return None


def _verify_specs(run: EditRun) -> None:
    """追加が入らなければ既存の延長試行を使う。同意がある場合だけ自動で採用する。"""
    st, shown, data, lang = run.st, run.shown, run.data, run.lang
    baseline = run.baseline
    for op, spec in run.specs:
        if spec.op in ("add_one", "add", "move") and (
            not satisfied(run, spec, run.result) or (spec.op == "add" and spec.target in run.old)
        ):
            outcome = run_edit(spec, st, base_for(run, spec), run.now, run.weather, data, lang)
            run.options = outcome.options
            run.refusal_text = re.sub(r"\.([A-Z])", r". \1", outcome.text) if lang == "en" else outcome.text
            extension = next((s for _, s in run.options if s and s.op == "extend"), None)
            if run.consent and extension:
                outcome = run_edit(extension, st, base_for(run, spec), run.now, run.weather, data, lang)
            candidate = outcome.payload
            if all(satisfied(run, other, candidate) for _, other in run.specs if other.op != "add_one"):
                run.result = candidate
            elif outcome.status != "applied" and run.result.status != "ok" and not run.time_notes:
                # 名指しの追加が入らないときは、まとめて組んだ失敗の行程（no_plan）で一般の拒否文に
                # 置き換えない。その場所の理由（「丸池様は今の時間では入りません」）と確かめた案を残す。
                run.result = shown.model_copy(deep=True)
        if not satisfied(run, spec, run.result) or (
            spec.op == "add_one" and len(activities(run.result)) - len(activities(baseline)) < (op.count or 1)
        ):
            run.failures.append({"op": op.op, "reason": "time_window_or_gate"})
    # あとの頼みの案（足す）で行程が差し替わったとき、途中の行程（空）で「成立しない」と数えた頼み（外した）は、最後に採った行程で成立している。失敗に残さない
    settled = {
        op.op
        for op, spec in run.specs
        if satisfied(run, spec, run.result)
        and not (spec.op == "add_one" and len(activities(run.result)) - len(activities(baseline)) < (op.count or 1))
    }
    run.failures = [f for f in run.failures if not (f["reason"] == "time_window_or_gate" and f["op"] in settled)]


def _guard_result(run: EditRun) -> None:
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
        timed=bool(run.time_notes) or any(o.op in TIME_OPS for o in run.ops),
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


def _proposal_for(run: EditRun, activity, single_fewer: bool) -> Proposal | None:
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
    return Proposal(label, spec, button, lead, candidate, shortened_ids)


def _search_proposal(run: EditRun, single_fewer: bool, wanted_tags: list[str]) -> Proposal | None:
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


def _propose_addition(run: EditRun) -> None:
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
    wanted_tags = [x for o in run.valid for x in (o.kind or "").split(",") if x in TAG_KINDS] if run.wants_more else []
    proposal = _search_proposal(run, single_fewer, wanted_tags)
    if proposal:
        offer_proposal(run, proposal, single_fewer, wanted_tags)
    else:
        no_proposal_reply(run, single_fewer, concrete, wanted_tags)


# 段の並び。「返す」と書いた段（-> PlanPayload | None）は、結果が決まれば PlanPayload を返してそこで終わる。
# ほかの段（-> None）は run の状態を書くだけ。順序に依存するもの:
#   init_edit_state は lunch_shortcuts のあと（お昼の組み直しは、お昼の希望を書く前の st を使う）
#   decide_flags は apply_ops のあと（valid から決める。以降の段が lunch_requested・wants_more を読む）
#   make_baseline は fit_time_change のあと（included の確定後に作る。more_with_consent 以降が読む）
#   compose_reply が changed・reply を作る。それ以降の段は reply を書き換える
_STAGES = (
    # 読む：状態と文脈を用意し、直さず答えられる場合は返す
    confirmed_proposal,  # 返す：確認済みの案がそのまま成立するなら、その行程
    read_context,
    already_in_plan,  # 返す：入っている場所をまた入れてと言われた
    unresolved_wish_only,  # 返す：入れたい語に当たる体験が無い・複数ある（操作が読めない）
    lunch_shortcuts,  # 返す：お昼いらない・お弁当
    init_edit_state,
    absent_kind_note,  # 返す：端に寄せる種類がもう入っていない
    boundary_note,  # 返す：端がもうその種類
    ask_what_to_change,  # 返す：変える操作が1つも読めない
    # 組む：操作を読み、まとめて一度だけ組む
    apply_ops,  # 操作を 1 つずつ読む（specs・valid・failures・時刻の条件）
    _retry_with_readers,  # 返す：成立した操作が無ければ、文から読んだ操作でやり直した結果
    decide_flags,
    first_build,
    fit_time_change,
    lunch_options,
    make_baseline,
    more_with_consent,
    # 検証：組んだ行程が頼まれた形か確かめ、成立済みの行程を守る
    _verify_specs,
    _guard_result,
    keep_lunch_nearby,
    # 返答：changed と reply を決め、質問・案・言い直しを整える
    compose_reply,
    explicit_lunch_note,
    question_for_lunch,
    offer_removal,
    only_additions,
    tidy_result,
    offer_choices,
    nothing_more_to_add,
    sea_reply,
    guarded_time_reply,
    _propose_addition,
    already_reply,
    lunch_failure_reply,
    time_ack_reply,
    avoid_repeat,
    evening_notice,
    free_time_notice,
    refusal_reasons,
    # 記録は表のあと（record_result が result を返す）
)


def _run_plan_edit(
    ops: list[PlanEditOp], turn: PlanTurn, settings: Settings | None = None, *, user_text: str = ""
) -> PlanPayload:
    """_STAGES を順に走らせ、結果を返す段があればそこで終わる。最後は record_result の結果を返す。"""
    run = start_run(ops, turn, settings, user_text)
    for stage in _STAGES:
        done = stage(run)
        if done is not None:
            return done
    return record_result(run)


def _context_header_lines(payload: PlanPayload, state: PlanState, data, ctx: PlanContext, lang: str) -> list[str]:
    """文脈の見出し（日付・時刻・出発地・交通・降水確率）の行を組む。"""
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
    return lines


def _plan_slot_lines(payload: PlanPayload, state: PlanState, data, lang: str) -> list[str]:
    """表示中のプランの体験・お昼を、時刻順に番号つきの行にする。"""
    en = lang == "en"
    lines: list[str] = []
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
    return lines


def _facility_status_lines(payload: PlanPayload, data) -> list[str]:
    """日本語の文脈に付ける、各施設の状態と営業時間の行を組む。"""
    lines: list[str] = []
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
    return lines


def _restorable_ids(payload: PlanPayload, state: PlanState, data, now, weather, lang: str) -> set[str]:
    """外した施設のうち、延長すれば戻せるものの id を、試し組みで確かめる。"""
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
    return restored


def plan_context_block(payload: PlanPayload, state: PlanState, data, *, now, weather, lang: str = "ja") -> str:
    """表示中のプラン（番号つきの体験・お昼・足せる候補）を、LLM に渡す文脈の文章にする。"""
    ctx = PlanContext.build(data, state, now, weather)
    en = lang == "en"
    lines = _context_header_lines(payload, state, data, ctx, lang)
    lines.extend(_plan_slot_lines(payload, state, data, lang))
    if not en:
        lines.extend(_facility_status_lines(payload, data))
    candidates = []
    restored = _restorable_ids(payload, state, data, now, weather, lang)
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
    lead = applied_sentences(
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


def run_plan_edit(ops, turn, settings=None, *, user_text=""):
    """条件と直しが同時に言われた場合も、両方の結果を返す。"""
    from app.catalog.activity_store import get_planning_data

    shown = turn.latest or turn.plan_payload
    confirmed = any(o.proposal is not None for o in ops)  # ボタンで確認済みの案は、文から読み直さない
    result = (None if confirmed else _run_lunch_apart(turn, settings, user_text or turn.user_text)) or _run_plan_edit(
        ops, turn, settings, user_text=user_text
    )
    if shown:
        say_what_was_dropped(ops, result, turn, shown, get_planning_data(settings), user_text or turn.user_text)
        if not confirmed:
            say_dropped_requests(result, turn, shown, get_planning_data(settings), user_text or turn.user_text)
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
            return already_outcome(spec, state, shown, data, lang, old)
        text, reason = edit_refusal(spec, state, shown, result, st, now, weather, data, lang, old, already)
        text += extension_offer(spec, state, shown, st, now, weather, data, lang, already, options)
        if spec.op in ("add", "add_one") and not already and (not spec.target or spec.target in data.activities):
            text += replace_offers(spec, state, shown, now, weather, data, lang, old, options)
        if (
            len(options) < 3
            and spec.op in ("add", "add_one")
            and not already
            and (not spec.target or spec.target in data.activities)
        ):
            area_offer(spec, state, shown, now, weather, data, lang, options)
        if spec.op in ("add", "add_one") and not already:
            restore_offers(spec, state, shown, now, weather, data, lang, old, options)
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
