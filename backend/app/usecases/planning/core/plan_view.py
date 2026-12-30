"""プランの行（slots）を読む小さな道具：体験の一覧・時刻・短い名前・時間帯と、直しの前後の説明文。"""

import re
from dataclasses import dataclass


@dataclass
class Named:
    """title() に渡す行の代わり（プランに無い体験の短い名前）。"""

    activity_id: str
    title: str


def rain_text_basis(text: str) -> str:
    """雨の日版で組んだ日の予報の文の種類。rain=雨を言っている、snow=雪だけ、cloudy=雨も雪も言わない（降水確率が高いだけ）。"""
    return "rain" if "雨" in text else "snow" if "雪" in text else "cloudy"


def rain_basis(p) -> str:
    """雨の日版で組んだ根拠。forecast=雨の予報、snow=雪の予報、asked=利用者が雨の日を選んだ、likely=くもりで降水確率が高い（くもりを「雨の予報」と言わないために使う）"""
    if not p.weather.available:
        return (
            "asked" if p.plan_state.weather_mode == "rain" else "forecast"
        )  # 予報が無いのに雨の日版にするのは利用者の指定のとき
    kind = rain_text_basis(p.weather.text or "")
    if kind == "cloudy":
        return "asked" if p.plan_state.weather_mode == "rain" else "likely"
    return "forecast" if kind == "rain" else "snow"


def activities(p):
    return {s.activity_id: s for s in p.slots if s.activity_id}


def minutes(t):
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def clock(m):
    return f"{m // 60}:{m % 60:02d}"


def title(slot, data, lang="ja"):
    if lang == "en":
        act = data.activities.get(slot.activity_id)
        return act.name(lang) if act else slot.title
    act = data.activities.get(slot.activity_id)
    if not act:
        return slot.title
    if "レンタサイクル" in act.title:
        return act.title.split("（")[0]
    quoted = re.findall(r"「([^」]+)」", act.title)
    if quoted:
        return min(reversed(quoted), key=len)
    site = data.sites.get(act.first_site)
    # 受け取ったデータの場所名・別名だけを使い、辞書を追加で読み込まない
    sources = [site.name] if site else [slot.title]
    sources += list(act.raw.get("aliases") or [])
    terms = list(
        dict.fromkeys(term.strip() for source in sources for term in [source, *re.split(r"[\s（）、()・]+", source)])
    )
    # 短い名前は行の題の中にある語だけ（場所が駅・道の駅のとき「JR遊佐駅を…に替えました」になった）
    return min(
        (
            term
            for term in terms
            if len(term) >= 3
            and any("あ" <= c <= "龯" for c in term)
            and term not in ("日帰り入浴", "周辺散策")
            and term in slot.title
        ),
        key=len,
        default=slot.title,
    )


def period(s, lang):
    k = (
        "evening"
        if s.after_sunset or minutes(s.start) >= 1020
        else "morning"
        if minutes(s.start) < 720
        else "afternoon"
    )
    return k if lang == "en" else dict(evening="夕方", morning="午前", afternoon="午後")[k]


def by_period(slots, data, lang):
    """時間帯ごとの短い名前（「午後に丸池様と旧青山本邸、夕方にあぽん西浜」）。"""
    out: dict[str, list[str]] = {}
    for x in slots:
        out.setdefault(period(x, lang), []).append(title(x, data, lang))
    return out


def _back_at(after, lang):
    """帰着の時刻は括弧にせず、独立した短い文にする"""
    if not after.return_leg:
        return ""
    return f" Back at {after.return_leg.time}." if lang == "en" else f"帰着は{after.return_leg.time}です。"


