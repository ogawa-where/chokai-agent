"""状況の事実と試し組みから、聞く価値のある問いを作る（I/O はしない）。"""

import re
from collections import Counter
from collections.abc import Sequence
from typing import Any, cast

from app.catalog.activity_store import Activity
from app.schemas.plan import (
    Dismissed,
    Interest,
    PlanAction,
    PlanPayload,
    PlanState,
    Question,
    QuestionCandidate,
    QuestionOption,
)
from app.usecases.i18n import t
from app.usecases.planning.apply import preferences
from app.usecases.planning.apply.preferences import push_history
from app.usecases.planning.core import verify
from app.usecases.planning.core.assemble import PEAK_TAGS, AssembleResult, Evaluator, in_peak, is_usable, mode_for
from app.usecases.planning.core.dates import md_label
from app.usecases.planning.core.gates import bear_notices, booking_deadline
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.scoring import SEASON_RANGES, base_score, days_to_range, weighted
from app.usecases.planning.write import render, render_assumptions, voi
from app.usecases.planning.write.intake_cards import fill_answers

PREF_BUDGET = 1
MAX_ASSEMBLIES = 8
# 好みの問いは、入れ替わる体験が 1 件以上のときに聞く
PREF_MIN_CHANGED = 1
# クマの注意確認は対象が広いため、4体験以上の変更に絞る。禁止の門は常に維持。
BEAR_MIN_CHANGED = 4
LEGACY = {"has_car", "effort", "interest"}


def _premise(state, key, reason):
    if key not in ("has_car", "effort"):
        return
    for marker in (key, f"premise:{key}", f"skip:{key}:{reason}"):
        if marker not in state.asked:
            state.asked.append(marker)


# 会話に出る答えの文。key → ((日本語の答え 2 つ), (English answers 2))
_ANSWERS = {
    "peak": (
        ("見ごろを優先してください", "見ごろにはこだわりません"),
        ("Please prioritize seasonal spots.", "No need to prioritize them."),
    ),
    "rain": (
        ("屋内中心でお願いします", "雨でも外を歩きたいです"),
        ("Please keep it mostly indoors.", "I'd like to walk outside even in rain."),
    ),
    "booking": (
        ("予約して行きます", "予約なしで行ける体験にしてください"),
        ("I'll book it.", "Please choose an experience without booking."),
    ),
    "bear": (
        ("入れてください", "ほかの体験にしてください"),
        ("Please include it.", "Please choose another experience."),
    ),
    "walk": (
        ("らくな体験だけにしてください", "少し歩いてもかまいません"),
        ("Please include easy walks only.", "Some longer walking is fine."),
    ),
    "repeat": (
        ("別の場所でお願いします", "同じ場所でもかまいません"),
        ("Please choose different places.", "Revisiting the same places is fine."),
    ),
}
# key → (English, 日本語)：その問いに答えると何が変わるか
_EFFECTS = {
    "booking": (
        "Keep the booked experience or replace it with one needing no booking",
        "予約して中心の体験に行くか、予約不要の体験に替える",
    ),
    "bear": ("Keep the chosen experience or choose somewhere else", "中心の体験を残すか、ほかの体験に替える"),
    "rain": ("Favor indoor experiences or include outdoor walks in rain", "屋内中心にするか、雨でも屋外の散策を含める"),
    "peak": ("Prioritize experiences in their best season", "見ごろの体験を優先する"),
    "walk": (
        "Change the walking limit while keeping age and accessibility checks",
        "年齢・利用条件の判定を保ち、歩く量の上限を変える",
    ),
    "effort": ("Change the walking limit", "歩く量の上限を変える"),
    "has_car": ("Choose places reachable with the chosen transport", "移動手段に合わせて行ける体験を選ぶ"),
    "interest": ("Prioritize experiences matching your interests", "関心に合う体験を優先する"),
    "repeat": ("Favor places absent from the previous plan", "前回のプランにない体験を優先する"),
}


def _opts(key: str, pairs: list[tuple[str, Any]]) -> list[tuple[str, PlanAction]]:
    return [(label, PlanAction(kind="set_condition", key=key, value=value)) for label, value in pairs]


# 試し組みの結果：（状況, 組んだ結果）
_Probe = tuple[PlanContext, AssembleResult]


