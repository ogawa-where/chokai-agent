"""返事の仕上げ（繰り返しの回避・注意書き・拒否の理由）と、結果の記録。"""

from __future__ import annotations

from app.schemas.plan import Notice, PlanPayload
from app.usecases.i18n import t
from app.usecases.planning.apply.preferences import push_edit
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import activities, clock
from app.usecases.planning.core.turn_args import EditOutcome
from app.usecases.planning.read.edit_request import PlanEditResult
from app.usecases.planning.run.edit_state import EditRun, resolve_target
from app.usecases.planning.run.edit_texts import (
    compact_edit_reply,
    distinct_edit_reply,
    failure_text,
    lunch_failure_texts,
    unchanged_time_reply,
)
from app.usecases.planning.write.change_notes import logistics_note
from app.usecases.text import reply_key


def already_reply(run: EditRun) -> None:
    """頼まれた形にもうなっているときは、その文だけを返し、案のボタンは出さない。"""
    if run.already_notes and not run.changed and not run.specs and not run.time_notes and not run.lunch_requested:
        run.reply = (" " if run.lang == "en" else "").join(run.already_notes)
        run.result.question = None


def lunch_failure_reply(run: EditRun) -> None:
    """お昼だけの変更ができないときは、その理由と代わりの案だけを返す。"""
    run.lunch_failure = next((f["reason"] for f in run.failures if f["reason"].startswith("lunch_")), None)
    if run.lunch_failure:
        explanation, alternative = lunch_failure_texts(run.lunch_failure, run.lunch, run.lang)
        run.reply = explanation + alternative
        run.result.question = None


def time_ack_reply(run: EditRun) -> None:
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


def avoid_repeat(run: EditRun) -> None:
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
        explanation, alternative = lunch_failure_texts(run.lunch_failure, lunch, lang)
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


def evening_notice(run: EditRun) -> None:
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


def refusal_reasons(run: EditRun) -> None:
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
                and (resolve_target(run, o.with_) or o.target in protected or run.old[o.target].pinned)
            ),
            None,
        )
        if target:
            explicit = next(
                (o for o in run.valid if o.op == "replace" and o.target == target and resolve_target(run, o.with_)),
                None,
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


def record_result(run: EditRun) -> PlanPayload:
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
