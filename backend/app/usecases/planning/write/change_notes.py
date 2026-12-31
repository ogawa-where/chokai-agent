"""依頼で変わった一日の中身を、組み直した結果から短い文にする。"""

import hashlib
import json

from app.catalog.activity_store import PlanningData
from app.schemas.plan import PlanPayload
from app.schemas.weather import WeatherContext
from app.usecases.i18n import t
from app.usecases.planning.core.assemble import AssembleResult, Evaluator, is_usable, mode_for
from app.usecases.planning.core.dates import sun_times
from app.usecases.planning.core.origin import state_origin_label
from app.usecases.planning.core.plan_context import SLOT_NAMES
from app.usecases.planning.core.plan_view import title
from app.usecases.planning.core.travel import round5, travel_minutes
from app.usecases.planning.write import render, render_notices


def join_en(items):
    parts = list(items)
    return ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else "".join(parts)


def date_swap_note(old_ids, new_ids, ctx, data: PlanningData, lang="ja"):
    """日付変更で体験が入れ替わったとき、替わった内容と外れた理由を言う。入れ替わらなければ空。"""
    gone = [a for a in dict.fromkeys(old_ids) if a not in new_ids]
    came = [data.activities[a].name(lang) for a in dict.fromkeys(new_ids) if a not in old_ids]
    if not gone:
        return ""
    evaluator = Evaluator(ctx)
    parts = []
    for aid in gone:
        act = data.activities[aid]
        ev = evaluator.all(mode_for(ctx, data.site_of(act).area))[aid]
        usable = ev.block is None and is_usable(
            ev, ctx
        )  # 入れられるのに選ばれなかった（日付が変わると固定が外れ、選び直される）
        parts.append(
            (
                act.name(lang),
                t("change.date_reselected", lang) if usable else render_notices.unavailable_reason(ctx, act, ev, lang),
            )
        )
    quote = lambda xs: ("、".join if lang == "ja" else join_en)(t("quote", lang, s=x) for x in xs)
    if len(parts) == 1 and len(came) == 1:
        return t("change.date_swap", lang, old=quote([parts[0][0]]), reason=parts[0][1], new=quote(came))
    reasons = dict.fromkeys(reason for _, reason in parts)  # 同じ理由の体験はまとめて言う
    sentences = [
        t("change.date_dropped", lang, old=quote([n for n, r in parts if r == reason]), reason=reason)
        for reason in reasons
    ]
    if came:
        sentences.append(t("change.date_added", lang, new=quote(came)))
    return join_notes(sentences, lang, t("sep.sentence", lang))


def join_notes(parts, lang="ja", separator=None):
    sep = separator or t("sep.notes", lang)
    return sep.join(p.strip().rstrip("。、. ") for p in parts if p and p.strip().rstrip("。、. "))


