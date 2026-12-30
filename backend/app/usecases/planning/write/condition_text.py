"""条件シートの依頼文と、組み直した結果の返事を作る。"""

import re
from datetime import date
from types import SimpleNamespace

from app.usecases.i18n import t
from app.usecases.planning.apply.preferences import coerce_bool, parse_minutes
from app.usecases.planning.core.origin import resolve_place
from app.usecases.planning.write.change_notes import LOGISTICS_KEYS, join_en
from app.usecases.planning.write.intake_cards import date_label

SHEET_KEYS = {
    "visit_date",
    "start_time",
    "end_time",
    "party_size",
    "youngest",
    "has_75plus",
    "wheelchair",
    "pets",
    "has_car",
    "effort",
    "interest",
    "origin",
    "return_trip",
    "destination",
    "destination_same",
}


def condition_request_text(items, plan_state_before, data, lang="ja", plan_state_after=None):
    phrases = []
    for item in items:
        key, value = item.key, item.value
        label_key = {
            "visit_date": "label_date",
            "start_time": "start",
            "end_time": "end",
            "party_size": "size",
            "has_car": "car",
            "has_75plus": "senior",
        }.get(key, key)
        # 項目ごとに「〜を〜にして」の句を作る
        label = t("req." + label_key, lang) if key in SHEET_KEYS else key
        if lang == "ja":
            label = {"youngest": "同行者", "has_75plus": "75歳以上の方", "end_time": "終わり"}.get(key, label)
        if key == "interest":
            tag, _, suffix = str(value).partition(":")
            name = t("req.tag." + tag, lang)
            if lang == "en":
                phrases.append(
                    '"' + name + '" ' + ("removed from" if suffix == "neutral" else "added to") + " interests"
                )
            else:
                phrases.append(f"関心から「{name}」を外して" if suffix == "neutral" else f"関心に「{name}」を加えて")
            continue
        if key in ("return_trip", "destination_same"):
            enabled = coerce_bool(value, lang)
            phrases.append(
                ("with the finish back at the start" if enabled else "with no set finish point")
                if lang == "en"
                else (
                    ("到着地を出発地と同じにして" if key == "destination_same" else "到着地は出発地と同じにして")
                    if enabled
                    else "到着地は決めずに"
                )
            )
            continue
        quoted = True
        if key == "visit_date":
            try:
                day = date.fromisoformat(str(value))
            except ValueError:
                day = (plan_state_after or plan_state_before).conditions.visit_date.value
            shown, quoted = date_label(day, lang), False
        elif key in ("start_time", "end_time"):
            shown = (
                t("req.sunset", lang)
                if str(value) in ("sunset", "default", "None", "")
                else f"{parse_minutes(value, lang) // 60}:{parse_minutes(value, lang) % 60:02}"
            )
            quoted = False
        elif key == "party_size":
            shown, quoted = str(value) + ("人" if lang == "ja" else ""), False
        elif key in ("effort", "youngest"):
            shown = t("req." + ("adults" if value == "none" else str(value)), lang)
        elif key in ("has_car", "has_75plus", "wheelchair", "pets"):
            shown = t(
                "req.available"
                if coerce_bool(value, lang)
                else "req.no_car"
                if key == "has_car"
                else "req.unavailable",
                lang,
            )
        elif key in ("origin", "destination"):
            origin = resolve_place(value, data, lang)
            shown = origin.label if origin else str(value)
            label = (
                ("starting from" if key == "origin" else "finishing at")
                if lang == "en"
                else ("出発地" if key == "origin" else "到着地")
            )
        else:
            shown = str(value)
        if lang == "en":
            # 出発地・到着地は自然な依頼の句にする
            prefix = (
                label
                if key in ("origin", "destination")
                else (
                    ("with " if key in ("start_time", "end_time") else "")
                    + {"start_time": "departure", "end_time": "the end"}.get(key, label.lower())
                    + " set to"
                )
            )
            phrases.append(prefix + " " + (f'"{shown}"' if quoted else shown))
        else:
            phrases.append(f"{label}を" + (f"「{shown}」" if quoted else shown))
    if lang == "en":
        if len(phrases) == 2 and phrases[0].startswith(("starting ", "finishing ")) and phrases[1].startswith("with "):
            joined = ", ".join(phrases)
        else:
            joined = join_en(phrases)
        prefix = "" if phrases and phrases[0].startswith(("starting ", "finishing ", "with ")) else "with "
        return "Rebuild " + prefix + joined + "."
    # 「にして」で結べない句は、その手前の条件をいったん結ぶ。
    parts = []
    pending = []
    for phrase in phrases:
        if phrase.endswith(("て", "ずに")):
            if pending:
                parts.append("、".join(pending) + "にして")
                pending = []
            parts.append(phrase)
        else:
            pending.append(phrase)
    if pending:
        parts.append("、".join(pending) + "にして")
    return "、".join(parts) + "組み直して"


