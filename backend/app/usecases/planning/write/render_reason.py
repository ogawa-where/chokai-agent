"""体験カードの「選んだ理由」の句を組み立てる。"""

from __future__ import annotations

import re
from typing import Any, cast

from app.catalog.activity_store import Activity
from app.schemas.plan import (
    Reason,
    ReasonFit,
)
from app.usecases.i18n import t
from app.usecases.planning.core.assemble import (
    Item,
    in_peak,
)
from app.usecases.planning.core.gates import rain_ok
from app.usecases.planning.core.plan_context import (
    PlanContext,
    tag_label,
)
from app.usecases.planning.core.scoring import season_fit
from app.usecases.text import clip_words


def liked_interests(ctx: PlanContext) -> list[str]:
    return [t for t, i in sorted(ctx.interests.items(), key=lambda x: (-x[1].mean, x[0])) if i.mean > 0 and not i.avoid]


# プランの中で 1 回だけ言えばよい副句（同行者・体力・交通・段差）。全カードで繰り返すと単調になる
_ONCE_PER_PLAN = {"child", "effort", "transit", "accessibility"}
# 主句の長さの上限（日本語の全角 40 字、英語は半角 60 字でほぼ同じ幅）
_MAIN_CLAUSE_MAX = (40, 60)


# 引用は短い語句だけ（依頼文を丸ごと引くと「『…考えてほしい』とのことなので」のように不自然になる）
_QUOTE_MAX = (20, 40)


def _quotable(evidence: str, lang: str) -> bool:
    if lang == "en":
        return (
            len(evidence.split()) >= 2
            and not re.search(r"[ぁ-ゖァ-ヺ一-龯]", evidence)
            and len(evidence) <= _QUOTE_MAX[1]
        )
    return 4 <= len(evidence) <= _QUOTE_MAX[0]


def join_clauses(clauses: list[str], lang: str) -> str:
    """理由の句を文につなぐ。「…ので」で終わる句は次の句へ「、」でつなぐ。"""
    if lang == "en":
        return ". ".join(clauses)
    out = ""
    for i, clause in enumerate(clauses):
        if i:
            out += "、" if clauses[i - 1].endswith("ので") else "。"
        out += clause
    return out