def describe_change(before, after, data, lang="ja", op=None):
    old, new = activities(before), activities(after)
    shared_old = [a for a in old if a in new]
    shared_new = [a for a in new if a in old]
    moved = [
        a
        for a in shared_new
        if period(new[a], lang) != period(old[a], lang) or shared_old.index(a) != shared_new.index(a)
    ]
    added, removed = [a for a in new if a not in old], [a for a in old if a not in new]
    if op == "time" and removed:
        names_gone = [title(old[a], data, lang) for a in removed]
        gone = (
            ", ".join(names_gone[:-1]) + " and " + names_gone[-1]
            if lang == "en" and len(names_gone) > 1
            else (", " if lang == "en" else "と").join(names_gone)
        )
        plural = lang == "en" and len(names_gone) > 1
        if added:
            names = (", " if lang == "en" else "と").join(title(new[a], data, lang) for a in added)
            start = clock(after.plan_state.conditions.start_time.value or 540)
            if (
                before.plan_state.conditions.start_time.value == after.plan_state.conditions.start_time.value
                and after.plan_state.conditions.end_time.value is not None
                and before.plan_state.conditions.end_time.value != after.plan_state.conditions.end_time.value
            ):
                # 帰りの時刻だけを変えたときは「〜までには」と言う（出発の言い方にしない）
                end = clock(after.plan_state.conditions.end_time.value)
                return (
                    f"{gone} {'do' if plural else 'does'} not fit before {end}, so I replaced {'them' if plural else 'it'} with {names}."
                    if lang == "en"
                    else f"{gone}は{end}までには入らないので、{names}にしました。"
                )
            return (
                f"{gone} {'do' if plural else 'does'} not fit from {start}, so I replaced {'them' if plural else 'it'} with {names}."
                if lang == "en"
                else f"{gone}は{start}からでは入らないので、{names}にしました。"
            )
        if lang == "en":
            text = f"{gone} no longer {'fit' if plural else 'fits'}, so I dropped {'them' if plural else 'it'}"
            return text + (f" — you're back at {after.return_leg.time}." if after.return_leg else ".")
        return f"{gone}は入らなくなったので外し" + (
            f"、帰着は{after.return_leg.time}です。" if after.return_leg else "ました。"
        )
    if op == "remove" and removed:
        gone = "、".join(title(old[a], data, lang) for a in removed)
        text = f"Removed {gone}" if lang == "en" else f"{gone}を外しました"
        if added:
            names = (
                ", ".join(title(new[a], data, lang) for a in added)
                if lang == "en"
                else "、".join(title(new[a], data, lang) for a in added)
            )
            text += f" and added {names} instead" if lang == "en" else f"。代わりに{names}を入れました"
        return text + ("." if lang == "en" else "。") + _back_at(after, lang)
    if len(added) == len(removed) == 1 and not moved:
        x, y = title(old[removed[0]], data, lang), title(new[added[0]], data, lang)
        text = f"Replaced {x} with {y}" if lang == "en" else f"{x}を{y}に替えました"
        return text + ("." if lang == "en" else "。") + _back_at(after, lang)
    if lang == "en":
        parts = [f"Moved {title(new[a], data, lang)} to the {period(new[a], lang)}" for a in moved]
        parts += [f"Added {title(new[a], data, lang)} in the {period(new[a], lang)}" for a in added]
        parts += [f"Removed {title(old[a], data, lang)}" for a in removed]
        parts = [p if i == 0 else p[:1].lower() + p[1:] for i, p in enumerate(parts[:3])] or ["Updated the plan"]
        return (
            (", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]) + "." + _back_at(after, lang)
        )
    # 動詞の連用形でつなぎ、最後だけ「ました」（「AとBを午前に移して、午後にCを入れて、Dを外しました」）
    stems = [f"{'と'.join(names)}を{p}に移し" for p, names in by_period([new[a] for a in moved], data, lang).items()]
    if added:
        stems.append(
            "、".join(
                f"{p}に" + "と".join(names) for p, names in by_period([new[a] for a in added], data, lang).items()
            )
            + "を入れ"
        )
    if removed:
        stems.append("と".join(title(old[a], data) for a in removed) + "を外し")
    if not stems and after.return_leg:
        return f"帰着を {after.return_leg.time} にしました。"
    text = (
        ("、".join(stems[:3]) + "ました")
        if stems
        else f"終了を{clock(after.plan_state.conditions.end_time.value or 1020)}にしました"
    )
    return text + "。" + _back_at(after, lang)
