"""返事に質問・提案・言い直しを足す段。"""

from __future__ import annotations

import re

from app.schemas.plan import PlanAction, Question, QuestionOption
from app.usecases.i18n import t
from app.usecases.planning.core.gates import evaluate
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import Named, activities, clock, title
from app.usecases.planning.core.turn_args import EditSpec
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import edit_satisfied, prepare
from app.usecases.planning.run.edit_state import _EditRun, _Proposal, near_sea
from app.usecases.planning.run.edit_texts import _tag_fallback_note, _tag_none_note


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