class _ReasonParts:
    """1 つの体験の理由の句を集める。add は句の文を返しながら、コードと「合う点」の札を記録する。"""

    def __init__(self, it: Item, ctx: PlanContext, lang: str, used: set[str] | None):
        self.it, self.ctx, self.lang, self.used = it, ctx, lang, used
        self.a = cast(Activity, it.act)  # 呼ぶのは体験の入った行だけ
        self.codes: list[Any] = []  # Reason.code が取る決まった語のどれか（先頭が主句の code）
        self.fits: list[ReasonFit] = []
        self.sub: list[str] = []  # 副句（最大 2 つ）

    def add(self, code: str, key: str, label: str | None = None, fit_key: str | None = None, **args: Any) -> str:
        self.codes.append(code)
        if label:
            self.fits.append(ReasonFit(key=fit_key or code, label=label))
        return t(key, self.lang, **args)

    def peak_clause(self) -> str:
        tag = season_fit(self.a, self.ctx.day)[1]
        season = t("season." + tag, self.lang)
        plural = tag in ("autumn_leaves", "alpine_flower")
        return self.add(
            "season",
            "reason.peak" if plural else "reason.peak_single",
            t("fit.peak", self.lang, season=season),
            season=season,
        )

    def value_clause(self, value: str) -> str:
        ctx, lang = self.ctx, self.lang
        return self.add(
            "value",
            "reason.value",
            ctx.data.value_labels[value][f"short_{lang}"],
            fit_key=f"value:{value}",
            wish=t(f"value.wish.{value}", lang),
        )

    def secondary(self, code: str, key: str, label: str | None = None, **args: Any) -> None:
        if len(self.sub) >= 2:
            return
        if code in _ONCE_PER_PLAN and self.used is not None:
            if code in self.used:
                return
            self.used.add(code)
        self.sub.append(self.add(code, key, label, **args))

    def pinned(self) -> Reason:
        """体験カードで選んだ・ピン留めした体験の理由。"""
        a, ctx, lang = self.a, self.ctx, self.lang
        # 体験カードで選んだ体験は、利用者がピン留めしたのではないので「あなたが選んだ体験」と書く。
        chose = a.id not in ctx.explicit_pins
        text = self.add(
            "pinned", "reason.chosen" if chose else "reason.pinned", t("fit.chosen" if chose else "fit.pinned", lang)
        )
        clauses = [text]
        # 選んだ価値が中心の体験を固定したときは、その価値にも触れる
        pinned_value = next((v for v in ctx.chosen_values if ctx.data.value_tags.get(a.id, {}).get(v) == 2), None)
        if pinned_value:
            clauses.append(self.value_clause(pinned_value))
        if ctx.peak_first is True and in_peak(a, ctx):
            clauses.insert(1, self.peak_clause())
        return Reason(
            code="pinned",
            text=(". " if lang == "en" else "。").join(clauses),
            codes=self.codes,
            clauses=clauses,
            fits=self.fits,
        )

    def main(self, allow_variety: bool) -> tuple[list[str], str | None]:
        """主句（価値・関心・季節・ばらつきのいずれか）。戻りは（句, 価値で選ばれたか）。"""
        a, ctx, lang = self.a, self.ctx, self.lang
        clauses = []
        liked = liked_interests(ctx)
        tag_hit = next((tag for tag in (a.primary_tag, a.secondary_tag) if tag in liked), None)
        _, season_tag = season_fit(a, ctx.day)
        value_hit = next((v for v in ctx.chosen_values if ctx.data.value_tags.get(a.id, {}).get(v) == 2), None)
        if value_hit:
            clauses.append(self.value_clause(value_hit))
        if tag_hit:
            interest = ctx.interests[tag_hit]
            code = "interest" if interest.status == "confirmed" else "interest_inferred"
            label = tag_label(ctx.data, tag_hit, lang)
            # 本人の言葉は発話に実在する語句なので、推定の関心でも引く。ただし一語だけ（『滝』）は引かずタグで言う。
            # 主句は日本語 40 字・英語 60 字までなので、引用は枠の分を引いて切る
            if interest.evidence and interest.evidence in ctx.said and _quotable(interest.evidence, lang):
                budget = _MAIN_CLAUSE_MAX[lang == "en"] - len(t("reason.quote", lang, evidence=""))
                evidence = clip_words(interest.evidence, budget)
                clauses.append(self.add(code, "reason.quote", label, fit_key=tag_hit, evidence=evidence))
            else:
                clauses.append(self.add(code, f"reason.{code}", label, fit_key=tag_hit, tag=label))
        elif not value_hit and season_tag:
            season = t(f"season.{season_tag}", lang)
            peak = ctx.peak_first is True and in_peak(a, ctx)
            clauses.append(self.peak_clause() if peak else self.add("season", "reason.season", season, season=season))
        elif not value_hit and liked and allow_variety:
            clauses.append(self.add("variety", "reason.variety", tag=tag_label(ctx.data, liked[0], lang)))
        return clauses, value_hit

    def add_secondary_clauses(self, mode: str) -> None:
        """副句：見ごろ・雨・子ども・体力・公共交通・時間帯・バリアフリーを、最大 2 つまで。"""
        a, it, ctx, lang, secondary = self.a, self.it, self.ctx, self.lang, self.secondary
        # 価値の主句でも見ごろを副句の先頭に残す
        if ctx.peak_first is True and in_peak(a, ctx) and "season" not in self.codes:
            self.sub.insert(0, self.peak_clause())
            self.sub = self.sub[:2]
        if mode == "rain":
            if a.indoor_outdoor == "indoor" or a.weather <= 1:
                secondary("rain", "reason.rain", t("fit.rain", lang))
            elif a.weather == 2 and rain_ok(a):
                secondary("rain", "reason.rain_walk", t("fit.rain", lang))
        if ctx.youngest != "none" and a.difficulty == 1:
            suffix = "_inferred" if ctx.youngest_status != "confirmed" else ""
            secondary("child", "reason.child" + suffix, t("fit.child" + suffix, lang), duration=duration_label(a, lang))
        # 体力の句は歩く体験にだけ（入浴・ひと休みに「平らな道」は合わない）。推定の体力は言い切らない
        walk = a.category != "rest" and "onsen" not in (a.primary_tag, a.secondary_tag)
        inferred = "" if ctx.effort_status == "confirmed" else "_inferred"
        if walk and ctx.effort == "easy" and a.difficulty == 1:
            secondary("effort", "reason.easy" + inferred, t("fit.easy" + inferred, lang))
        elif walk and ctx.effort == "hard" and a.difficulty >= 3:
            secondary("effort", "reason.hard" + inferred, t("fit.hard" + inferred, lang))
        if not ctx.has_car and set(a.access_modes) & {"train", "route_bus", "shuttle_bus", "shared_taxi", "ferry"}:
            secondary("transit", "reason.transit", t("fit.transit", lang))
        if it.start == 1 and it.span == 1:
            secondary("lunch", "reason.lunch")
        elif it.start == 2 and ("onsen" in (a.primary_tag, a.secondary_tag) or a.category == "rest"):
            secondary("afternoon", "reason.afternoon")
        elif it.start == 0 and a.indoor_outdoor == "outdoor":
            secondary("morning", "reason.morning")
        accessibility = a.raw.get("accessibility") or {}
        if (ctx.has_75plus or ctx.wheelchair) and accessibility.get("wheelchair") == "accessible":
            confirmed = (ctx.has_75plus and ctx.has_75plus_status == "confirmed") or (
                ctx.wheelchair and ctx.wheelchair_status == "confirmed"
            )
            suffix = "" if confirmed else "_inferred"
            secondary("accessibility", "reason.accessibility" + suffix, t("fit.accessibility" + suffix, lang))