def outcome_notes(before, after, requests, targets, data, lang="ja", *, count_unavailable=False):
    notes = []
    for key, _value in requests:
        if not key:
            continue
        if key.startswith("count_"):
            period = key[6:]
            old = [s for s in before.slots if s.activity_id and (period == "total" or s.slot == period)]
            new = [s for s in after.slots if s.activity_id and (period == "total" or s.slot == period)]
            wanted = sum(targets.values()) if period == "total" else targets.get(period, 0)
            label = {"morning": "午前", "afternoon": "午後", "total": "一日"}[period]
            english = {"morning": "in the morning", "afternoon": "in the afternoon", "total": "to the day"}[period]
            if count_unavailable or len(new) < wanted:
                for p in ("morning", "afternoon") if period == "total" else (period,):
                    after.plan_state.day.counts[p] = sum(s.slot == p and bool(s.activity_id) for s in after.slots)
                notes.append(t("change.day.count_unavailable", lang, period=label if lang == "ja" else english))
                continue
            adding = len(new) >= len(old)
            changed = [
                s
                for s in (new if adding else old)
                if s.activity_id not in {x.activity_id for x in (old if adding else new)}
            ]
            titles = [data.activities[s.activity_id].name(lang) for s in changed]
            title = "、".join(f"「{x}」" for x in titles) if lang == "ja" else join_en(titles)
            if title:
                notes.append(
                    t(
                        "change.day.added" if adding else "change.day.reduced",
                        lang,
                        period=label if lang == "ja" else english,
                        titles=title,
                    )
                )
        elif key.startswith("lunch_"):
            row = next((s for s in after.slots if s.lunch and s.lunch.spot_id and not s.lunch.packed), None)
            previous = next((s for s in before.slots if s.lunch), None)
            near = after.plan_state.day.lunch_near
            anchor = near or (
                data.lunch_spots[after.plan_state.day.lunch_spot].site_id
                if after.plan_state.day.lunch_spot in data.lunch_spots
                else None
            )
            position = after.plan_state.day.lunch_position or "between"
            label = (
                data.sites[anchor].display_name(lang)
                if anchor in data.sites
                else (
                    {"morning": "午前の体験", "afternoon": "午後の体験", "between": "午前と午後の体験の中間"}
                    if lang == "ja"
                    else {
                        "morning": "the morning activities",
                        "afternoon": "the afternoon activities",
                        "between": "the route between activities",
                    }
                )[position]
            )
            if not row:
                notes.append(t("change.day.lunch_unavailable", lang, place=label))
                continue
            spot = data.lunch_spots[row.lunch.spot_id]
            minutes = (round5(travel_minutes(data, near, spot.site_id)[0]) or None) if near else row.travel_minutes
            travel = (
                (f"、車で約{minutes}分" if lang == "ja" else f", about {minutes} minutes by car")
                if minutes is not None and after.plan_state.conditions.has_car.value
                else ""
            )
            name = spot.name[lang]
            same = previous and not previous.lunch.packed and previous.lunch.spot_id == spot.id
            if not same and lang == "ja":
                travel = f"（{travel.lstrip('、')}）" if travel else ""
            if key == "lunch_spot" and not near:
                # 名指しの場所（「お昼は牧場で」）は「◯◯の近くの◯◯」と言わない。前の体験からの移動を添える
                notes.append(t("change.day.lunch_named", lang, name=name, travel=travel))
                continue
            notes.append(
                t(
                    "change.day.lunch_already" if same else "change.day.lunch_selected",
                    lang,
                    place=label,
                    name=name,
                    travel=travel,
                )
            )
    return join_notes(notes, lang)


# 移動・時刻だけを変える入口で共通に使うキー
LOGISTICS_KEYS = {"origin", "destination", "destination_same", "return_trip", "start_time", "end_time"}


def logistics_only(before, after):
    def comparable(st):
        obj = st.model_dump()
        for key in ("origin", "destination", "asked", "history", "edits", "prompted_time", "weather_sig"):
            obj.pop(key, None)
        for key in ("start_time", "end_time"):
            obj["conditions"].pop(key, None)
        return obj

    return before != after and comparable(before) == comparable(after)


def _condition_notes(after, keys, data, lang: str) -> tuple[list[str], bool]:
    """変えた条件（出発地・到着地・時刻）の文を集める。帰着の文を言ったかも返す。"""
    en = lang == "en"
    notes = []
    # 終わり時刻（未指定なら日の入りか 17:00 の早い方）
    clock = lambda n: f"{n // 60}:{n % 60:02}"
    st = after.plan_state
    end = st.conditions.end_time.value
    if end is None:
        finish = clock(min(1020, sun_times(after.date).sunset)) + (" (sunset)" if en else "（日の入り）")
    else:
        finish = clock(end)
    return_said = False
    for key in keys:
        if key == "origin" and st.origin:
            name = state_origin_label(st.origin, data, lang)
            notes.append(f"I changed the start to {name}." if en else f"出発地を{name}にしました。")
        elif key == "destination" and st.destination:
            name = state_origin_label(st.destination, data, lang)
            notes.append(f"I changed the finish point to {name}." if en else f"到着地を{name}にしました。")
        elif key in ("return_trip", "destination_same") and not return_said:
            return_said = True
            if after.return_leg:
                notes.append(
                    f"The day finishes back at the start at {after.return_leg.time}."
                    if en
                    else f"到着地を出発地と同じにしたので、帰着は{after.return_leg.time}です。"
                )
            else:
                notes.append(
                    f"With no set finish point, the day still ends at {finish}."
                    if en
                    else f"到着地は決めずにしたので、終わりは{finish}のままです。"
                )
        elif key == "start_time":
            departure = after.departure.time if after.departure else clock(st.conditions.start_time.value or 540)
            notes.append(f"Departure set to {departure}." if en else f"出発を{departure}にしました。")
        elif key == "end_time":
            notes.append(f"The day ends at {finish}." if en else f"終わりを{finish}にしました。")
    return notes, return_said


