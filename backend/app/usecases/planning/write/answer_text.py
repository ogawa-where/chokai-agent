"""プランの答えの文をコードが書く（定型文・除外した体験の理由・直しの返事）。"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime

from app.catalog.activity_store import PlanningData, get_planning_data
from app.schemas.plan import InterestTag, PlanPayload, PlanState
from app.usecases.answers.answer_display import clean_english_answer
from app.usecases.i18n import t as tr
from app.usecases.planning.apply.intake_answer import has_interest_words
from app.usecases.planning.apply.preferences import is_edit_turn
from app.usecases.planning.core.dates import JST, md_label
from app.usecases.planning.core.gates import evening_ok
from app.usecases.planning.core.peak import append_answer
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_context import active as intake_active
from app.usecases.planning.core.plan_view import activities, rain_basis, title
from app.usecases.planning.read.date_proposals import ASK_DATE_NOTES, ASK_TIME_NOTES, day_over_is_today
from app.usecases.planning.read.edit_parse import mentioned_activities
from app.usecases.planning.read.matching import kana, mention_fold, mention_terms
from app.usecases.planning.write.condition_text import kept_condition_reason

SLOT_JA = {"morning": "午前", "lunch": "昼", "afternoon": "午後"}  # LLM 向けの要約（日本語のまま）


NEED_DATE_TEXT = tr("answer.need_date")


DAY_OVER_TEXT = tr("answer.day_over_today")


DAY_OVER_LATE_TEXT = tr("answer.day_over_late")


def _join_sentences(parts: list[str], lang: str = "ja") -> str:
    """文をつなぐ（日本語は詰めて、英語は空白で）。"""
    return ("" if lang != "en" else " ").join(parts)


def need_time_text(p: PlanPayload, lang: str = "ja") -> str:
    """need_time の本文。出発時刻を聞く（遅すぎて採らなかった出発の注記があれば、その後に聞く）。"""
    if intake_active(p.plan_state) and p.notes:
        return p.notes[0]
    ask = tr("note.ask_time", lang)
    warm = next((n for n in p.notes if n.endswith(ask) and n != ask), None)
    if warm:
        return _join_sentences(
            [*[_sentence(n, lang) for n in p.notes if n != warm and n not in ASK_TIME_NOTES], warm], lang
        )
    pre = [_sentence(n, lang) for n in p.notes if n and n not in ASK_TIME_NOTES]
    return _join_sentences([*pre, ask], lang)


def day_over_text(p: PlanPayload, lang: str = "ja") -> str:
    """day_over の本文。今日のときだけ「今日」と言う。"""
    text = tr("answer.day_over_today" if day_over_is_today(p) else "answer.day_over_late", lang)
    if p.change_note and p.plan_state.history and p.plan_state.history[-1].kind == "stay":
        return p.change_note + (" " if lang == "en" else "") + text
    return text


PLAN_CLOSING = tr("answer.plan_closing")


EMPTY_CLOSING = tr("answer.empty_closing")


MAX_EXCLUDED_MENTIONS = 2  # 理由の文の数（同じ理由の体験はまとめる）


_GENERIC_NOTES = set()  # 移動の案内は payload.travel_note で 1 回だけ出す


_NOT_FOUND = "見つかりませんでした"


NOT_FOUND_EN = tr("note.none_found", "en").split(".")[0]  # "No experiences matching these conditions were found"


_CLIMB = re.compile(r"登[りるれろらっ山頂拝]")


def _is_not_found(note: str) -> bool:
    return _NOT_FOUND in note or note.startswith(NOT_FOUND_EN)


def _sentence(text: str, lang: str = "ja") -> str:
    t = (text or "").strip()
    if lang == "en":
        return t if not t or t.endswith((".", "!", "?")) else t + "."
    return t if not t or t.endswith(("。", "！", "？")) else t + "。"


def slot_sentences(p: PlanPayload, lang: str = "ja") -> list[str]:
    out = []
    for row in sorted(p.slots, key=lambda x: tuple(map(int, x.start.split(":"))) if x.start else (99, 99)):
        if row.activity_id:
            where = (
                {"morning": "Morning", "afternoon": "Afternoon"}.get(row.slot, "Day")
                if lang == "en"
                else SLOT_JA.get(row.slot, row.slot)
            )
            title = row.title
            if lang == "en" and re.search(r"[ぁ-ゖァ-ヺ一-龯]", title):
                title = row.experience or f"Experience {row.activity_id}"
            shown_time = row.start
            if lang == "ja" and row.start:
                hour, minute = map(int, row.start.split(":"))
                where = "午前" if hour < 12 else "午後"
                shown_time = f"{hour % 12 or 12}:{minute:02d}"
            out.append(
                f"{where} at {row.start}: {title.rstrip(chr(46))}."
                if lang == "en"
                else f"{where}{shown_time}は「{row.title}」。"
            )
        elif row.lunch:
            info = row.lunch
            if info.packed:
                out.append("Lunch is during the activity." if lang == "en" else "お昼は行程の途中で取ります。")
            elif info.spot_id:
                experience = (info.experience or "").rstrip("。.")
                out.append(
                    f"Lunch at {row.title}" + (f" ({experience})" if experience else "") + "."
                    if lang == "en"
                    else f"お昼は{row.title}で" + (f"（{experience}）" if experience else "") + "。"
                )
            else:
                out.append(
                    "Lunch and a break in the area; no suitable experience-linked lunch spot was found nearby."
                    if lang == "en"
                    else "お昼は地域内で自由に休憩します。この近くに体験と結びついたお昼の場所は見つかりませんでした。"
                )
    return out


def named_excluded(p: PlanPayload, user_text: str, data: PlanningData) -> list:
    """発話が名指しした「入れなかった体験」（体験名・別称・場所名、または登山の希望と「登山」の体験）。"""
    t = kana(mention_fold(user_text or ""))
    remembered = set(p.named_exclusion_mentions)
    if not t.strip() and not remembered:
        return []
    placed = [data.activities[s.activity_id] for s in p.slots if s.activity_id and s.activity_id in data.activities]
    placed_sites = {a.first_site for a in placed if a.site_ids}
    placed_climb = any("登山" in a.title for a in placed)
    climb = bool(_CLIMB.search(t))
    out = []
    for e in p.excluded:
        act = data.activities.get(e.activity_id)
        if act is None:
            continue
        title_terms, site_terms = mention_terms(act, data)
        if act.id in remembered or any(kana(mention_fold(term)) in t for term in title_terms):
            out.append(e)
        elif (
            act.site_ids
            and act.first_site not in placed_sites
            and any(kana(mention_fold(term)) in t for term in site_terms)
        ):
            out.append(e)  # 場所を名指し（同じ場所の体験がプランに入っていれば言わない）
        elif climb and "登山" in act.title and not placed_climb:
            out.append(e)
    return out


def _excluded_sentences(items: list, lang: str = "ja") -> list[str]:
    """名指しされた入れなかった体験と理由（理由の文はそのまま）。同じ理由はまとめる。"""
    by_reason: dict[str, list[str]] = {}
    for e in items:
        by_reason.setdefault(e.reason.text, []).append(e.title)
    out = []
    for text, titles in list(by_reason.items())[:MAX_EXCLUDED_MENTIONS]:
        names = tr("diff.title_join", lang).join(titles[:3])
        out.append(tr("answer.excluded", lang, names=names, text=_sentence(text, lang)))
    return out


def _confirmed_conditions(p: PlanPayload, lang: str = "ja") -> str:
    """利用者が確かめた条件（日付・天気・関心を除く）。「ペット「あり」」の形で並べる。"""
    items = [
        tr("answer.cond_item", lang, label=a.label, value=a.value_label)
        for a in p.assumptions
        if not a.inferred and a.key not in ("visit_date", "weather", "interest")
    ]
    return tr("answer.cond_sep", lang).join(items)


NEW_CONVERSATION_TEXT = tr("answer.new_conversation")


def new_conversation_text(p: PlanPayload, lang: str = "ja") -> str:
    """別の日のプランを求められたターンの本文（組み直さず、新しい相談を促す）。"""
    text = tr("answer.new_conversation", lang)
    if p.date is None:
        return tr("answer.kept_plan_shown", lang, text=text)
    return tr("answer.kept_plan", lang, day=md_label(p.date, lang), text=text)


def _unwrap(note: str, lang: str = "ja") -> str:
    """括弧 1 組だけで包まれた変化の文は括弧を外す。"""
    o, c = ("(", ")") if lang == "en" else ("（", "）")
    if note.startswith(o) and note.endswith(c) and note.count(o) == 1:
        return note[1:-1]
    return note


# 会話の返答に出さない「変化の記録」の言い回し（括弧つき・括弧を外した形・英語）
_CHANGE_LOG = {
    "ja": re.compile(
        r"[（(]?(?:この日の地域の候補では、)?プランは変わりませんでした[）)]?[。]?"
        r"|[^。、\n]*を(?:多め|少なめ|控えめ)にしました[。、]?|指定の体験数では組めないため、時間内で最も近い数にしました。?"
    ),
    "en": re.compile(
        r"\(?[Tt]he plan did not change(?: with this area's candidates for the day)?\)?\.?"
        r"|(?:^|(?<=\. )|(?<=; ))(?:More|Less) [^.;(]*?(?=[.;(]|$)[.;]?|The requested count does not fit; this plan uses the closest feasible count\.?"
    ),
}


def strip_change_log(text: str, lang: str = "ja") -> str:
    # 括弧内の変更ログを除くときも、前後の文を区切る句点を残す
    def remove_log(match):
        if lang != "en" and "プランは変わりませんでした" in match.group() and match.group().endswith("。"):
            prefix = text[: match.start()].rstrip()
            if prefix and prefix[-1] not in "。！？\n":
                return "。"
        return ""

    out = _CHANGE_LOG["en" if lang == "en" else "ja"].sub(remove_log, text)
    out = re.sub(r"^[、。,.;\s]+", "", out)
    return re.sub(r"[ 　]{2,}", " ", out).strip()


def kept_reason(text: str, p: PlanPayload, lang: str = "ja") -> str:
    """条件を変えても体験が同じだったとき、条件の文のすぐ後ろに「そのままにした理由」を足す。"""
    note = p.change_note or ""
    if not _CHANGE_LOG["en" if lang == "en" else "ja"].search(note) or not re.search(
        r"プランは変わりませんでした|plan did not change", note
    ):
        return text
    condition = strip_change_log(note, lang).rstrip("。. ")
    keys = [
        k
        for k, patterns in {
            "effort": r"体力|Activity level",
            "party_size": r"人数|Party size",
            "youngest": r"同行者|Youngest",
            "has_car": r"車を|Car ",
            "wheelchair": r"車椅子|Wheelchair",
            "pets": r"ペット|Pets",
            "has_75plus": r"75歳|75\+",
        }.items()
        if re.search(patterns, condition, re.I)
    ]
    if (
        lang == "ja"
        and "effort" in keys
        and hasattr(p, "plan_state")
        and p.plan_state.conditions.effort.value == "easy"
    ):
        prefix = (
            "ご高齢の方とご一緒ですね。"
            if p.plan_state.conditions.has_75plus.value
            else "体力の目安を「らく」にしました。"
        )
        return prefix + "今の体験はどれも無理のない範囲なので、プランはそのままです。"
    reason = kept_condition_reason(p, keys, lang) if hasattr(p, "plan_state") else tr("req.kept", lang)
    if not condition or condition not in text or reason in text:
        return text
    i = text.index(condition) + len(condition)
    while i < len(text) and text[i] in "。.":
        i += 1
    sep = "。" if lang != "en" else ". "
    head = text[:i] if text[:i].endswith(("。", ".")) else text[:i] + sep.strip()
    return (
        head
        + (" " if lang == "en" else "")
        + reason
        + (("" if lang != "en" else " ") + text[i:].lstrip() if text[i:].strip() else "")
    )


def remembered_something(before: PlanState | None, after: PlanState) -> bool:
    """この発話で条件か好みが実際に変わったか（変わったときだけ「次の案から効く」と言える）。"""
    if before is None:
        return True

    def view(st: PlanState) -> dict:
        return {
            "prefs": sorted(st.preferences),
            "origin": st.origin,
            "destination": st.destination,
            "conditions": {k: v.value if hasattr(v, "value") else v for k, v in st.conditions},
            "interests": {k: (round(v.mean, 2), v.avoid) for k, v in st.interests.items() if v.mean or v.avoid},
            "values": sorted(st.values),
            "chosen": sorted(st.chosen_values),
            "weather": st.weather_mode,
            "dismissed": sorted((d.id, d.reason) for d in st.dismissed),
            "pinned": dict(st.pinned),
            "areas": sorted(st.excluded_areas),
            "child_count": st.child_count,
            "cap": st.difficulty_cap,
        }

    return view(before) != view(after)


def unchanged_preference_text(
    p: PlanPayload, data: PlanningData | None, lang: str = "ja", *, remembered: bool = True, user_text: str = ""
) -> str:
    """行程が変わらなかったときの短い返事。変わらなかったことは正直に言う（すでにその条件ならそう言い、読めなかったなら言える形の例を添える）。"""
    if remembered:
        return (
            "Got it. I'll keep that in mind for the next plans."
            if lang == "en"
            else "わかりました。この先の案に反映します。"
        )
    declined = declined_chip(p, user_text, lang)
    if declined:
        return tr("answer.avoid_offer", lang, tag=re.sub(r"^Skip\s+|を控えますか[？?]?$|\?$", "", declined))
    return tr(
        "answer.already_so" if user_text and states_current_condition(p, user_text, data) else "answer.nothing_read",
        lang,
    )


def declined_chip(p: PlanPayload, user_text: str, lang: str = "ja") -> str:
    """「温泉は入りたくない」のように退けた関心に、控えるかを確かめるチップ（avoid:◯◯）があれば、そのラベル。"""
    from app.usecases.planning.read.preference_mentions import explicit_interest_mentions

    tags = {tag for tag, direction in explicit_interest_mentions(user_text, lang) if direction in ("avoid", "decline")}
    return next((c.label for c in p.chips if c.id.startswith("avoid:") and c.id.removeprefix("avoid:") in tags), "")


def states_current_condition(p: PlanPayload, user_text: str, data: PlanningData | None = None) -> bool:
    """発話の条件の言い方（ペットは連れていかない・車で行く・道の駅鳥海から出ます…）が、今の条件と同じ値か。"""
    from app.usecases.planning.apply.condition_phrases import read_conditions

    if data is not None and p.plan_state.origin is not None:
        from app.usecases.planning.core.origin import resolve_place, stated_origin

        said_origin = stated_origin(user_text, data) or resolve_place(user_text, data)
        if said_origin is not None and said_origin.ref == p.plan_state.origin.ref:
            return True
    said = {
        k: v
        for k, v in read_conditions(user_text).items()
        if k not in ("visit_date", "start_time", "end_time", "weather_mode")
    }
    conditions = p.plan_state.conditions
    shown_day = conditions.visit_date.value
    if (
        shown_day is not None and not said
    ):  # 「やっぱり26日のまま」：言った日が今の日と同じ（日付は read_conditions が読まない）
        from app.usecases.planning.core.dates import parse_date_text

        return parse_date_text(user_text, shown_day, shown_day) == shown_day
    return bool(said) and all(getattr(conditions, k).value == v for k, v in said.items() if hasattr(conditions, k))


def _edit_turn(p: PlanPayload) -> bool:
    return is_edit_turn(p)


def plan_answer_text(
    p: PlanPayload,
    user_text: str = "",
    data: PlanningData | None = None,
    lang: str = "ja",
    *,
    first_ok: bool = True,
    previous: PlanPayload | None = None,
) -> str:
    outside = next((d.text for d in p.decisions if d.key == "out_of_area_origin"), None)
    if outside:
        return outside
    if previous is not None:
        old = {e.activity_id: e.reason for e in previous.excluded}
        previous_seq = max((h.seq for h in previous.plan_state.history), default=0)
        fresh = {h.target for h in p.plan_state.history if h.kind in ("named", "choose") and h.seq > previous_seq}
        p = p.model_copy(
            update={
                "named_exclusion_mentions": [
                    aid
                    for aid in p.named_exclusion_mentions
                    if aid in fresh
                    or next((e.reason for e in p.excluded if e.activity_id == aid), None) != old.get(aid)
                ]
            }
        )
    text = _base_plan_answer_text(p, user_text, data, lang, first_ok=first_ok)
    text = append_answer(text, p, previous, data if data is not None else get_planning_data(), lang)
    if p.safety_lead:
        text = p.safety_lead + (" " if lang == "en" else "") + text.replace(p.safety_lead, "").lstrip()
    return text


def _base_plan_answer_text(
    p: PlanPayload, user_text: str = "", data: PlanningData | None = None, lang: str = "ja", *, first_ok: bool = True
) -> str:
    """本文を作り、変更記録・重複文を除いて、未解決の案内を足す。"""
    if p.status == "ok" and _edit_turn(p):
        # 直しの文にも変更の記録を出さない
        note = kept_reason(strip_change_log(p.change_note or "", lang), p, lang)
        return clean_english_answer(note) if lang == "en" else note
    hint = tr("answer.unparsed_datetime", lang)
    if hint in p.notes:
        base = p.model_copy(update={"notes": [n for n in p.notes if n != hint]})
        text = _plan_answer_text(base, user_text, data, lang, first_ok=first_ok)
        # カードの問いに既に含まれる案内は、末尾への一行にまとめる。
        text = text.replace(hint, "").rstrip() + "\n" + hint
    else:
        text = _plan_answer_text(p, user_text, data, lang, first_ok=first_ok)
    text = strip_change_log(text, lang)
    # 昼の仮置き行と注記に同じ文がある場合は一度だけ出す
    seen = set()
    parts = re.split(r"(?<=。)|(?<=[.!?])(?=\s)", text)
    kept = []
    for sentence in parts:
        key = re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", sentence).casefold())
        if not key or key not in seen:
            kept.append(sentence)
            if key:
                seen.add(key)
    text = "".join(kept)
    text = kept_reason(text, p, lang)
    if p.addon_offer and p.addon_offer.sentence not in text:
        text += (" " if lang == "en" else "") + p.addon_offer.sentence
    return clean_english_answer(text) if lang == "en" else text


def bare_question(card: PlanPayload, lang: str = "ja") -> str:
    """表示中の聞き返しから問いだけを取り出す。日付の聞き返しは、保存した文に受け止めが混じり lead が空のことがある。"""
    q = card.question
    if q is None:
        return ""
    if q.lead:
        return q.text.removeprefix(q.lead)
    if q.key == "visit_date" or card.status == "need_date":
        past = card.plan_state.conditions.visit_date.value is not None
        text = tr("note.past_date" if past else "note.need_date", lang) + ("." if lang == "en" else "。")
        if q.text.endswith(text):
            return text
    return q.text


def pending_question_text(p: PlanPayload, lang: str = "ja") -> str | None:
    if p.status in ("need_date", "need_time", "day_over"):
        return plan_answer_text(p, lang=lang)
    if p.status in ("ok", "need_experience", "need_question") and p.question:
        return p.question.text
    return None


def _plan_answer_text(
    p: PlanPayload, user_text: str = "", data: PlanningData | None = None, lang: str = "ja", *, first_ok: bool = True
) -> str:
    """plan_day が走ったターンの本文（基本1〜2文に、変更・名指しの除外・未解決の案内を足す）。"""
    answer = _status_answer(p, lang)
    if answer is not None:
        return answer
    data = data if data is not None else get_planning_data()
    assert p.date is not None  # ok のプランには日付がある
    day = md_label(p.date, lang)
    out: list[str] = []
    stay_just_answered = bool(p.plan_state.history and p.plan_state.history[-1].kind == "stay")
    if p.change_note and (stay_just_answered or not (first_ok and p.plan_state.intake)):
        out.append(_sentence(_unwrap(p.change_note.strip(), lang), lang))
    if first_ok and p.theme:
        out.append(_sentence(p.theme.text, lang))
    n = sum(1 for s in p.slots if s.activity_id)
    notes = [x for x in p.notes if x and x not in _GENERIC_NOTES]
    if n == 0:
        notes = _none_found_sentences(p, day, notes, out, lang)
    else:
        _made_sentences(p, data, day, n, first_ok, lang, out)
    if any(s.lunch and not s.lunch.spot_id and not s.lunch.packed for s in p.slots):
        # 昼の仮置き行で説明するので、同じ理由の注記は重ねない
        notes = [note for note in notes if note.rstrip("。.") != tr("lunch.none_near", lang).rstrip("。.")]
    out += slot_sentences(p, lang)
    excluded = named_excluded(p, user_text, data)
    for e in excluded:
        act = data.activities.get(e.activity_id)
        title = act.name(lang) if act else e.activity_id
        # 具体的な理由を言ったら、同じ体験の一般的な注記（固定を外した・この日は組めない）は重ねない
        for key in ("note.pin_dropped", "note.focus_unavailable"):
            prefix, suffix = tr(key, lang, title=title, reason="__reason__").split("__reason__")
            notes = [note for note in notes if not (note.startswith(prefix) and note.endswith(suffix))]
    out += _excluded_sentences(excluded, lang)
    out += [_sentence(x, lang) for x in notes]
    if not n and p.excluded and p.chips:
        out.append(tr("answer.empty_closing", lang))
    if n and p.question is None:
        present = {
            tag
            for s in p.slots
            if s.activity_id in data.activities
            for tag in (data.activities[s.activity_id].primary_tag, data.activities[s.activity_id].secondary_tag)
        }
        liked: list[InterestTag] = sorted(
            (tag for tag, i in p.plan_state.interests.items() if i.mean >= 1.0 and not i.avoid),
            key=lambda tag: (-p.plan_state.interests[tag].mean, tag),
        )
        follow = next(
            (tag for tag in liked if tag not in present and any(c.id == f"more:{tag}" for c in p.chips)), None
        )
        if follow:
            out.append(tr("answer.follow_more", lang, word=tr(f"follow.{follow}", lang)))
    return _join_sentences(out, lang)


def _status_answer(p: PlanPayload, lang: str) -> str | None:
    """プランを組めていない状態（問い・時間切れ・日付待ちなど）の本文。組めた状態なら None。"""
    if p.status == "ok" and _edit_turn(p):
        return p.change_note or ""
    if p.status in ("need_experience", "need_question") or (p.status in ("need_time", "need_date") and p.question):
        return p.question.text if p.question else ""
    if intake_active(p.plan_state) and p.status in ("need_date", "need_time") and p.notes:
        return p.notes[0]
    if p.suggest_new_conversation:
        return new_conversation_text(p, lang)
    if p.status == "day_over":
        return day_over_text(p, lang)
    if p.status == "need_time":
        return need_time_text(p, lang)
    if p.status not in ("ok", "no_plan") or p.date is None:
        note = next((n for n in p.notes if n and n not in ASK_DATE_NOTES), None)
        return _sentence(note, lang) if note else tr("answer.need_date", lang)
    return None


def _none_found_sentences(p: PlanPayload, day: str, notes: list[str], out: list[str], lang: str) -> list[str]:
    """体験が 1 件も入らなかったときの文を out に足し、残りの注記を返す。"""
    direction = tr("note.none_in_areas", lang, names="").split("。" if lang == "ja" else ". ")[-1]
    notes = [x.removesuffix(direction).rstrip() for x in notes]
    found = next((x for x in notes if _is_not_found(x)), None)
    cond = _confirmed_conditions(p, lang)
    if found and not (found.startswith("この条件") or found == tr("note.none_found", "en")):
        found = found[:1].lower() + found[1:] if lang == "en" else found
        out.append(tr("answer.found", lang, day=day, found=_sentence(found, lang)))  # 「象潟・中島台では、この条件で…」
    elif cond:
        out.append(tr("answer.none_cond", lang, day=day, cond=cond))
    else:
        out.append(tr("answer.none", lang, day=day))
    notes = [x for x in notes if not _is_not_found(x)]
    return notes


def _made_sentences(
    p: PlanPayload, data: PlanningData, day: str, n: int, first_ok: bool, lang: str, out: list[str]
) -> None:
    """プランを組めたときの文（組んだ件数・雨の日版・予報なし・車なし）を out に足す。"""
    where = tr("answer.made_where", lang, area=p.area.name) if p.area else ""
    if not first_ok:
        out.append(tr("answer.made", lang, day=day, where=where, n=n))
    if first_ok:
        out.append(_made_sentence(p, data, day, n, lang))
    if p.mode == "rain":
        out.append(
            tr(
                {
                    "forecast": "answer.made_rain",
                    "asked": "answer.made_rain_asked",
                    "likely": "answer.made_rain_likely",
                    "snow": "answer.made_snow",
                }[rain_basis(p)],
                lang,
            )
        )
    elif not p.weather.available:
        out.append(tr("answer.made_no_forecast", lang))
    if first_ok and p.plan_state.conditions.has_car.value is False:
        # 車なしの移動は、タクシーなどを見込んでいることを 1 回だけ言う（待ち時間は含まない）
        station = bool(p.plan_state.origin and p.plan_state.origin.kind == "station")
        out.append(
            "Since you are traveling without a car, I have assumed a taxi or similar for getting around."
            if lang == "en"
            else (
                "車なしなので、駅からはタクシーなどの利用を見込んでいます。"
                if station
                else "車なしなので、移動はタクシーなどの利用を見込んでいます。"
            )
        )


def _made_sentence(p: PlanPayload, data: PlanningData, day: str, n: int, lang: str) -> str:
    """最初のプランの 1 文目（日付・出発・件数と、好み・選んだ体験を中心にした理由）。"""
    choices = {h.target for h in p.plan_state.history if h.kind == "choose"}
    focused = next((s for s in p.slots if s.activity_id in choices and s.reason and s.reason.code == "pinned"), None)
    reasoned = [
        s for s in p.slots if s.reason and s.reason.code in ("interest", "interest_inferred") and s.reason.clauses
    ]
    # 主タグが好みに合う体験を先に（「おいしいもの」で副タグだけ食のサケの遡上を挙げない）
    interested = next(
        (
            s
            for s in reasoned
            if s.activity_id in data.activities
            and s.reason is not None
            and s.reason.fits
            and data.activities[s.activity_id].primary_tag == s.reason.fits[0].key
        ),
        reasoned[0] if reasoned else None,
    )
    unavailable = any(
        n.endswith(tr("note.focus_unavailable", lang, title="", reason=tr("experience.reason.conditions", lang))[-8:])
        for n in p.notes
    )
    slot = None if unavailable else focused or interested
    time = p.plan_state.conditions.start_time
    start = ""
    if time.status == "confirmed" and time.value is not None:
        h, m = divmod(time.value, 60)
        start = f" from {h}:{m:02d}" if lang == "en" else f"{h}時" + (f"{m}分" if m else "") + "から"
    area = p.area.name if p.area else ""
    why = ""
    if slot is not None and slot is interested and not focused:
        reason = slot.reason
        assert reason is not None  # interested は reason のある行から選ぶ
        clause = reason.clauses[0]
        tag = reason.fits[0].label if reason.fits else ""
        if lang == "en":
            quote = re.search("“(.+?)”", clause)
            if quote and not has_interest_words(quote[1]):
                tag = ""
                quote = None
            if not quote:
                tag = ""
            why = f"You mentioned “{quote[1]}”, so " if quote else f"Since you like {tag}, " if tag else ""
        else:
            quote = re.search("『(.+?)』", clause)
            if quote and not has_interest_words(quote[1]):
                tag = ""
                quote = None
            if not quote:
                tag = ""
            why = f"『{quote[1]}』とのことなので、" if quote else f"{tag}がお好きと伺ったので、" if tag else ""
    if lang == "en":
        noun = "experience" if n == 1 else "experiences"
        centre = ", built around the experience you chose" if slot is not None and slot is focused else ""
        sentence = (
            f"{why}I planned {n} {noun} in {area} for {day}{start}{centre}."
            if why
            else f"For {day}{start}, I planned {n} {noun} in {area}{centre}."
        )
    else:
        centre = f"「{slot.title}」を中心に" if slot else ""
        sentence = f"{day}{start}、{why}{centre}{area}で {n} 件組みました。"
    return sentence


def shown_activity_hint(
    answer: str, user_text: str, shown: PlanPayload, data: PlanningData, now: datetime | None = None, lang: str = "ja"
) -> str:
    """照合済みの質問への答えを、表示中の行程と照らす。"""
    if "プランに入っています" in answer or "already in your plan" in answer:
        return ""
    named = set(mentioned_activities(user_text, data))
    if not named or not re.search(r"追加|足して|入れて|組み込|add|include|put.*plan", user_text, re.I):
        return ""
    slots = activities(shown)
    for aid in mentioned_activities(answer, data):
        if aid not in named:
            continue
        if aid not in slots:
            continue
        slot = slots[aid]
        name = title(slot, data, lang)
        text = (
            f"{name} is already in your plan (from {slot.start})."
            if lang == "en"
            else f"{name}はもうプランに入っています（{slot.start}〜）。"
        )
        if (
            re.search(r"夜|夕方|夕食|日が暮れ|evening|night|after dark|tonight", user_text, re.I)
            and not slot.after_sunset
        ):
            ctx = PlanContext.build(data, shown.plan_state, now or datetime.now(JST), None)
            if evening_ok(data.activities[aid], ctx, ctx.base_end, ctx.base_end + (data.activities[aid].dmax or 60)):
                text += " Shall I move it to the evening?" if lang == "en" else "夜に移しましょうか？"
        return text
    return ""