def reason_for(
    it: Item, ctx: PlanContext, mode: str, allow_variety: bool = True, lang: str = "ja", used: set[str] | None = None
) -> Reason:
    parts = _ReasonParts(it, ctx, lang, used)
    if it.pinned:
        return parts.pinned()
    clauses, value_hit = parts.main(allow_variety)
    main_code = parts.codes[0] if parts.codes else None
    # 価値が主句のときは、関心が副句の先頭になる
    parts.sub = clauses[1:] if value_hit else []
    if value_hit:
        clauses = clauses[:1]
    parts.add_secondary_clauses(mode)
    # 副句は別々の文にする（「、」でつなぐと読みにくい）。主句が無ければ最初の副句がカードの 1 行になる
    clauses.extend(parts.sub)
    if not clauses:
        clauses.append(parts.add("duration", "reason.duration", duration=duration_label(it.act, lang)))
    code = main_code or "none"
    if lang != "en" and clauses[-1].endswith("ので"):
        clauses[-1] += (
            "選びました"  # 続く句が無いのに「…ので」で切れた文にしない（続く句があれば join_clauses が「、」でつなぐ）
        )
    return Reason(code=code, text=join_clauses(clauses, lang), codes=parts.codes, clauses=clauses, fits=parts.fits)


def duration_label(a: Activity, lang: str = "ja") -> str:
    lo, hi = a.dmin, a.dmax

    def f(m: int) -> str:
        if m < 60:
            return t("dur.min", lang, m=m)
        return t("dur.hour", lang, h=m // 60) if m % 60 == 0 else t("dur.hour_min", lang, h=m // 60, m=m % 60)

    if lo and hi and lo != hi:
        # 単位が同じ範囲は「1–3 h」の形にそろえる
        if lo % 60 == 0 and hi % 60 == 0:
            return t("dur.range_h", lang, lo=lo // 60, hi=hi // 60)
        if hi < 60:
            return t("dur.range_min", lang, lo=lo, hi=hi)
        return t("dur.range", lang, lo=f(lo), hi=f(hi))
    if hi or lo:
        return t("dur.about", lang, d=f(hi or lo))
    return t(f"band.{a.band}", lang) if a.band in (1, 2, 3, 4) else ""