def condition_reply_text(payload, previous, lang="ja", request_message=None, keys=None):
    outside = next((d.text for d in (getattr(payload, "decisions", None) or []) if d.key == "out_of_area_origin"), None)
    if outside:
        return outside
    note = (payload.change_note or "").strip()
    if keys and set(keys) <= LOGISTICS_KEYS and note:
        return note
    # 差分の括弧書きを返事の文に整える
    unchanged = [(s.activity_id, s.start) for s in previous.slots] == [(s.activity_id, s.start) for s in payload.slots]
    # 差分を囲む括弧だけを外し、体験名の中の括弧は残す。
    match = re.search(
        r"（(?=午前|午後|昼食|プラン|この日の|「|順番|時刻)|\((?=Changed|Replaced|Added|Removed|Updated|The plan)", note
    )
    if match:
        opening = match.start()
        depth = 0
        closing = None
        for i in range(opening, len(note)):
            if note[i] in "（(":
                depth += 1
            elif note[i] in "）)":
                depth -= 1
                if depth == 0:
                    closing = i
                    break
        if closing is not None:
            prefix, body, tail = note[:opening], note[opening + 1 : closing], note[closing + 1 :]
            note = prefix + tail if unchanged else prefix + (". " if lang == "en" else "。") + body + tail
    if note:
        note = note.rstrip("。. ") + ("." if lang == "en" else "。")
    if unchanged and set(keys or []) == {"effort"}:
        effort = payload.plan_state.conditions.effort.value
        if effort in ("easy", "normal"):
            if lang == "en":
                return (
                    f"I set the activity level to {t('req.' + effort, 'en')}. "
                    "The current experiences all fit that level, so I kept the plan."
                )
            return (
                f"体力を「{t('req.' + effort, 'ja')}」にしました。"
                "今の体験はどれも無理のない範囲なので、プランはそのままです。"
            )
    if unchanged:
        if (
            lang == "ja"
            and set(keys or []) & {"has_75plus", "effort"}
            and payload.plan_state.conditions.effort.value == "easy"
        ):
            prefix = (
                "ご高齢の方とご一緒ですね。"
                if payload.plan_state.conditions.has_75plus.value
                else "体力の目安を「らく」にしました。"
            )
            return prefix + "今の体験はどれも無理のない範囲なので、プランはそのままです。"
        return kept_condition_reason(payload, keys, lang)
    if not note and request_message:
        return (
            "I rebuilt the plan " + request_message.removeprefix("Rebuild ")
            if lang == "en"
            else request_message.removesuffix("組み直して") + "組み直しました。"
        )
    return note or t("req.updated", lang)