def _stop_diff_notes(before, after, data, lang: str, lunch_dropped: bool) -> list[str]:
    """外れた・入った・動いた体験の文を集める。"""
    en = lang == "en"
    notes = []
    old = {s.activity_id: s for s in before.slots if s.activity_id}
    new = {s.activity_id: s for s in after.slots if s.activity_id}
    removed = [title(s, data, lang) for aid, s in old.items() if aid not in new]
    added = [title(s, data, lang) for aid, s in new.items() if aid not in old]
    if removed and added:
        notes.append(
            (join_en(removed) + " no longer fits the new time window, so I replaced it with " + join_en(added) + ".")
            if en
            else "、".join(removed) + "は新しい時間に入らないので、" + "、".join(added) + "に替えました。"
        )
    else:
        for name in removed:
            notes.append(
                f"{name} no longer fits the new time window, so I removed it."
                if en
                else f"{name}は新しい時間に入らないので外しました。"
            )
        if added:
            notes.append("Added " + join_en(added) + "." if en else "、".join(added) + "を入れました。")
    if list(old) != list(new) and set(old) == set(new):
        names = " → ".join(title(s, data, lang) for s in new.values())
        notes.append(
            f"The stops stay the same, in this order: {names}." if en else f"行き先は同じで、順番を{names}にしました。"
        )
    else:
        moved = [s for aid, s in new.items() if aid in old and old[aid].start != s.start][:3]
        if moved:
            names = (join_en if en else "、".join)(
                f"{title(s, data, lang)} at {s.start}" if en else f"{title(s, data, lang)}が{s.start}" for s in moved
            )
            notes.append(
                (
                    f"The remaining stops are {names}."
                    if removed
                    else f"The stops are {names}."
                    if added
                    else f"The itinerary stays the same, with {names}."
                )
                if en
                else (
                    f"残りは、{names}になります。"
                    if removed
                    else f"体験の時刻は、{names}になります。"
                    if added
                    else f"行程は同じで、{names}になります。"
                )
            )
        elif not removed and not added and not lunch_dropped:
            notes.append("The itinerary and times stay the same." if en else "行程も時刻もそのままです。")
    return notes


def logistics_note(before, after, keys, data, lang="ja"):
    """条件の変更を先に言い、表示中の行程との差を続ける。"""
    en = lang == "en"
    notes, return_said = _condition_notes(after, keys, data, lang)
    # 外れた・入った体験と昼食の変化を言う
    lunch = lambda p: next((s for s in p.slots if s.lunch), None)
    b, a = lunch(before), lunch(after)
    lunch_dropped = bool(b and not a)
    notes.extend(_stop_diff_notes(before, after, data, lang, lunch_dropped))
    if lunch_dropped and b:
        notes.append(
            f"{b.title} (lunch) no longer fits the new time window, so I removed it."
            if en
            else f"お昼の{b.title}は新しい時間に入らないので外しました。"
        )
    if a and (not b or a.lunch != b.lunch):
        notes.append(f"Lunch is at {a.title}." if en else f"お昼は{a.title}にしました。")
    if (
        after.return_leg
        and not return_said
        and (not before.return_leg or before.return_leg.time != after.return_leg.time)
    ):
        notes.append(f"Returning at {after.return_leg.time}." if en else f"帰着は{after.return_leg.time}です。")
    return (" " if en else "").join(notes)


def classified_diff(before, after, lang="ja"):
    """枠をまたいだ移動を追加・入れ替えと呼ばない。"""
    old = {x for values in before.values() for x in values}
    new = {x for values in after.values() for x in values}
    removed = old - new
    added = new - old
    if not removed and not added:
        return (
            t("diff.unchanged", lang)
            if before == after
            else ("(Updated the order or times)" if lang == "en" else "（順番・時刻を調整しました）")
        )
    quote = lambda xs: ("、".join if lang == "ja" else join_en)(t("quote", lang, s=x) for x in xs)
    parts = []
    paired = set()
    for slot, values in after.items():
        names = [x for x in values if x in added]
        missing = set(before.get(slot, [])) & removed
        if names:
            key = "diff.replaced" if missing else "diff.added"
            parts.append(t(key, lang, slot=t("slot_in." + slot, lang), titles=quote(names)))
            paired |= missing
    remaining = removed - paired
    if remaining and len(parts) == 1 and not paired:
        slot = next(k for k, values in after.items() if set(values) & added)
        parts = [
            t(
                "diff.mixed",
                lang,
                slot=t("slot_in." + slot, lang),
                titles=quote(sorted(added)),
                removed=quote(sorted(remaining)),
            )
        ]
    elif remaining:
        parts.append(t("diff.removed", lang, titles=quote(sorted(remaining))))
    return (" " if lang == "en" else "").join(parts)


