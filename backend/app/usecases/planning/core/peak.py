"""見ごろの行き先と、返事で伝えるタイミング（I/O は行わない）"""

from collections import Counter

from app.usecases.i18n import t
from app.usecases.planning.core.assemble import PEAK_TAGS, Evaluator, in_peak, mode_for
from app.usecases.planning.core.scoring import SEASON_RANGES, days_to_range, season_fit


def tags_for(act, day):
    return sorted(tag for tag in act.season_tags if tag in PEAK_TAGS and days_to_range(day, *SEASON_RANGES[tag]) == 0)


def signature(payload, data):
    if payload is None or payload.date is None:
        return ()
    return tuple(
        sorted(
            {
                (s.activity_id, tag)
                for s in payload.slots
                if s.activity_id in data.activities
                for tag in tags_for(data.activities[s.activity_id], payload.date)
            }
        )
    )


def should_announce(payload, previous, data):
    # 履歴の seq と前の行程だけで決める。同じ結果の説明を毎回は繰り返さない
    if payload.plan_state.peak_first is not True or payload.status not in ("ok", "no_plan"):
        return False
    if previous is None or previous.status not in ("ok", "no_plan"):
        return True
    last = max((h.seq for h in previous.plan_state.history), default=0)
    answered = any(
        h.seq > last and h.kind == "set_condition" and h.target == "peak_first" for h in payload.plan_state.history
    )
    return answered or (signature(payload, data) != signature(previous, data) and _chose_what_to_see(payload, previous))


def _chose_what_to_see(payload, previous):
    # 日・地域・関心・価値のどれかを変えた発話か。出発・交通・人数の変更で行程が変わっても見ごろの話は足さない
    a, b = payload.plan_state, previous.plan_state
    return (a.interests, a.values, a.focus, a.conditions.visit_date.value, a.conditions.areas.value) != (
        b.interests,
        b.values,
        b.focus,
        b.conditions.visit_date.value,
        b.conditions.areas.value,
    )


def result_text(res, ctx, slots, lang="ja"):
    # 見ごろの体験をタグごとにまとめる
    groups = {}
    for slot in slots:
        act = ctx.data.activities.get(slot.activity_id)
        if act and in_peak(act, ctx):
            # 体験ごとに見ごろのタグは1つ（札の理由と同じ season_fit）。サケの見学を「紅葉の見ごろ」と並べない
            for tag in [season_fit(act, ctx.day)[1]]:
                names = groups.setdefault(tag, [])
                if act.name(lang) not in names:
                    names.append(act.name(lang))
    if groups:
        if lang == "en":
            parts = [f"the {t('season.' + tag, lang)} at " + " and ".join(names) for tag, names in groups.items()]
            return "You can enjoy " + "; ".join(parts) + "."
        parts = [
            t("season." + tag, lang) + "の見ごろは" + "と".join(f"「{n}」" for n in names)
            for tag, names in groups.items()
        ]
        return "、".join(parts) + "で楽しめます。"

    # 見ごろなのに入れられなかった理由を、ブロックした規則の id から分類する（規則なしは距離・時間）
    evaluator = Evaluator(ctx)
    candidates = []
    for act in ctx.data.activities.values():
        if not in_peak(act, ctx) or (res.search_areas and ctx.data.site_of(act).area not in res.search_areas):
            continue
        ev = evaluator.all(mode_for(ctx, ctx.data.site_of(act).area))[act.id]
        rid = ev.block.rule.id if ev.block else ""
        reason = (
            "rain"
            if "WX" in rid or "RAIN" in rid
            else "season"
            if "SEASON" in rid
            else "closed"
            if "CLOSED" in rid
            else "time"
            if "TIME" in rid
            else "conditions"
            if rid
            else "time"
        )
        candidates.append((act, reason))
    reasons = Counter(r for _, r in candidates)
    reason = "time" if reasons["time"] else reasons.most_common(1)[0][0] if reasons else "season"
    matching = [a for a, r in candidates if r == reason]
    tag_counts = Counter(tag for a in matching for tag in tags_for(a, ctx.day))
    tag = sorted(tag_counts, key=lambda tag: (-tag_counts[tag], tag))[0] if tag_counts else None
    label = t("season." + tag, lang) if tag else ("seasonal experiences" if lang == "en" else "見ごろ")
    names = list(dict.fromkeys(a.name(lang) for a in matching if tag in tags_for(a, ctx.day)))[:2]
    if lang == "en":
        why = {
            "rain": "the rain forecast",
            "season": "seasonal availability",
            "closed": "closures",
            "conditions": "the day's conditions",
            "time": "travel distances and available time",
        }[reason]
        examples = " (such as " + " and ".join(names) + ")" if names else ""
        return f"Places for {label}{examples} could not be included because of {why}."
    why = {
        "rain": "雨の予報",
        "season": "季節の利用条件",
        "closed": "休業・休止",
        "conditions": "当日の利用条件",
        "time": "移動距離や時間の制約",
    }[reason]
    examples = "（" + "、".join(names) + "など）" if names else ""
    subject = label + "の見ごろの場所" if tag else "見ごろの体験"
    return f"{subject}{examples}は{why}のため入れられませんでした。"


def append_answer(text, payload, previous, data, lang="ja"):
    sentence = next((d.text for d in getattr(payload, "decisions", ()) if d.key == "peak"), None)
    if sentence and sentence not in text and should_announce(payload, previous, data):
        return text + (" " if lang == "en" and text else "") + sentence
    return text
