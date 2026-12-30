"""入れなかった体験・注記・地域・移動の注意書きを組み立てる。"""

from __future__ import annotations

import re
from typing import Any, cast

from app.schemas.plan import (
    Alternative,
    Area,
    Excluded,
    ExcludedReason,
)
from app.usecases.i18n import arg_text, t
from app.usecases.planning.core import assemble
from app.usecases.planning.core.assemble import (
    AssembleResult,
    Evaluator,
    mode_for,
)
from app.usecases.planning.core.dates import hm
from app.usecases.planning.core.plan_context import (
    DAY_START,
    PlanContext,
    area_name,
    tag_label,
)
from app.usecases.planning.core.scoring import interest_fit, season_fit
from app.usecases.planning.write.render_notices import rule_text, unavailable_reason, what_text, why_text


def _excluded_candidates(res: AssembleResult, ctx: PlanContext, placed: set[str]):
    # build_excluded が 5 件に絞る前の候補すべて（却下済み・避ける関心・配置済みは除く）
    return [
        (aid, ev)
        for aid, ev in res.evals.items()
        if ev.block is not None
        and aid not in ctx.dismissed
        and ev.act.primary_tag not in ctx.avoid
        and aid not in placed
    ]


def _block_reason_text(h: Any, lang: str) -> tuple[bool, str]:
    """判定が体験を外した理由の文。戻りは（英訳の what を使ったか, 文）。"""
    # 1 文の中で言語を混ぜない：判定が組み立てた what（日本語）や英訳の無い規則は、理由も日本語にする
    keyed = (h.what is None or h.what_key is not None) and (h.why is None or h.why_key is not None)
    en_what = lang == "en" and keyed and bool(h.rule.text_en)
    sl = "en" if en_what else "ja"
    r_what, _, r_why = rule_text(h.rule, sl)
    text = (what_text(h, sl) if h.what is not None else r_what) or ""
    why = why_text(h, sl) if h.why is not None else r_why
    if why:
        # 英語のプランで英訳の what を使ったときは空白で続ける。日本語の文のあとは「。」
        text = f"{text}{' ' if text.endswith(('.', '!', '?')) else '. '}{why}" if en_what else f"{text}。{why}"
    return en_what, text


def build_excluded(res: AssembleResult, ctx: PlanContext, placed: set[str], lang: str = "ja") -> list[Excluded]:
    """入れなかった体験（判定で除外したもの）を、嗜好の点の高い順に最大 5 件。"""
    evals = res.evals
    focus = set(res.search_areas) if res.search_areas and set(res.search_areas) != set(ctx.data.areas) else set()
    rows = []
    for aid, ev in _excluded_candidates(res, ctx, placed):
        a = ev.act
        fs, _ = season_fit(a, ctx.day)
        near = 0.0 if ev.block.rule.id in ("PLAN-SEASON", "PLAN-SEASON-UNKNOWN", "PLAN-EXPIRED") else 0.3
        # 地域を絞って組んだとき（「飛島で」など）は、その地域の体験の理由を先に出す
        other = 1 if focus and ctx.data.site_of(a).area not in focus else 0
        rows.append((other, -(interest_fit(a, ctx) + 0.5 * fs + near), aid, ev))
    rows.sort(key=lambda x: (x[0], x[1], x[2]))
    out = []
    for _, _, aid, ev in rows[:5]:
        a = ev.act
        h = ev.block
        en_what, text = _block_reason_text(h, lang)
        alts = []
        for alt in a.raw.get("alternatives") or []:
            alt_id = alt.get("activity_id")
            alt_ev = evals.get(alt_id)
            if alt_id in placed or (alt_ev is not None and alt_ev.block is None and alt_id not in ctx.dismissed):
                # 代わりの案の注記は英訳が無ければ公式ページの確認を促す
                note = alt.get("note")
                alts.append(
                    Alternative(
                        activity_id=alt_id,
                        title=ctx.data.activities[alt_id].name(lang),
                        note=arg_text(("q", note), lang) if note else note,
                    )
                )
        out.append(
            Excluded(
                activity_id=aid,
                title=a.name(lang),
                reason=ExcludedReason(rule_id=h.rule.id, level=h.rule.level, text=text),
                alternatives=alts,
            )
        )
    return out


def _said_word(tag: str, evidence: str, lang: str) -> str:
    """利用者が言った関心の語（「滝を見に行きたい」なら「滝」）。タグ名より本人の言葉で言うために使う。"""
    from app.usecases.planning.read.preference_mentions import INTEREST_WORDS, en_word, mask_place_names

    ja, en = INTEREST_WORDS[cast(Any, tag)]
    evidence = mask_place_names(evidence)  # 「鳥海の滝」の「海」を拾わない
    match = re.search(
        en_word(en) if lang == "en" or not re.search(r"[ぁ-ゖァ-ヺ一-龯]", evidence) else ja, evidence, re.I
    )
    return match[0] if match else ""