def slot_titles(p: PlanPayload) -> dict[str, list[str]]:
    """枠ごとの体験名（1 つの枠に 2 件入ることがある）。"""
    out: dict[str, list[str]] = {}
    for s in p.slots:
        if s.activity_id:
            out.setdefault(s.slot, []).append(s.title)
    return out


def diff_note(before: PlanPayload | None, after: PlanPayload, lang: str = "ja") -> str:
    """表示中のプランから替わった枠を言う。"""
    if before is None or before.status != "ok" or after.status != "ok" or before.date != after.date:
        return ""
    old_order = [s.activity_id for s in before.slots if s.activity_id]
    new_order = [s.activity_id for s in after.slots if s.activity_id]
    if old_order == new_order and [s.title for s in before.slots if s.activity_id] == [
        s.title for s in after.slots if s.activity_id
    ]:
        if [(s.activity_id, s.start) for s in before.slots] != [(s.activity_id, s.start) for s in after.slots]:
            return "(Updated the times)" if lang == "en" else "（時刻を調整しました）"
        return t("diff.unchanged", lang)
    note = classified_diff(slot_titles(before), slot_titles(after), lang)
    if note == t("diff.unchanged", lang) and [(s.activity_id, s.start) for s in before.slots] != [
        (s.activity_id, s.start) for s in after.slots
    ]:
        return "(Updated the times)" if lang == "en" else "（時刻を調整しました）"
    return note


def weather_signature(w: WeatherContext | None, day) -> str:
    """気象の変化を検知するための要約（訪問日の予報・警報・火山）。"""
    if w is None:
        return "none"
    parts = [
        [(p, f.weather_code, f.pop) for p, fs in sorted(w.forecasts.items()) for f in fs if f.date == day],
        sorted((x.municipality, x.kind, x.level) for x in w.warnings),
        (w.volcano.level, w.volcano.has_warning),
        w.forecast_ok,
        w.warnings_ok,
        w.volcano_ok,
    ]
    return hashlib.sha1(json.dumps(parts, default=str).encode()).hexdigest()[:12]


def slot_map(items) -> dict[str, str]:
    """枠 → 体験 ID。1 枠に 2 件なら 2 件目のキーは「morning#2」になる。"""
    out, counts = {}, {}
    for it in sorted(items, key=lambda it: (it.begin if it.begin is not None else it.start * 720, it.order)):
        if it.act:
            period = SLOT_NAMES[it.start]
            counts[period] = counts.get(period, 0) + 1
            key = period + (f"#{counts[period]}" if counts[period] > 1 else "")
            out[key] = it.act.id
    return out


def slot_diff_note(
    before: dict[str, str], res: AssembleResult, data: PlanningData, lang: str = "ja", *, before_times=None
) -> str:
    """どの枠が何に替わったかを言う。変わらなければそう書く。"""
    from app.usecases.planning.write.change_notes import classified_diff

    def titles(mapping):
        out = {}
        for key, aid in mapping.items():
            out.setdefault(key.split("#")[0], []).append(data.activities[aid].name(lang))
        return out

    after = slot_map(res.plan.items)
    if list(before.values()) == list(after.values()) and before_times is not None:
        times = {it.act.id: render.hm(it.begin) for it in res.plan.items if it.act}
        if before_times != times:
            return "(Updated the times)" if lang == "en" else "（時刻を調整しました）"
        return t("diff.unchanged_area", lang)
    note = classified_diff(titles(before), titles(after), lang)
    return t("diff.unchanged_area", lang) if note == t("diff.unchanged", lang) else note


def join_diff(note: str | None, diff: str, lang: str = "ja") -> str | None:
    """変化の文に枠の差分を続ける。差分だけなら括弧を外す。"""
    if not diff:
        return note
    if note:
        return f"{note}{diff}" if lang != "en" else f"{note} {diff}"
    opening, closing = ("（", "）") if lang != "en" else ("(", ")")
    groups, depth, start = [], 0, 0
    for i, ch in enumerate(diff):  # 括弧書きを 1 つずつ外して並べる（体験名の中の括弧は入れ子として数える）
        if ch == opening:
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == closing and depth > 0:
            depth -= 1
            if depth == 0:
                groups.append(diff[start:i])
    if not groups or depth != 0:
        return diff.strip(opening + closing)
    return ("。" if lang != "en" else ". ").join(groups)
