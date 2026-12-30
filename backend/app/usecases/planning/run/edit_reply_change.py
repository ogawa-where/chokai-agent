"""変更の有無から返事（changed と reply）を組み立てる段。"""

from __future__ import annotations

import re

from app.schemas.plan import PlanAction, Question, QuestionOption
from app.usecases.planning.core.gates import evaluate, evening_ok
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import Named, activities, clock, describe_change, minutes, title
from app.usecases.planning.core.turn_args import EditSpec
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import edit_satisfied, prepare
from app.usecases.planning.run.edit_state import _EditRun, _slot_signature
from app.usecases.planning.run.edit_texts import failure_text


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