class _Candidates:
    """問いの候補を作る作業場。状態は変えず、試し組み（probe）は共有して MAX_ASSEMBLIES 回までにする。"""

    def __init__(self, state: PlanState, ctx: PlanContext, lang: str):
        self.state, self.ctx, self.lang, self.en = state, ctx, lang, lang == "en"
        self.candidates: list[QuestionCandidate] = []
        self.cache: dict[str, _Probe] = {}
        self.base = cast(_Probe, self.probe(state))  # 空の試し組みの入れ物への最初の呼びなので None にならない

    def probe(self, st: PlanState) -> _Probe | None:
        key = st.model_dump_json(exclude={"history", "asked", "learned"})
        if key not in self.cache:
            if len(self.cache) >= MAX_ASSEMBLIES:
                return None
            self.cache[key] = verify.assemble_day(st, self.ctx.now, self.ctx.weather, self.ctx.data)
        return self.cache[key]

    def preference_material(self, left: _Probe, right: _Probe, minimum: int | None = None) -> str | None:
        reason = voi.material(*left, *right)
        if reason == "status":
            return reason
        before = {it.act.id for it in left[1].plan.items if it.act} if left[1].plan else set()
        after = {it.act.id for it in right[1].plan.items if it.act} if right[1].plan else set()
        return (
            reason
            if max(len(before - after), len(after - before)) >= (PREF_MIN_CHANGED if minimum is None else minimum)
            else None
        )

    def changes(
        self, alternatives: list[PlanState], preference: bool = False, minimum: int | None = None
    ) -> str | None:
        for alt in alternatives:
            result = self.probe(alt)
            if result is None:
                return None
            reason = (
                self.preference_material(self.base, result, minimum)
                if preference
                else voi.material(*self.base, *result)
            )
            if reason:
                return reason
        return None

    def changed(self, key: str, value: Any) -> PlanState:
        alt = self.state.model_copy(deep=True)
        if key in ("weather_mode", "peak_first", "avoid_previous"):
            setattr(alt, key, value)
        elif key == "interest":
            alt.interests[value] = Interest(mean=2, n=1, status="confirmed")
        else:
            cond = getattr(alt.conditions, key)
            cond.value, cond.status = value, "confirmed"
        return alt

    def add(
        self,
        id: str,
        key: str,
        value: float,
        why: str,
        topic: str,
        text: str,
        choices: list[tuple[str, PlanAction]],
        facts: Sequence[str] = (),
        kind: str = "preference",
        effect: str | None = None,
    ) -> None:
        state, lang, en = self.state, self.lang, self.en
        answered = key in ("booking", "bear") and any(
            h.kind == "set_condition" and h.target == key for h in state.history
        )
        if f"q:{id}" in state.asked or key in state.asked or answered:
            return
        options = [
            QuestionOption(label=label, answer=_ANSWERS[key][en][i] if key in _ANSWERS else label, action=action)
            for i, (label, action) in enumerate(choices)
        ]
        if key in LEGACY:
            question = Question(key=key, text=text, options=options)
            fill_answers(question, lang)
        options.append(
            QuestionOption(
                label=t("intake.skip", lang),
                answer=t("answer.skip", lang),
                skip=True,
                action=PlanAction(kind="skip_question", key=key),
            )
        )
        self.candidates.append(
            QuestionCandidate(
                id=id,
                key=key,
                kind=kind,
                value=value,
                why=why,
                topic=topic,
                effect=effect or _EFFECTS[key][0 if en else 1],
                text=text,
                facts=list(facts),
                options=options,
            )
        )

    def booking_and_bear(self, aid: str, act: Activity) -> None:
        """中心の体験の予約（締切前なら）とクマの注意を、聞く価値があれば候補にする。"""
        state, ctx, lang, en = self.state, self.ctx, self.lang, self.en
        name = act.name(lang)
        booking = act.raw.get("booking") or {}
        deadline = booking_deadline(act, ctx.day)
        if booking.get("required") and (deadline is None or ctx.now <= deadline):
            lead = booking.get("lead_time_days")
            reason = f"{name} needs a reservation" if en else f"{name}は予約が必要です"
            detail = (f" ({lead} days ahead)" if en else f"（{lead}日前まで）") if lead is not None else ""
            text = (
                f"{reason}{detail}. Will you be able to book it?"
                if en
                else f"{reason}{detail}。予約して行けそうですか？"
            )
            self.add(
                f"booking:{aid}",
                "booking",
                0.95,
                reason,
                "whether you can book" if en else "予約して行けるか",
                text,
                _opts(
                    "booking",
                    [
                        ("Book it" if en else "予約して行く", "keep"),
                        ("Choose an experience without booking" if en else "予約なしで行ける体験にする", "drop"),
                    ],
                ),
                [name, "reservation" if en else "予約"] + ([str(lead)] if lead is not None else []),
                "feasibility",
            )
        block, notices = bear_notices(act, ctx, act.indoor_outdoor != "indoor")
        alt = state.model_copy(deep=True)
        alt.focus = None
        alt.pinned = {s: a for s, a in alt.pinned.items() if a != aid}
        alt.dismissed.append(Dismissed(id=aid))
        if not block and notices and self.changes([alt], preference=True, minimum=BEAR_MIN_CHANGED):
            reason = f"There are bear notices around {name}" if en else f"{name}の周辺ではクマの出没情報があります"
            self.add(
                f"bear:{aid}",
                "bear",
                0.85,
                reason,
                "whether to include it" if en else "それでも入れるか",
                f"{reason}. Would you still like to include it?" if en else f"{reason}。それでも入れますか？",
                _opts(
                    "bear",
                    [
                        ("Include it" if en else "入れる", "keep"),
                        ("Choose another experience" if en else "ほかの体験にする", "drop"),
                    ],
                ),
                [name, "bear" if en else "クマ"],
            )

    def rain(self, day: str) -> None:
        """天気が自動のとき、雨の日版にするか（屋内中心か雨でも外か）を、プランが変わるなら候補にする。"""
        state, ctx, lang, en, base = self.state, self.ctx, self.lang, self.en, self.base
        concern = "rain_concern" in state.asked
        if state.weather_mode == "auto" and base[1].plan and (base[1].plan.mode == "rain" or concern):
            rain, fair = (
                self.probe(self.changed("weather_mode", "rain")),
                self.probe(self.changed("weather_mode", "fair")),
            )
            # 名指しした体験の可否が雨で変わる場合も、雨の方針を尋ねる理由になる
            requested = {
                h.target for h in state.history if h.kind in ("choose", "named") and h.target in ctx.data.activities
            }

            def requested_in(result):
                return (
                    {it.act.id for it in result[1].plan.items if it.act and it.act.id in requested}
                    if result and result[1].plan
                    else set()
                )

            requested_changes = requested_in(rain) != requested_in(fair)
            if rain and fair and (self.preference_material(rain, fair) or concern or requested_changes):
                summary = render_assumptions.weather_summary(base[1], base[0], lang)
                pop = (
                    (f" ({summary.pop}% chance)" if en else f"（降水確率{summary.pop}%）")
                    if summary.pop is not None
                    else ""
                )
                reason = f"Rain is forecast for {day}{pop}" if en else f"{day}は雨の予報{pop}です"
                if summary.text and not re.search(
                    "雨|雪", summary.text
                ):  # 予報の文は雨を言わない曇り（降水確率が高いだけ）。文と矛盾させない
                    reason = (
                        f"{day} is forecast to be cloudy{pop}, but rain looks likely"
                        if en
                        else f"{day}は{summary.text}の予報{pop}ですが、雨になりそうです"
                    )
                if base[1].plan.mode != "rain":
                    reason = t("intake.rain_concern", lang)
                text = (
                    f"{reason}. Shall I keep it mostly indoors, or would you still like to walk outside?"
                    if en
                    else f"{reason}。屋内中心で組みますか、それとも雨でも外を歩きますか？"
                )
                if "rain_outdoor" in state.learned and base[1].plan.mode == "rain":
                    previous = (
                        (
                            "you wanted to walk outside even in rain"
                            if state.learned["rain_outdoor"]
                            else "you preferred indoor experiences in rain"
                        )
                        if en
                        else (
                            "雨でも外を歩きたいとのことでした"
                            if state.learned["rain_outdoor"]
                            else "屋内中心で回るとのことでした"
                        )
                    )
                    text = (
                        f"Last time {previous}; {reason[0].lower() + reason[1:]}. Would you like the same approach this time?"
                        if en
                        else f"前回は、{previous}。{day}は雨の予報ですが、今回も同じ方針で組みますか？"
                    )
                self.add(
                    "rain",
                    "rain",
                    0.8,
                    reason,
                    "whether to keep it indoors" if en else "屋内中心にするか",
                    text,
                    _opts(
                        "weather_mode",
                        [
                            ("Mostly indoors" if en else "屋内中心で", "rain"),
                            ("Walk outside even in rain" if en else "雨でも外を歩きたい", "fair"),
                        ],
                    ),
                    [day, ("rain" if "rain_outdoor" in state.learned else "Rain") if en else "雨"]
                    if base[1].plan.mode == "rain"
                    else [],
                )

    def peak(self, day: str) -> None:
        """見ごろの体験があるとき、見ごろを優先するかを、プランが変わるなら候補にする。"""
        state, ctx, lang, en = self.state, self.ctx, self.lang, self.en
        ev = Evaluator(ctx)
        usable = [
            a
            for a in ctx.data.activities.values()
            if is_usable(ev.all(mode_for(ctx, ctx.data.site_of(a).area))[a.id], ctx)
            and ev.all(mode_for(ctx, ctx.data.site_of(a).area))[a.id].placements
        ]
        peaks = Counter(
            tag
            for a in usable
            if in_peak(a, ctx)
            for tag in a.season_tags
            if tag in PEAK_TAGS and days_to_range(ctx.day, *SEASON_RANGES[tag]) == 0
        )
        if state.peak_first is None and peaks and self.changes([self.changed("peak_first", True)], preference=True):
            tag = sorted(peaks, key=lambda x: (-peaks[x], x))[0]
            label = t("season." + tag, lang)
            # 見ごろの代表を、場所が重ならないよう 2 件選んで問いに示す
            representatives, sites = [], set()
            for a in sorted(usable, key=lambda a: (-weighted(base_score(a, ctx), 0), a.id)):
                if not in_peak(a, ctx) or tag not in a.season_tags or a.first_site in sites:
                    continue
                representatives.append(a.name(lang))
                sites.add(a.first_site)
                if len(representatives) == 2:
                    break
            examples = ", ".join(representatives) if en else "、".join(representatives)
            verb = "are" if tag in ("autumn_leaves", "alpine_flower") else "is"
            reason = (
                f"Around {day} the {label} {verb} at {'their' if verb == 'are' else 'its'} best"
                if en
                else f"{day}ごろは{label}の見ごろです"
            )
            examples_text = f" (such as {examples})" if en else f"（{examples}など）"
            text = (
                f"{reason}{examples_text}. Shall I put the best seasonal spots first?"
                if en
                else f"{reason}{examples_text}。見ごろの場所を優先しますか？"
            )
            if "peak_first" in state.learned:
                previous = (
                    (
                        "you prioritized seasonal spots"
                        if state.learned["peak_first"]
                        else "seasonal spots were not a priority"
                    )
                    if en
                    else (
                        "見ごろを優先されました"
                        if state.learned["peak_first"]
                        else "見ごろにこだわらないとのことでした"
                    )
                )
                text = (
                    f"Last time {previous}; {reason[0].lower() + reason[1:]}{examples_text}. Shall I use the same preference?"
                    if en
                    else f"前回は{previous}。{day}ごろは{label}の見ごろ{examples_text}ですが、今回も同じ方針で組みますか？"
                )
            self.add(
                "peak",
                "peak",
                0.7,
                reason,
                "whether to prioritize seasonal spots" if en else "見ごろを優先するか",
                text,
                _opts(
                    "peak_first",
                    [
                        ("Prioritize seasonal spots" if en else "見ごろを優先", True),
                        ("No preference" if en else "こだわらない", False),
                    ],
                ),
                [day, label, *representatives],
            )

    def walk(self) -> None:
        """小さな子や 75 歳以上と一緒で歩く量を控えめにしているとき、上げてよいかを候補にする。"""
        state, ctx, en = self.state, self.ctx, self.en
        weak = (
            preferences.has_weak_member(state)
            and state.conditions.effort.status == "inferred"
            and state.conditions.effort.value == "easy"
        )
        if weak and self.changes([self.changed("effort", "normal")], preference=True):
            reason = (
                (
                    "Since you'll have young children with you"
                    if ctx.youngest == "preschool"
                    else "Since someone aged 75 or over is joining you"
                )
                if en
                else ("小さなお子さんと一緒なので" if ctx.youngest == "preschool" else "75歳以上の方と一緒なので")
            )
            self.add(
                "walk",
                "walk",
                0.65,
                reason,
                "how much walking to include" if en else "歩く量",
                f"{reason}, shall I keep to easy walks only, or include some longer walking?"
                if en
                else f"{reason}、歩くのは らく な体験だけにしますか？少し歩く体験も入れてよいですか？",
                _opts(
                    "effort",
                    [
                        ("Easy walks only" if en else "らくな体験だけ", "easy"),
                        ("Some longer walking" if en else "少し歩いてもよい", "normal"),
                    ],
                ),
            )

    def conditions(self) -> None:
        """まだ既定のままの条件（車・歩く量・関心）が、変えるとプランに効くなら候補にする。"""
        state, ctx, lang, en = self.state, self.ctx, self.lang, self.en
        for key, values, weight in (
            ("has_car", [False], 0.45),
            ("effort", ["easy", "hard"], 0.5),
            ("interest", voi.interest_tags(ctx.data), 0.4),
        ):
            if (
                key in state.asked
                or (key != "interest" and getattr(state.conditions, key).status != "default")
                or (
                    key == "interest"
                    and ("experience" in state.asked or any(i.n or i.mean or i.avoid for i in state.interests.values()))
                )
            ):
                continue
            reason = self.changes([self.changed(key, v) for v in values])
            if not reason:
                continue
            feasibility = reason in ("blocked", "status") and key != "interest"
            text = t("intake.effort" if key == "effort" else "question." + key, lang)
            why = {
                "has_car": (
                    "whether you drive changes which places you can reach on this day",
                    "車の有無でこの日に行ける場所が変わるため",
                ),
                "effort": (
                    "walking preferences change the experiences in your plan",
                    "歩く量によって入る体験が変わるため",
                ),
                "interest": ("your interests change the experiences in your plan", "関心によって入る体験が変わるため"),
            }[key][0 if en else 1]
            if key == "has_car":
                if en:
                    text = "Will you be driving a car in Japan, or traveling without one?"
                pairs = [(t("question.car_yes", lang), True), (t("question.car_no", lang), False)]
            elif key == "effort":
                pairs = [(t("effort." + v, lang), v) for v in ("easy", "normal", "hard")]
            else:
                pairs = [(render.tag_label(ctx.data, v, lang), v) for v in values]
            self.add(
                key,
                key,
                (0.9 if key == "has_car" else 0.75) if feasibility else weight,
                why,
                {
                    "has_car": ("whether to drive" if en else "車で移動するか"),
                    "effort": ("how much walking to include" if en else "歩く量"),
                    "interest": ("which interests to prioritize" if en else "優先する関心"),
                }[key],
                (why[:1].upper() + why[1:] + ". " if en else why + "、") + text,
                _opts(key, pairs),
                kind="feasibility" if feasibility else "preference",
            )

    def repeat(self) -> None:
        """前回のプランの体験が今回も入るとき、別の場所を中心にするかを候補にする。"""
        state, lang, en, base = self.state, self.lang, self.en, self.base
        previous = (
            next((it.act for it in base[1].plan.items if it.act and it.act.id in state.previous_activities), None)
            if base[1].plan
            else None
        )
        if (
            previous
            and state.avoid_previous is None
            and self.changes([self.changed("avoid_previous", True)], preference=True)
        ):
            name = previous.name(lang)
            reason = f"Last time your plan included {name}" if en else f"前回のプランでは{name}を入れていました"
            text = (
                f"{reason}. Shall I focus on different places this time?"
                if en
                else f"{reason}。今回は別の場所を中心にしますか？"
            )
            if "avoid_previous" in state.learned:
                pref = state.learned["avoid_previous"]
                text = (
                    f"{reason}; you {'preferred different places' if pref else 'were happy to revisit'}. Shall I use the same preference?"
                    if en
                    else f"{reason}。前回は{'別の場所を選びました' if pref else '同じ場所でもよいとのことでした'}が、今回も同じ方針で組みますか？"
                )
            self.add(
                "repeat",
                "repeat",
                0.6,
                reason,
                "whether to choose different places" if en else "別の場所を中心にするか",
                text,
                _opts(
                    "avoid_previous",
                    [
                        ("Different places" if en else "別の場所で", True),
                        ("Revisiting is fine" if en else "同じ場所でもよい", False),
                    ],
                ),
                [name],
            )


