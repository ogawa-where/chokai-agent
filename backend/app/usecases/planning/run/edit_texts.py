"""編集の返事に使う文の部品（時刻を変えなかった返事・失敗の説明・体験名・お昼の失敗文）。"""

from __future__ import annotations

import re

from app.usecases.planning.core.dates import parse_time_text, sun_times
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import clock, period, title
from app.usecases.text import reply_key


def _minutes(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def unchanged_time_reply(before, after, ops, lang="ja"):
    """行程が既に時刻の条件を満たす場合は、好みや変更不能として返さない。"""
    if (
        not before
        or before.status != "ok"
        or after.status != "ok"
        or before.date != after.date
        or before.slots != after.slots
        or not ops
        or any(o.op not in ("set_start", "set_end") for o in ops)
    ):
        return None
    notes = []
    for op in ops:
        parsed = parse_time_text(op.time or "", sun_times(after.date))
        if not parsed:
            return None
        if (
            parsed[0] is not None and parsed[1] is not None
        ):  # 「午前中だけ」「9時から14時」は両方が満たされているときだけ
            if (
                after.departure is None
                or after.return_leg is None
                or _minutes(after.departure.time) != parsed[0]
                or _minutes(after.return_leg.time) > parsed[1]
            ):
                return None
        value = parsed[0] if op.op == "set_start" else parsed[1] if parsed[1] is not None else parsed[0]
        leg = after.departure if op.op == "set_start" else after.return_leg
        if value is None or leg is None:
            return None
        h, m = map(int, leg.time.split(":"))
        actual = h * 60 + m
        if op.op == "set_start":
            if actual != value:
                return None
            notes.append(
                f"The current departure is already {leg.time}." if lang == "en" else f"出発はすでに{leg.time}です。"
            )
        else:
            if actual > value:
                return None
            notes.append(
                f"The current return is {leg.time}, so you can be back by {clock(value)}."
                if lang == "en"
                else f"今の帰着は{leg.time}なので、{clock(value)}までに戻れます。"
            )
    return (" " if lang == "en" else "").join(notes) + (
        " The itinerary stays as it is." if lang == "en" else "行程はそのままです。"
    )


_FAILURE_SAID = re.compile(r"入れられませんでした|could not be added")


_SHORTFALL = re.compile(r"足せたのは\d+か所|\bstops? could be added")


def compact_edit_reply(reply, lang, shortfall=True):
    """変更の文だけを結び、理由や部分成立の文は独立させる。"""
    if lang == "ja":
        reply = re.sub(r"^(帰りを[0-9:]+ごろまで)延ばしました。(?=[^。]+を入れました。)", r"\1延ばして、", reply)
    else:
        reply = re.sub(r"^(Extended your return to around [0-9:]+)\. Added ", r"\1 and added ", reply)
    sentences = [s.strip() for s in re.split(r"(?<=[。？])|(?<=[.!?])\s+", reply.strip()) if s.strip()]
    questions = [s for s in sentences if s.endswith(("?", "？"))]
    statements = [s for s in sentences if not s.endswith(("?", "？"))]
    # 頼みの一部が入らなかった、の文は、三文に収めるときも落とさない（落とすと黙って落ちた頼みになる）。ほかの文が入らない理由（期間外・締切）を言っていればそちらで足りる
    explained = any(_FAILURE_SAID.search(s) for s in statements)
    must = [] if explained or not shortfall else [s for s in statements if _SHORTFALL.search(s)][-1:]
    keep = [s for s in statements if s not in must][: 3 - bool(questions) - len(must)]
    statements = [s for s in statements if s in keep or s in must]
    return (" " if lang == "en" else "").join(statements + questions[-1:])


def distinct_edit_reply(text, previous, lang="ja"):
    """最終表示文で比較する。句読点や空白だけが違う返答も反復とみなす。"""
    if previous and reply_key(text) == reply_key(previous):
        return (
            "Changing the departure time or choosing another area may help; the current plan stays while you choose."
            if lang == "en"
            else "出発時刻や地域を変える方法があります。選び直す間は今のプランを残します。"
        )
    return text


def _swap_same_period_text(failures: list[dict], shown, data, lang: str) -> str:
    """同じ時間帯の 2 体験を入れ替えられない理由を答える。"""
    en = lang == "en"
    failure = next(f for f in failures if f.get("reason") == "swap_same_period")
    rows = {s.activity_id: s for s in shown.slots if s.activity_id}
    a, b = (title(rows[x], data, lang) for x in (failure.get("target"), failure.get("with")) if x in rows)
    label = period(rows[failure["target"]], "en")
    label = label if en else {"morning": "午前", "afternoon": "午後", "evening": "夕方"}[label]
    return (
        f"{a} and {b} are both in the {label}, and the order within the same part of the day is set by travel, so I cannot swap them. "
        f"To separate them, say “Move {a} to the {'afternoon' if label == 'morning' else 'morning'}”."
        if en
        else f"{a}と{b}はどちらも{label}で、同じ時間帯の中の順番は移動の少ない順に決めているため、入れ替えられません。"
        f"分けたいときは「{a}を{'午後' if label == '午前' else '午前'}に移して」と言ってください。"
    )


def _no_matching_place_text(failures: list[dict], shown, data, lang: str) -> str:
    """入れる体験・代わりの体験が見つからない理由を答える。"""
    en = lang == "en"
    target = next((f.get("target") for f in failures if f.get("reason") == "no_matching_place"), None)
    slot = (
        next((s for s in shown.slots if s.activity_id == target), None) if target else None
    )  # 対象なし（追加）で、体験でない昼食の枠を拾わない
    if not target and any(f.get("op") == "add" for f in failures):
        return (
            "There is no room to add it within the current time window and travel times."
            if en
            else "今の時間と移動の条件では、追加できる余地がありません。"
        )
    if slot:
        name = title(slot, data, lang)
        state = shown.plan_state
        if (
            slot.pinned
            or target in state.pinned.values()
            or target in (state.day.edit_protected if state.day.edit_protected is not None else state.day.include)
        ):
            return (
                f"{name} is an experience you chose. To replace it, say “Remove {name}”."
                if en
                else f"{name}は選んでいただいた体験なので、替えるなら「{name}を外して」と言ってください。"
            )
        return (
            f"No replacement for {name} fits the current time window."
            if en
            else f"{name}の代わりに入る体験が、今の時間には見つかりませんでした。"
        )
    return (
        "No replacement fits the current time window."
        if en
        else "代わりに入る体験が、今の時間には見つかりませんでした。"
    )


def failure_text(failures, shown, data, now, weather, lang):
    """変えられなかった理由を一節で返す（理由の無い「この直しを入れられません」を出さない）。"""
    reasons = [f.get("reason") for f in failures]
    en = lang == "en"
    if "missing_pair" in reasons:
        return (
            "There is no activity in both periods to switch; you could move the existing stop instead."
            if en
            else "午前と午後の両方に体験がないため入れ替えられませんが、今ある体験を別の時間帯へ移す案があります。"
        )
    if "move_not_in_plan" in reasons:
        target = next(f.get("target") for f in failures if f.get("reason") == "move_not_in_plan")
        name = data.activities[target].name(lang) if target in data.activities else ""
        return (
            f"{name} is not in the plan, so there is nothing to move. To add it, say “Add {name}”."
            if en
            else f"{name}は今のプランに入っていないので、移せません。入れたいときは「{name}を入れて」と言ってください。"
        )
    if "swap_same_period" in reasons:
        return _swap_same_period_text(failures, shown, data, lang)
    if "swap_lunch" in reasons:
        return (
            "Lunch is set by the flow of the day, so it cannot be swapped with a stop. To change the order, say for example “Move the hot spring to the morning”."
            if en
            else "お昼は行程の流れに合わせて決まるので、体験とは入れ替えられません。順番を変えるなら「温泉を午前に移して」のように、体験の時間帯を言ってください。"
        )
    if "swap_unresolved" in reasons:
        return (
            "To swap two stops, both need to be in the plan. Tell me their numbers or names, for example “swap the 1st and 2nd”."
            if en
            else "入れ替えるには、2つともプランに入っている体験が要ります。「1番目と2番目を入れ替えて」のように、番号か名前で教えてください。"
        )
    if "pinned" in reasons:
        return (
            "Every remaining stop is one you chose, so I did not remove any."
            if en
            else "残っているのはどれも選んでいただいた体験なので、外していません。"
        )
    if "single_stop" in reasons:
        return (
            "There is only one stop now, so there is nothing more to remove."
            if en
            else "今は1か所だけなので、これ以上は減らせません。"
        )
    if "missing_period" in reasons:
        return (
            "Which part of the day should it move to: morning, afternoon or evening?"
            if en
            else "いつ（午前・午後・夕方）に移すかを教えてください。"
        )
    if any(r and r.startswith("unresolved") and r != "unresolved_or_unchanged_time" for r in reasons):
        return (
            "I could not tell which place you meant; tell me its number or name in the plan."
            if en
            else "どの場所のことか読み取れませんでした。プランの番号か名前で教えてください。"
        )
    if "unresolved_or_unchanged_time" in reasons:
        return (
            "I could not read a new time, or it is the same as now."
            if en
            else "新しい時刻が読み取れないか、今と同じ時刻でした。"
        )
    if "no_shorter" in reasons:
        return (
            "No experience shorter than the current one fits this time window."
            if en
            else "今の体験より短く済む体験で、今の時間に入るものは見つかりませんでした。"
        )
    if "no_matching_place" in reasons:
        return _no_matching_place_text(failures, shown, data, lang)
    ctx = PlanContext.build(data, shown.plan_state, now, weather)
    return (
        f"Including travel and opening hours, this change does not fit in {clock(ctx.start)}–{clock(ctx.end)}."
        if en
        else f"移動と営業時間を含めると、今の時間（{clock(ctx.start)}〜{clock(ctx.end)}）にはこの直しが入りません。"
    )


TAG_NAMES = {
    "mountain": ("山", "mountain"),
    "wetland_forest": ("森・湿原", "forest or wetland"),
    "water": ("水辺", "water"),
    "faith_history": ("歴史・信仰", "history"),
    "food": ("食", "food"),
    "onsen": ("温泉", "hot spring"),
    "snow": ("雪", "snow"),
    "drive_cycle": ("ドライブ・サイクリング", "drive or cycling"),
}


def short_name(name):
    """ボタン用の短い名前（「遊佐町の無料レンタサイクル」→「無料レンタサイクル」）。"""
    if len(name) > 12 and "の" in name:
        tail = name.rsplit("の", 1)[1]
        if len(tail) >= 4:
            return tail
    return name


def tag_none_note(tags, lang):
    ja = "・".join(TAG_NAMES[x][0] for x in tags)
    en = " / ".join(TAG_NAMES[x][1] for x in tags)
    if lang == "en":
        return f"No {en} experience fits this day: it is closed for the season or does not fit the time window, so I did not add one."
    return f"{ja}の体験は、この時期・この時間では季節の閉鎖や営業・移動の条件で入れられないため、足していません。"


def tag_fallback_note(tags, lang):
    ja = "・".join(TAG_NAMES[x][0] for x in tags)
    en = " / ".join(TAG_NAMES[x][1] for x in tags)
    if lang == "en":
        return f"{en.capitalize()} experiences do not fit this day (season or time), so here is a nearby alternative, a forest or wetland walk."
    return f"{ja}の体験は、この時期・この時間には入れられません。近い代わりに、麓の森・湿原の散策を選びました。"


def lunch_failure_texts(failure: str, lunch, lang: str) -> tuple[str, str]:
    """お昼だけの変更（長く・早く・軽く・地元料理）ができない理由と、代わりの案の一文。"""
    reason = {
        "lunch_light": ("Lunch cannot be shortened by the current planner.", "昼食だけの時間短縮はできません。"),
        "lunch_longer": (
            "Lunch duration is fixed in the current planner.",
            "今のプランでは昼食の長さが固定のため、昼食だけは延ばせません。",
        ),
        "lunch_earlier": (
            "Lunch time is set by the activity order in the current planner.",
            "今のプランでは体験の順序に合わせて昼食時刻を決めるため、昼食だけは早められません。",
        ),
        "lunch_local": (
            "The lunch data does not confirm which local dishes are served.",
            "昼食のデータでは地元料理の提供を確かめられないため、料理を指定して替えられません。",
        ),
    }[failure]
    alternative = {
        "lunch_light": (
            " No verified light-meal alternative is available.",
            f"昼食は{lunch.name}のままです。軽食の候補は資料にありませんでした。"
            if lunch
            else "軽食の候補は資料にありませんでした。",
        ),
        "lunch_longer": (
            " You could reduce an afternoon stop to leave more time for your meal.",
            "午後の立ち寄りを減らして食事に余裕を作る案があります。",
        ),
        "lunch_earlier": (
            " You could reduce a morning stop to reach lunch sooner.",
            "午前の立ち寄りを減らして昼食に早めに向かう案があります。",
        ),
        "lunch_local": (
            " You could ask the current lunch venue about its local dishes on the day.",
            "今のお昼の施設で、当日の地元料理を確認する案があります。",
        ),
    }[failure][0 if lang == "en" else 1]
    return reason[0 if lang == "en" else 1], alternative