def blocked_wish_notes(res: AssembleResult, ctx: PlanContext, lang: str = "ja") -> list[str]:
    """言われた関心の体験が安全の規則（GATE-*）でどれも入らなかったとき、その理由を 1 文で言う。"""
    if res.plan is None:
        return []
    placed = {it.act.id for it in res.plan.items if it.act}
    placed_tags = {tag for it in res.plan.items if it.act for tag in (it.act.primary_tag, it.act.secondary_tag) if tag}
    out = []
    for tag, interest in ctx.interests.items():
        if (
            not interest.evidence
            or interest.evidence not in ctx.said
            or interest.avoid
            or interest.mean <= 0
            or tag in placed_tags
        ):
            continue
        blocked = [
            ev
            for aid, ev in res.evals.items()
            if ev.block is not None
            and ev.block.rule.id.startswith("GATE-")
            and aid not in placed
            and tag in (ev.act.primary_tag, ev.act.secondary_tag)
            and aid not in ctx.dismissed
        ]
        # 安全の規則以外の理由（時間・点数）で入らなかった候補があるなら、規則のせいとは言えない
        spare = any(
            ev.block is None
            and aid not in placed
            and aid not in ctx.dismissed
            and tag in (ev.act.primary_tag, ev.act.secondary_tag)
            for aid, ev in res.evals.items()
        )
        if not blocked or spare:
            continue
        hit = blocked[0].block
        assert hit is not None  # blocked は block のある評価だけ
        if hit.rule.id == "GATE-ROAD-1" and res.winter_road_closed:
            continue  # 冬期閉鎖は note.winter_road が言っている
        label = _said_word(tag, interest.evidence, lang) or tag_label(ctx.data, tag, lang)
        if hit.rule.id == "GATE-SOLO-3":
            out.append(t("note.wish_solo_winter", lang, label=label))
        else:
            _, reason = _block_reason_text(hit, lang)
            out.append(t("note.wish_blocked", lang, label=label, reason=reason.removesuffix(".")))
    return out


def notes(res: AssembleResult, ctx: PlanContext, lang: str = "ja") -> list[str]:
    out = []
    if res.plan:
        first = next((it for it in res.plan.items if it.act), None)
        if first is not None and first.act is not None and ctx.start < DAY_START:
            travel = assemble.travel_leg(ctx, None, first.act.first_site)[0]
            if first.begin - ctx.start - travel >= 30:
                out.append(t("note.early_wait", lang, t=hm(first.begin)))
        out.extend(
            t(k, lang)
            for it in res.plan.items
            for k in it.lunch_checks
            if k in ("lunch.named_unavailable", "lunch.none_near")
        )
    if res.count_unavailable:
        out.append(t("note.count_unavailable", lang))
    if res.winter_road_closed:
        out.append(t("note.winter_road", lang))
    out.extend(blocked_wish_notes(res, ctx, lang))
    for aid in res.dropped_pins:
        a = ctx.data.activities.get(aid)
        ev = Evaluator(ctx).all(mode_for(ctx, ctx.data.site_of(a).area))[aid] if a else None
        reason = unavailable_reason(ctx, a, ev, lang) if ev else t("experience.reason.conditions", lang)
        out.append(t("note.pin_dropped", lang, title=a.name(lang) if a else aid, reason=reason))
    if res.plan is None:
        if res.search_areas and set(res.search_areas) != set(ctx.data.areas):
            names = t("sep.list", lang).join(area_name(ctx.data, a, lang) for a in res.search_areas)
            out.append(t("note.none_in_areas", lang, names=names))
        else:
            out.append(t("note.none_found", lang))
    return list(dict.fromkeys(out))


def area_of(res: AssembleResult, ctx: PlanContext, lang: str = "ja") -> Area | None:
    if res.plan is None:
        return None
    return Area(id=res.plan.area, name=area_name(ctx.data, res.plan.area, lang))


def travel_note(ctx, lang="ja"):
    text = (
        "Travel times are estimates from road distances. Check road closures, seasonal closures and bear sightings on the day."
        if lang == "en"
        else "移動時間は道路の距離からの目安です。通行止め・季節閉鎖・クマの出没は当日に確認してください。"
    )
    if not ctx.has_car:
        text += (
            " Without a car, driving times are still used (bus and taxi waits are not included)."
            if lang == "en"
            else "車なしでも車の所要時間で組んでいます（バス・タクシーの待ち時間は含みません）。"
        )
    return text