def build_candidates(state: PlanState, ctx: PlanContext, lang: str = "ja") -> list[QuestionCandidate]:
    """聞く価値のある問いの候補を作る。入力の状態は変えず、試し組みは共有して 8 回までにする。"""
    if not (state.intake and "voi" in state.asked and "agentq" in state.asked):
        return []
    work = _Candidates(state, ctx, lang)
    aid = state.focus or next(iter(state.pinned.values()), None)
    act = ctx.data.activities.get(aid)
    if act and aid is not None:
        work.booking_and_bear(aid, act)
    day = md_label(ctx.day, lang)
    work.rain(day)
    work.peak(day)
    work.walk()
    work.conditions()
    work.repeat()
    return sorted(work.candidates, key=lambda c: (-c.value, c.id))


def _mark(state, candidate):
    premise_key = "effort" if candidate.key == "walk" else candidate.key
    state.asked = [m for m in state.asked if m != f"premise:{premise_key}" and not m.startswith(f"skip:{premise_key}:")]
    for marker in (
        f"q:{candidate.id}",
        *([f"qpref:{candidate.id}"] if candidate.kind == "preference" else []),
        *([candidate.key] if candidate.key in LEGACY else []),
    ):
        if marker not in state.asked:
            state.asked.append(marker)
    push_history(state, "question", candidate.id, candidate.why, candidate.topic)