def kept_condition_reason(payload, keys=None, lang="ja"):
    """条件を変えても同じプランだったときの理由。組み直しで確かめたことだけを言う。"""
    cond = payload.plan_state.conditions if getattr(payload, "plan_state", None) else None
    value = lambda key: getattr(getattr(cond, key, None), "value", None) if cond else None
    effort = value("effort")
    size = value("party_size")
    phrases = {
        # 上げても同じなら歩きごたえのある組が無かった、下げても同じなら今の体験は判定を通っている
        "effort": (
            (
                f"体力を「{t('req.hard', 'ja')}」にしても、この日に組める体験では、今より歩きごたえのある組み合わせは見つかりませんでした"
                if effort == "hard"
                else f"体力を「{t('req.' + effort, 'ja')}」にしても、今の体験はどれも体力の目安に収まります"
                if effort
                else "体力を変えても、今の体験はどれも体力の目安に収まります"
            ),
            (
                "Even with the activity level set to Active, I found no more demanding combination among the experiences available that day"
                if effort == "hard"
                else f"Even with the activity level set to {t('req.' + effort, 'en')}, every current experience fits that level"
                if effort
                else "Even with the new activity level, every current experience fits that level"
            ),
        ),
        "party_size": (
            f"人数を{size}人にしても、今の体験はどれも定員や参加の条件に収まります"
            if size
            else "人数を変えても、今の体験はどれも定員や参加の条件に収まります",
            f"Even with {size} people, every current experience is within its capacity and participation rules"
            if size
            else "Even with the new party size, every current experience is within its capacity and participation rules",
        ),
        "youngest": (
            "同行者の年齢を変えても、今の体験はどれも年齢の条件に収まります",
            "Even with the new ages, every current experience fits its age rules",
        ),
        "has_75plus": (
            "75歳以上の方の有無を変えても、今の体験はどれも参加の条件に収まります",
            "Even with that change for older adults, every current experience fits its participation rules",
        ),
        "wheelchair": (
            "車椅子の条件を変えても、今の体験はどれも利用の条件に収まります",
            "Even with the wheelchair setting changed, every current experience fits its access rules",
        ),
        "pets": (
            "ペットの条件を変えても、今の体験はどれも同伴の条件に収まります",
            "Even with the pet setting changed, every current experience fits its pet rules",
        ),
        "has_car": (
            "車の有無を変えても、今の体験はどれも移動の時間に収まります",
            "Even with the car setting changed, every current experience still fits the travel times",
        ),
        "visit_date": (
            "日付を変えても、今の体験はどれもその日に営業・開催しています",
            "Even on the new date, every current experience is open or running",
        ),
        "start_time": (
            "時間を変えても、今の体験はどれも新しい時間に収まります",
            "Even with the new times, every current experience fits in the day",
        ),
        "end_time": (
            "時間を変えても、今の体験はどれも新しい時間に収まります",
            "Even with the new times, every current experience fits in the day",
        ),
        "origin": (
            "出発地を変えても、今の体験はどれも移動の時間に収まります",
            "Even from the new start, every current experience fits the travel times",
        ),
        "destination": (
            "到着地を変えても、今の体験はどれも移動の時間に収まります",
            "Even with the new finish, every current experience fits the travel times",
        ),
        "return_trip": (
            "到着地を変えても、今の体験はどれも移動の時間に収まります",
            "Even with the new finish, every current experience fits the travel times",
        ),
        "destination_same": (
            "到着地を変えても、今の体験はどれも移動の時間に収まります",
            "Even with the new finish, every current experience fits the travel times",
        ),
        "interest": (
            "関心を変えても、この日に組める体験では今の顔ぶれがいちばん合っていました",
            "Even with the new interests, the current experiences were still the best fit that day",
        ),
    }
    en = lang == "en"
    said = list(dict.fromkeys(phrases[k][1 if en else 0] for k in (keys or []) if k in phrases))[:2]
    if not said:
        return t("req.kept", lang)
    if en:
        return " ".join(x + "." for x in said) + " So I kept the plan."
    return "".join(x + "。" for x in said) + "プランはそのままにしました。"


def natural_condition_note(payload, previous, values, data, lang="ja"):
    """自由文でも、実際に変えた条件を先頭の一文で伝える。"""
    changed = {
        key: value
        for key, value in values.items()
        if key != "interest"
        and (
            getattr(previous.plan_state, key) != getattr(payload.plan_state, key)
            if key == "weather_mode"
            else getattr(previous.plan_state.conditions, key).value != getattr(payload.plan_state.conditions, key).value
        )
    }
    if not changed:
        return payload.change_note
    if set(changed) <= LOGISTICS_KEYS and payload.change_note:
        return payload.change_note
    items = [SimpleNamespace(key=k, value=v) for k, v in changed.items()]
    request = condition_request_text(items, previous.plan_state, data, lang, payload.plan_state)
    if lang == "ja":
        request = request.replace("車を「なし」にして", "車なしで")
        if changed.get("youngest") == "elementary_low":
            request = request.replace("同行者を「小学1〜3年」にして", "子ども連れで")
        request = request.replace("weather_modeを「rain」にして", "雨でも楽しめる条件にして")
    copy = payload.model_copy(update={"change_note": None})
    note = condition_reply_text(copy, previous, lang, request_message=request, keys=list(changed))
    return note
