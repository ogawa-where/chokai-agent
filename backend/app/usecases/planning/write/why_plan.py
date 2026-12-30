"""表示中の計画の根拠だけを返す。検索・生成・再計画は行わない。"""

import re

from app.schemas.plan import PlanPayload, PlanState, Slot
from app.usecases.planning.write.intake_cards import date_label

_LABELS = {
    "ja": dict(
        view="景色",
        learn="知ること",
        move="体を動かすこと",
        rest="のんびり",
        local="土地の暮らし",
        unique="ここだけの体験",
    ),
    "en": dict(
        view="scenery",
        learn="learning",
        move="being active",
        rest="relaxing",
        local="local life",
        unique="unique experiences",
    ),
}


def _plan_lead(payload: PlanPayload, lang: str) -> str:
    """条件の要約文（誰が・どう・いつ）から、答えの最初の一文を組む。"""
    # 条件の要約文（誰が・どう・いつ）を作る
    en = lang == "en"
    st, c = payload.plan_state, payload.plan_state.conditions
    values = (" / " if en else "・").join(_LABELS["en" if en else "ja"][v] for v in st.chosen_values)
    parts = [
        f"{c.party_size.value} " + ("person" if c.party_size.value == 1 else "people")
        if en
        else f"{c.party_size.value}人",
        ("by car" if c.has_car.value else "without a car") if en else ("車で" if c.has_car.value else "車なしで"),
    ]
    if st.child_count:
        parts.append(f"{st.child_count} children" if en else f"子ども{st.child_count}人を含む")
    elif c.youngest.value != "none":
        parts.append("with children" if en else "子ども連れ")
    if c.has_75plus.value:
        parts.append("with someone aged 75+" if en else "75歳以上の方を含む")
    if c.wheelchair.value:
        parts.append("with a wheelchair user" if en else "車いす利用あり")
    if c.effort.status == "confirmed":
        parts.append(
            (
                {"easy": "easy pace", "normal": "moderate effort", "hard": "active pace"}
                if en
                else {"easy": "体力負担は軽め", "normal": "体力負担は普通", "hard": "しっかり体を動かす"}
            )[c.effort.value]
        )

    def hm(minutes):
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    start = (
        payload.departure.time
        if payload.departure
        else (hm(c.start_time.value) if c.start_time.value is not None else None)
    )
    end = (
        payload.return_leg.time
        if payload.return_leg
        else (hm(c.end_time.value) if c.end_time.value is not None else None)
    )
    group = ", ".join(parts) if en else "・".join(parts)
    day = date_label(payload.date, lang) if payload.date else ""
    if en:
        route = f" from {st.origin.label}" if st.origin else ""
        times = f", from {start} to {end}" if start and end else ""
        conditions = f"for {group}" + (f" on {day}" if day else "") + route + times
        lead = f"I planned the day {conditions}."
        if values:
            lead += f" Your preference for {values} guided the choices."
    else:
        route = f"{st.origin.label}から" if st.origin else ""
        times = f" {start}〜{end}" if start and end else ""
        schedule = (route + times).strip()
        conditions = (day + "、" if day else "") + group + ("、" + schedule if schedule else "")
        lead = (
            (f"「{values}」を大事にしたいとのことで、" if values else "")
            + conditions.strip()
            + "の一日として組みました。"
        )
    return lead


def _slot_reason_lines(rows: list[Slot], specific: list[Slot], st: PlanState, en: bool) -> list[str]:
    """体験ごとの選定理由の行を組む。"""
    lines = []
    for slot in rows:
        facts = []
        if slot.reason and slot.reason.text:
            facts.append(slot.reason.text)
        hits = [v for v in st.chosen_values if (slot.value_tags or {}).get(v) == 2]
        if hits and not (slot.reason and "value" in [slot.reason.code, *slot.reason.codes]):
            labels = " / ".join(_LABELS["en" if en else "ja"][v] for v in hits)
            facts.append(
                f"A strong match for your choice: {labels}." if en else f"選んだ「{labels}」に強く合う体験です。"
            )
        if specific and slot.experience:
            facts.append(slot.experience)
        if not facts:
            facts.append(
                "No selection reason is recorded in this plan." if en else "このプランには選定理由の記録がありません。"
            )
        lines.append(f"・{slot.start} {slot.title} — " + " ".join(facts))
    return lines


