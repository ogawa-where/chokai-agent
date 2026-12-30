"""EditSpec 1 件を試し組みして入らなかったとき、理由と選べる案（延ばす・替える・場所を変える・戻す）を作る。"""

from __future__ import annotations

import re

from app.usecases.i18n import msg_text, t
from app.usecases.planning.apply.preferences import push_edit
from app.usecases.planning.core.gates import evaluate
from app.usecases.planning.core.origin import return_point
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import Named, activities, by_period, clock, minutes, title
from app.usecases.planning.core.travel import origin_minutes, round5
from app.usecases.planning.core.turn_args import EditOutcome, EditSpec
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import edit_satisfied, prepare
from app.usecases.planning.write.render import rule_text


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
