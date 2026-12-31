"""編集の前段。状態を用意し、プランを直さずに答えられる場合はそこで返す。"""

from __future__ import annotations

import re

from app.schemas.plan import PlanPayload
from app.usecases.i18n import t
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import activities, describe_change, title
from app.usecases.planning.read.edit_parse import mentions
from app.usecases.planning.read.edit_request import (
    PlanEditOp,
    absent_kind_removal,
    boundary_request,
    edit_context,
    starts,
    unmatched_wishes,
)
from app.usecases.planning.read.kind_words import said_kind
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import edit_satisfied, prepare
from app.usecases.planning.run.edit_dropped import alternatives_offer, blocked_add_notes, which_question
from app.usecases.planning.run.edit_state import EditRun, record_simple_edit, unchanged_record
from app.usecases.planning.run.edit_texts import TAG_NAMES


def _skip_lunch(ops, turn, shown, st, old, data, now, weather, lang, read_ops, packed=False):
    """「お昼いらない」：お昼の枠を外して組み直す。体験はそのまま、空いた時間は空きのまま。"""
    en = lang == "en"
    lunch_row = next((s for s in shown.slots if s.lunch), None)
    if packed:
        if lunch_row is not None and lunch_row.lunch.packed:
            return record_simple_edit(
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
        return record_simple_edit(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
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
        return record_simple_edit(turn, shown, candidate, reply, True, ops, read_ops, ops)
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
            return record_simple_edit(turn, shown, candidate, reply, True, ops, read_ops, ops)
        reply = (
            "A packed lunch does not fit without moving other stops, so the plan stays as it is."
            if en
            else "お弁当にするとほかの予定が動いてしまうため、今のプランのままにしました。"
        )
        return record_simple_edit(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    if candidate.status != "ok" or not set(old) <= set(activities(candidate)) or any(s.lunch for s in candidate.slots):
        reply = (
            "I could not take lunch out without moving other stops, so the plan stays as it is."
            if en
            else "お昼の枠を外すとほかの予定が動いてしまうため、今のプランのままにしました。"
        )
        return record_simple_edit(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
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
    return record_simple_edit(turn, shown, candidate, reply, True, ops, read_ops, ops)


def confirmed_proposal(run: EditRun) -> PlanPayload | None:
    """ボタンで確認済みの案（proposal）が、そのまま成立するならその行程を返す。"""
    ops = run.ops
    if len(ops) == 1 and ops[0].proposal is not None:
        spec = ops[0].proposal
        trial = prepare(spec, run.st, run.shown, run.data)
        trial.day.edit_area = run.shown.area.id if run.shown.area else None
        candidate = engine.plan(trial, run.now, run.weather, data=run.data, lang=run.turn.lang)
        if edit_satisfied(spec, run.shown, candidate, run.data):
            return record_simple_edit(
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


def read_context(run: EditRun) -> None:
    """ペースと地域の指定、文の指示語を読むための文脈を用意する。"""
    if any(o.kind == "relaxed" for o in run.ops) or re.search(r"ゆったり|詰まっている", run.text):
        run.st.day.pace = "slow"
    run.st.day.edit_area = run.shown.area.id if run.shown.area else None
    run.ctx = edit_context(run.shown, run.turn)


def already_in_plan(run: EditRun) -> PlanPayload | None:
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
            return unchanged_record(run, reply)
    return None


def unresolved_wish_only(run: EditRun) -> PlanPayload | None:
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
            sentence, question = which_question(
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
    texts.extend(blocked_add_notes(ops, run.shown, run.turn, run.data, run.now, blocked_ids=blocked))
    if not texts:
        if ops and len(ops) == len(
            wishes
        ):  # 「add a horse riding」：入れたい体験が1つに決まり、入れられるなら、その追加として進める
            run.ops = run.read_ops = ops
        return None
    if blocked and question is None:
        offer, question = alternatives_offer(blocked[0], run.shown, run.turn, run.data, run.now)
        texts.extend([offer] if offer else [])
    result = unchanged_record(run, (" " if run.lang == "en" else "").join(texts))
    result.question = question
    return result


def ask_what_to_change(run: EditRun) -> PlanPayload | None:
    """文からも LLM の操作からも、変える操作が1つも読めない（条件も変わらない）ときは、どこを変えたいかを聞く（無関係な体験を外す案を出さない）。"""
    markers = bool(run.ops) and all(
        o.op == "replace" and o.kind in ("vague", "ask", "offer", "absent") for o in run.ops
    )  # 聞き返しの段（chat_turn/edit_confirm_stages）が答えなかったときの備え
    if (run.ops and not markers) or not run.pristine:
        return None
    return unchanged_record(run, t("edit.ask_change", run.lang))


def lunch_shortcuts(run: EditRun) -> PlanPayload | None:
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


def init_edit_state(run: EditRun) -> None:
    """状態（st）へ、表示中のお昼の希望と、保護する体験（edit_protected）を書く。お昼の組み直しの段より後に行う。"""
    st, old = run.st, run.old
    if run.lunch:
        st.day.lunch_spot = run.lunch.spot_id
    if st.day.edit_protected is None:
        # 追加済み→固定→表示中の固定の順（重複は最初の位置）。set で作ると並びが PYTHONHASHSEED で変わる
        st.day.edit_protected = list(
            dict.fromkeys([*st.day.include, *st.pinned.values(), *(a for a, s in old.items() if s.pinned)])
        )


def absent_kind_note(run: EditRun) -> PlanPayload | None:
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
            else [TAG_NAMES[x][1 if run.lang == "en" else 0] for x in gone or ()]
        )  # 海・神社は言った語のまま
    note = t("edit.absent", run.lang, word=word)
    absent = {o.kind for o in run.ops if o.op == "remove" and o.kind and not o.target}
    if absent == {o.kind for o in run.ops}:
        return unchanged_record(run, note)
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


def boundary_note(run: EditRun) -> PlanPayload | None:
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
            kind_name = TAG_NAMES[shared][1 if lang == "en" else 0]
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
            return unchanged_record(run, note)
    return None