def why_plan_answer(text: str, payload: PlanPayload, lang: str = "ja") -> str | None:
    if payload.status != "ok":
        return None
    # 「なぜ」の質問か、料金など別の質問かを見分ける
    q = re.sub(r"\s+", "", text.casefold())
    why = bool(re.search(r"なんで|なぜ|どうして|理由|\bwhy\b", text.casefold()))
    if re.search(r"無料|料金|休館|営業時間|入場料|\b(?:free|cost|price|closed|opening)\b", text.casefold()):
        return None
    if not why:
        return None
    activities = [s for s in payload.slots if s.kind == "activity"]

    def named(slot):
        title = re.sub(r"\s+", "", slot.title.casefold())
        # 「旧青山本邸の見学」への「旧青山本邸」のように、体験種別だけ省いた呼び方。
        short = re.sub(r"(?:の見学|の体験|周辺散策|の散策|の観賞)$", "", title)
        return title in q or (len(short) >= 3 and short in q)

    # 名指しされた体験があるか
    specific = [s for s in activities if named(s)]
    # 施設自体の歴史・料金等の「なぜ」は奪わない。
    included = bool(re.search(r"入って|入れた|含まれ|選ん|組ん|選ば|included|include|chosen|pick", text.casefold()))
    general = bool(
        re.search(
            r"(?:この|今の|今回の|その)(?:プラン|案|順番|順序)|(?:this|the|current)\s+(?:plan|order|itinerary)",
            text.casefold(),
        )
    )
    order = bool(re.search(r"(?:この)?(?:順番|順序)|\border\b", text.casefold()))
    if not ((specific and included) or general or order):
        return None
    en = lang == "en"
    st = payload.plan_state
    lead = _plan_lead(payload, lang)
    # 体験ごとの理由を並べる
    lines = [] if specific else [lead]
    stated_order = order and not specific  # 順番を聞かれたら、並びそのもの（時間帯の順）を先に答える
    if stated_order:
        lines.insert(0, _order_answer(payload, en))
    rows = specific or activities
    lines.extend(_slot_reason_lines(rows, specific, st, en))
    if not specific:
        # placed は昼食の位置と時刻。最短経路などの最適性は推測しない。
        decision = next((d for d in payload.decisions if d.key in ("order", "route", "lunch_position")), None)
        if decision is None:
            decision = next((d for d in payload.decisions if d.key == "placed"), None)
        if decision:
            lines.append(decision.text)
        elif order and not stated_order:
            lines.append("No reason for this order is recorded." if en else "この順番にした理由は記録されていません。")
    # 体験が多い日も全体の説明は5行まで。内容は省略せず同じ行にまとめる。
    if len(lines) > 5:
        lines = lines[:3] + [" / ".join(lines[3:-1]), lines[-1]]
    return "\n".join(lines)


_PERIOD = {
    "ja": {"morning": "午前", "lunch": "お昼", "afternoon": "午後"},
    "en": {"morning": "the morning", "lunch": "lunch", "afternoon": "the afternoon"},
}
_PERIOD_REASON = {
    "morning": (
        "{title}は午前の明るいうちに回れるので、先に入れています。",
        "{title} is best in the morning daylight, so it comes first.",
    ),
    "afternoon": (
        "{title}は歩いたあとの午後の締めにちょうどよいので、あとに入れています。",
        "{title} suits the afternoon after the walking, so it comes later.",
    ),
}


def _order_answer(payload: PlanPayload, en: bool) -> str:
    """「なぜこの順番？」に、時間帯の順であることと記録済みの時間帯の理由だけで答える（選んだ理由は言わない）。"""
    rows = [s for s in payload.slots if s.kind in ("activity", "lunch")]
    words = _PERIOD["en" if en else "ja"]
    groups: list[tuple[str, list[str]]] = []
    for s in rows:
        if not groups or groups[-1][0] != s.slot:
            groups.append((s.slot, []))
        groups[-1][1].append(f"{s.title} ({s.start})" if en else f"{s.title}（{s.start}）")
    order = (
        "; ".join(f"{words.get(slot, slot)}: " + ", ".join(names) for slot, names in groups)
        if en
        else "、".join(f"{words.get(slot, slot)}は" + "・".join(names) for slot, names in groups)
    )
    lines = [f"The plan runs in time-of-day order: {order}." if en else f"時間帯の順に並べています。{order}です。"]
    for s in rows:
        codes = {*(s.reason.codes if s.reason else []), s.reason.code if s.reason else ""}
        for period in ("morning", "afternoon"):
            if period in codes:
                lines.append(_PERIOD_REASON[period][en].format(title=s.title))
    return " ".join(lines) if en else "".join(lines)
