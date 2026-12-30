"""入らなかった依頼・読めなかった依頼を返事に添える。"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection
from datetime import datetime

from app.schemas.plan import PlanAction, PlanPayload, Question, QuestionOption
from app.usecases.i18n import t
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.gates import evaluate
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.scoring import base_score, weighted
from app.usecases.planning.core.turn_args import EditSpec
from app.usecases.planning.read.edit_parse import mentions
from app.usecases.planning.read.edit_request import PlanEditOp, unmatched_wishes
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import edit_satisfied, prepare
from app.usecases.planning.run.edit_texts import failure_text
from app.usecases.planning.write.compound_requests import dropped_note, dropped_requests, origin_note, pieces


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