def next_question(
    state: PlanState, ctx: PlanContext, lang: str = "ja"
) -> tuple[Question, list[QuestionCandidate]] | None:
    candidates = build_candidates(state, ctx, lang)
    for key in ("has_car", "effort"):
        cond = getattr(state.conditions, key)
        if key not in state.asked and cond.status == "default" and not any(c.key == key for c in candidates):
            _premise(state, key, "same_plan")
    offered = [c for c in candidates if c.kind == "feasibility"]
    if not offered and "q:stop" not in state.asked and sum(x.startswith("qpref:") for x in state.asked) < PREF_BUDGET:
        offered = [c for c in candidates if c.kind == "preference"][:4]
    if not offered:
        for c in candidates:
            _premise(state, c.key, "budget")
        if preferences.has_weak_member(state) and state.conditions.effort.status == "inferred":
            _premise(state, "effort", "weakest_member")
        return None
    chosen = offered[0]
    _mark(state, chosen)
    return Question(key=chosen.key, text=chosen.text, options=chosen.options, candidate_id=chosen.id), offered


def apply_choice(payload: PlanPayload, candidate_id: str) -> bool:
    chosen = next((c for c in payload.question_candidates if c.id == candidate_id), None)
    if chosen is None or payload.question is None:
        return False
    old = payload.question.candidate_id
    if old == candidate_id:
        return True
    st = payload.plan_state
    old_candidate = next((c for c in payload.question_candidates if c.id == old), None)
    remove = {f"q:{old}", f"qpref:{old}"}
    if old_candidate and old_candidate.key in LEGACY:
        remove.add(old_candidate.key)
    st.asked = [m for m in st.asked if m not in remove]
    st.history = [h for h in st.history if not (h.kind == "question" and h.target == old)]
    _mark(st, chosen)
    lead = payload.question.lead
    payload.question = Question(
        key=chosen.key, text=lead + chosen.text, lead=lead, options=chosen.options, candidate_id=chosen.id
    )
    return True


def stop_asking(state: PlanState) -> None:
    if "q:stop" not in state.asked:
        state.asked.append("q:stop")
    # key 自体は asked に足さず、聞かない値だけを前提として出す
    for key in ("has_car", "effort"):
        if getattr(state.conditions, key).status != "confirmed":
            for marker in (f"premise:{key}", f"skip:{key}:budget"):
                if marker not in state.asked:
                    state.asked.append(marker)


def answered_topics(state: PlanState) -> list[tuple[str, str]]:
    result = []
    aliases = {"rain": "weather_mode", "peak": "peak_first", "repeat": "avoid_previous", "walk": "effort"}
    for h in state.history:
        if h.kind != "question" or not h.target:
            continue
        key = h.target.split(":")[0]
        later = [a for a in state.history if a.seq > h.seq]
        if any(a.kind == "skip_question" and a.target == key for a in later):
            continue
        answered = any(a.kind == "set_condition" and a.target == aliases.get(key, key) for a in later)
        cond = getattr(state.conditions, aliases.get(key, key), None)
        answered = answered or bool(cond and cond.status == "confirmed")
        if answered and h.reason and h.change:
            result.append((h.reason, h.change))
    return result
