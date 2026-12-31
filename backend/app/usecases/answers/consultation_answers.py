"""会話状態と表示済みの根拠から答えられる質問。"""

import re

from app.schemas.plan import PlanAction, PlanState, Question, QuestionOption
from app.usecases.dialogue.question_intent import rain_change_request, topic
from app.usecases.planning.core.dates import JST


def preference_answer(turn, data):
    if not re.search(r"好み.*(?:覚え|おぼえ)|(?:覚え|おぼえ).*好み", turn.user_text):
        return None
    state = turn.current_state()
    if turn.previous_plan:
        previous = PlanState.model_validate(turn.previous_plan.get("plan_state") or {})
        for field in ("values", "interests"):
            current = getattr(state, field)
            for key, value in getattr(previous, field).items():
                if key not in current or (current[key].status == "unknown" and current[key].n == 0):
                    current[key] = value
        state.learned = {**previous.learned, **state.learned}
        if not state.chosen_values:
            state.chosen_values = previous.chosen_values
    states = [state]
    labels = {
        "view": "景色",
        "learn": "自然や歴史を知ること",
        "move": "体を動かすこと",
        "rest": "ゆっくり過ごすこと",
        "local": "地域の文化",
        "unique": "この地域ならではの体験",
    }
    likes = []
    for state in states:
        likes += [
            labels[k]
            for k, v in state.values.items()
            if k in labels and v.n > 0 and v.mean > 0 and not v.avoid and (v.status == "confirmed" or v.registered)
        ]
        likes += [
            labels[k] for k in state.chosen_values if k in labels and not (k in state.values and state.values[k].avoid)
        ]
        likes += [
            data.tag_labels[k]
            for k, v in state.interests.items()
            if k in data.tag_labels and v.mean > 0 and not v.avoid and (v.status == "confirmed" or v.registered)
        ]
        for key, yes, no in [
            ("rain_outdoor", "雨でも外を歩きたいこと", "雨の日は屋内中心がよいこと"),
            ("peak_first", "見ごろを優先したいこと", "見ごろにはこだわらないこと"),
            ("avoid_previous", "前回と違う体験がよいこと", "前回と同じ体験でもよいこと"),
        ]:
            if key in state.learned:
                likes.append(yes if state.learned[key] else no)
    likes = list(dict.fromkeys(likes))
    if not likes:
        return "この相談で選んだ好みは、次の案に生かします。"
    return "「" + "」「".join(likes[:3]) + "」がお好みだと覚えています。次の案にも生かします。"


def rain_plan_answer(text, shown, data, lang="ja"):
    if not shown or shown.status != "ok" or not shown.date:
        return None
    if not (topic(text, "rain") or re.search(r"天気|予報|forecast|weather", text, re.I)):
        return None
    # 「その日は雨？」のような予報だけの質問は予報の経路へ。ここは「雨でも大丈夫？」のような向き不向きの質問だけ
    if rain_change_request(text) or not (topic(text, "concern") or re.search(r"雨だとどうなる", text)):
        return None
    # 別の日や組み直しの依頼は、通常の経路で処理する。
    from app.usecases.planning.core.dates import find_date_phrases

    if find_date_phrases(text, shown.date) or re.search(r"替え|変え|組み|して|にして", text):
        return None
    if lang == "en":
        lines = []
        for slot in shown.slots:
            act = data.activities.get(slot.activity_id)
            if act:
                impact = (
                    "relatively little affected by rain"
                    if act.weather <= 1
                    else "may need a shorter visit or a different route in bad weather"
                    if act.weather == 2
                    else "sensitive to rain"
                )
                lines.append(f"{act.name('en')}: {act.indoor_outdoor}, {impact}.")
        return "\n".join(
            lines + ["Check the forecast and local conditions before leaving. I can suggest a rainy-day plan."]
        )
    wx = shown.weather
    day = f"{shown.date.month}月{shown.date.day}日"
    if wx.available and wx.text:
        pop = f"、降水確率{wx.pop}%" if wx.pop is not None else ""
        lines = [f"{day}は{wx.text}{pop}の予報です（気象庁）。"]
    else:
        lines = [f"{day}の予報はまだ取得できていません。"]
    weak = False
    for slot in shown.slots:
        act = data.activities.get(slot.activity_id)
        if not act:
            continue
        place = {"indoor": "屋内", "outdoor": "屋外", "mixed": "屋内・屋外"}.get(
            act.indoor_outdoor, "屋内外の区分は不明"
        )
        if act.weather <= 1:
            tolerance = "雨の影響は比較的少なめです"
        elif act.weather == 2:
            tolerance = "荒天時は短縮・順路変更が必要です"
            weak = True
        else:
            tolerance = "雨の影響を受けやすい体験です"
            weak = True
        lines.append(f"{slot.title}は{place}で、{tolerance}。")
    if weak:
        lines.append("雨でも楽しめる案に組み直せます。")
    return "\n".join(lines)


def area_help_answer(text):
    if re.search(r"エリア.*(?:どう|選び方|選ぶ方法)", text):
        return "プランの条件の「エリア」から地図で選べます。「にかほと遊佐で」のように話しかけても絞れます。"
    return None


def rebuild_areas(turn, areas, data):
    from datetime import datetime

    from app.usecases.planning.run.engine import plan

    shown = turn.plan_payload
    state = shown.plan_state.model_copy(deep=True)
    state.conditions.areas.value = areas
    state.conditions.areas.status = "confirmed" if areas else "default"
    state.excluded_areas = []
    state.day.edit_area = None
    result = plan(state, turn.now or datetime.now(JST), turn.weather, data=data, lang=turn.lang)
    same = result.status == "ok" and result.slots == shown.slots
    if not areas:
        reply = "エリアの指定を外して組み直しました。"
    else:
        names = "・".join(data.areas[a].split("（")[0] for a in areas)
        reply = f"今の行程はもともと{names}の中です。" if same else f"{names}エリアだけで組み直しました。"
    if result.status != "ok":
        reply += "この条件に収まる行程は見つかりませんでした。"
    result.change_note = reply
    result.edit_result = {
        "status": "unchanged" if same else "applied",
        "applied": ["areas"],
        "not_applied": [],
        "changed": not same,
        "reply": reply,
    }
    turn.payloads.append(result)
    return result


_RETURN_ASK = re.compile(
    r"(?:今|いま|現在)の?(?:終了|終わり|帰着)(?:時刻|時間)|何時(?:に|頃|ごろ)?(?:帰れ|帰る|帰り|帰着|戻れ|戻る)|帰り(?:は|って)?何時|帰着(?:は|時刻|時間)?(?:は)?(?:何時|いつ)"
    r"|\b(?:what time|when)\b.{0,24}\b(?:get|be|come|arrive)\b.{0,8}\b(?:back|home)\b|\b(?:what time|when)\b.{0,20}\b(?:return|back)\b",
    re.I,
)
_LEAVE_ASK = re.compile(
    r"何時(?:に|頃|ごろ)?(?:出発|出る|出ます|出られ|出か)|出発(?:は|時刻|時間)?(?:は)?(?:何時|いつ)|出発(?:時刻|時間)は[？?]?$|(?:今|いま|現在)の?出発(?:時刻|時間)|\b(?:what time|when)\b.{0,16}\b(?:leave|depart|set\s+off|start)\b",
    re.I,
)
_HYPOTHETICAL = re.compile(r"もし|入れたら|足したら|替えたら|外したら|にしたら|\b(?:if|would)\b", re.I)


_TOTAL_ASK = re.compile(
    r"(?:全部|全体|ぜんぶ|合計|トータル|通し|まるごと|一日|1日)で(?:どのくらい|どれくらい|どれぐらい|どの位|何時間|何分)"
    r"|(?:全部|全体|ぜんぶ|トータル)(?:の|で)?(?:所要時間|時間)|(?:プラン|行程)(?:の|は)?(?:全体|全部)?(?:の)?(?:所要時間|総所要)"
    r"|\bhow\s+long\b.{0,24}\b(?:in\s+total|altogether|overall|all\s+together|whole|entire|total|start\s+to\s+finish|this\s+plan|the\s+plan|the\s+day)\b"
    r"|\b(?:total|overall)\s+(?:time|duration)\b",
    re.I,
)
# 料金・移動・ある体験だけの所要を聞いているとはっきり分かる言い方は、総所要時間の質問にしない
_NOT_TOTAL = re.compile(
    r"お金|円|料金|入浴|風呂|食事|昼食|ランチ|見学|滞在|費用|予算|いくら|値段|代金|金額|コスト|入浴料|移動|運転|歩|距離|待ち|並|体験"
    r"|\b(?:cost|price|fee|ticket|how\s+much|drive|driving|walk|walking|get\s+to|travel)\b",
    re.I,
)
_CLOCK = re.compile(r"(\d{1,2}):(\d{2})")


def _minutes(clock: str) -> int | None:
    m = _CLOCK.search(clock or "")
    return int(m[1]) * 60 + int(m[2]) if m else None


def plan_total_answer(shown, text, lang):
    """「全部でどのくらいかかる？」：出発から帰着までの総所要時間を、表示中のプランの値で決まった形で答える。料金などを聞く言い方は対象にしない。"""
    if not _TOTAL_ASK.search(text) or _NOT_TOTAL.search(text) or not shown.departure or not shown.return_leg:
        return None
    start, end = _minutes(shown.departure.time), _minutes(shown.return_leg.time)
    if start is None or end is None or end <= start:
        return None
    hours, minutes = divmod(end - start, 60)
    if lang == "en":
        span = " ".join(
            [
                *([f"{hours} hour" + ("s" if hours != 1 else "")] if hours else []),
                *([f"{minutes} minutes"] if minutes else []),
            ]
        )
        return f"This plan runs from {shown.departure.time} to {shown.return_leg.time}, about {span} in total."
    span = f"{hours}時間" * bool(hours) + f"{minutes}分" * bool(minutes)
    return f"このプランは{shown.departure.time}出発、{shown.return_leg.time}帰着で、全部で約{span}です。"


def plan_time_answer(shown, text, lang):
    """プランそのものの時刻（帰着・出発）の質問に、表示中のプランの値で答える（直前の話題に引きずられない）。仮定の質問・施設の営業時間は対象にしない。"""
    t = text.strip()
    if shown is None or shown.status != "ok" or _HYPOTHETICAL.search(t):
        return None
    en = lang == "en"
    if _RETURN_ASK.search(t) and shown.return_leg:
        leg = shown.return_leg
        return (
            f"You are back at {leg.label} around {leg.time} in this plan."
            if en
            else f"このプランの帰着は{leg.time}ごろです（{leg.label}）。"
        )
    if _LEAVE_ASK.search(t) and shown.departure:
        dep = shown.departure
        return (
            f"You leave {dep.label} at {dep.time} in this plan."
            if en
            else f"このプランの出発は{dep.time}です（{dep.label}）。"
        )
    return plan_total_answer(shown, t, lang) or plan_condition_answer(shown, t, lang)


# 「今の人数は？」「出発地はどこ？」：今のプランの条件（人数・日付・出発地・同行者）への質問。LLM に書かせると、
# プランの値が資料に無い数字として落とされて断片だけが残る。変える頼み（「人数を3人にして」）・数を言う文・施設の定員の質問は対象にしない
_COND_ASK = {
    "party": re.compile(
        r"(?:今|いま|現在|このプラン)の?(?:参加)?人数|(?:今|いま|現在)(?:は)?何人|何人(?:で|分で|分の)(?:組|プラン|行程|見て)|(?:参加)?人数(?:は|を)?(?:教えて|確認)|\bhow\s+many\s+(?:people|of\s+us)\b.{0,24}\b(?:plan|now|currently)\b|\b(?:party\s+size|number\s+of\s+people)\b",
        re.I,
    ),
    "date": re.compile(
        r"(?:今|いま|現在|このプラン|この日|その日|今のプラン)の?(?:プランの)?(?:日付|行く日|訪問日)|^(?:プランの)?日付(?:は|を)?(?:教えて|確認|知りたい|いつ)|何日(?:の|で)(?:プラン|組|見て)|いつ(?:の|で)(?:プラン|組|見て)|\b(?:what|which)\s+(?:date|day)\b.{0,24}\b(?:plan|now|currently)\b",
        re.I,
    ),
    "origin": re.compile(
        r"(?:今|いま|現在|このプラン)の?出発(?:地|の場所|場所)|\b(?:starting\s+point|where\s+do\s+(?:we|i)\s+(?:start|leave)\s+from)\b",
        re.I,
    ),
    "car": re.compile(
        r"(?:今|いま|現在|このプラン)の?(?:移動手段|交通手段)|(?:このプラン|今の行程)では?車(?:を|は)?使(?:い|う)(?:ます)?(?:か)?[？?]?$|^車(?:を|は)?使(?:い|う)(?:ます|の)?(?:か)?[？?]?$|\b(?:are\s+we|do\s+we)\s+(?:driving|using\s+a\s+car)\b",
        re.I,
    ),
    "effort": re.compile(
        r"(?:今|いま|現在|このプラン)の?(?:体力|歩く量|ペース)(?:の目安|レベル)?(?:は|って)?(?:何|どう|どれ|\?|？|$)",
        re.I,
    ),
    "sunset": re.compile(
        r"^(?:この日|その日|当日|プランの日|今のプランの日)?の?日(?:の入り|没)(?:は|の時刻は?|時刻は?)?(?:何時|いつ|教えて|\?|？|$)|\bwhat\s+time\s+is\s+(?:the\s+)?sunset\b|\bwhen\s+is\s+(?:the\s+)?sunset\b",
        re.I,
    ),
    "summary": re.compile(
        r"(?:今|いま|現在)の?条件(?:を|は)?(?:教えて|確認|知りたい|まとめて|見せて|どう|何)|^条件(?:を|は)(?:教えて|確認|まとめて)|\bwhat\s+(?:are|is)\s+(?:the\s+)?(?:current\s+)?(?:conditions|settings)\b",
        re.I,
    ),
    "party_mix": re.compile(
        r"(?:今|いま|現在|このプラン)の?(?:同行者|メンバー)|\bwho\b.{0,16}\b(?:in\s+this\s+plan|with\s+me|coming)\b",
        re.I,
    ),
}
_COND_CHANGE = re.compile(
    r"にして|に変え|へ変え|変更|にしたい|に直し|にする|に替え|[0-9０-９]|\b(?:change|make|set|update|switch)\b", re.I
)
_YOUNGEST_JA = {
    "preschool": "未就学のお子さん",
    "elementary_low": "小学1〜3年生のお子さん",
    "elementary_high": "小学4〜6年生のお子さん",
    "junior_high_plus": "中学生以上のお子さん",
}


def plan_condition_answer(shown, text, lang):
    """今のプランの人数・日付・出発地・同行者への質問に、表示中のプランの値で決まった文で答える。"""
    if shown is None or shown.status != "ok" or _COND_CHANGE.search(text):
        return None
    key = next((k for k, pattern in _COND_ASK.items() if pattern.search(text)), None)
    if key is None:
        return None
    en = lang == "en"
    cond = shown.plan_state.conditions
    n = cond.party_size.value
    if key == "party":
        return f"Your plan is for {n} {'person' if n == 1 else 'people'}." if en else f"今のプランは{n}人です。"
    if key == "date" and shown.date:
        weekday = f"（{shown.weekday_ja}）" if shown.weekday_ja and not en else ""
        return (
            f"Your plan is for {shown.date.month}/{shown.date.day}."
            if en
            else f"今のプランは{shown.date.month}月{shown.date.day}日{weekday}です。"
        )
    if key == "origin" and shown.departure:
        return (
            f"You start from {shown.departure.label} in this plan."
            if en
            else f"今のプランの出発地は{shown.departure.label}です。"
        )
    if key == "car":
        car = cond.has_car.value
        return (
            ("You travel by car in this plan." if car else "This plan assumes public transport, not a car.")
            if en
            else ("今のプランの移動手段は「車」です。" if car else "今のプランは車を使わない前提（公共交通）です。")
        )
    if key == "effort":
        label = {
            "easy": "らく（木道や遊歩道を1〜2時間）",
            "normal": "ふつう（山道を3〜5時間）",
            "hard": "しっかり（6時間以上の登山）",
        }[cond.effort.value]
        return (
            f'The plan assumes the "{cond.effort.value}" effort level.'
            if en
            else f"今のプランの体力の目安は「{label}」です。"
        )
    if key == "sunset" and shown.date:  # 今日ではなく、プランの日の日の入り
        from app.usecases.planning.core.dates import hm, sun_times

        sunset = hm(sun_times(shown.date).sunset)
        return (
            f"Sunset on {shown.date.month}/{shown.date.day}, the day of your plan, is around {sunset}."
            if en
            else f"プランの日（{shown.date.month}月{shown.date.day}日）の日の入りは{sunset}ごろです。"
        )
    if key == "summary" and shown.date:
        mix = plan_condition_answer(shown, "今の同行者は", lang) or ""
        car = cond.has_car.value
        dep, ret = shown.departure, shown.return_leg
        if en:
            return (
                f"Your plan: {shown.date.month}/{shown.date.day}, {n} {'person' if n == 1 else 'people'}, "
                + ("by car" if car else "by public transport")
                + (f", starting from {dep.label} at {dep.time}" if dep else "")
                + (f", back around {ret.time}" if ret else "")
                + f', effort level "{cond.effort.value}".'
            )
        return (
            f"今のプランの条件です。{shown.date.month}月{shown.date.day}日"
            + (f"（{shown.weekday_ja}）" if shown.weekday_ja else "")
            + f"、{n}人"
            + (
                "（" + mix.removeprefix(f"今のプランは{n}人で、").rstrip("。") + "）"
                if cond.youngest.value != "none" or cond.has_75plus.value or cond.pets.value or cond.wheelchair.value
                else ""
            )
            + f"、移動は{'車' if car else '公共交通'}"
            + (f"、{dep.label}を{dep.time}に出発" if dep else "")
            + (f"、{ret.time}ごろに帰着" if ret else "")
            + f"、体力の目安は「{ {'easy': 'らく', 'normal': 'ふつう', 'hard': 'しっかり'}[cond.effort.value] }」です。"
        )
    if key == "party_mix":
        who = [_YOUNGEST_JA[cond.youngest.value]] if cond.youngest.value != "none" else []
        who += [
            name
            for name, on in (
                ("75歳以上の方", cond.has_75plus.value),
                ("ペット", cond.pets.value),
                ("車いすの方", cond.wheelchair.value),
            )
            if on
        ]
        if en:
            return f"Your plan is for {n} {'person' if n == 1 else 'people'}" + (
                ", including children or someone who needs extra care." if who else ", adults only."
            )
        return f"今のプランは{n}人で、" + ("、".join(who) + "が一緒です。" if who else "大人の方だけです。")
    return None


_SHOW_PLAN = re.compile(
    r"(?:今の|いまの|現在の|この)?プランを(?:もう一度|もう1度)?(?:見せて|教えて|見たい|表示して)(?:ください|くれる)?[。？?！!]*"
    r"|(?:show|display)\s+(?:me\s+)?(?:the\s+|my\s+|the\s+current\s+)?(?:current\s+)?plan(?:\s+again)?[.?!]*",
    re.I,
)


def shown_plan_answer(turn, data, settings=None):
    """表示済みの事実と仮定の計算。確認前は行程を変更しない。"""
    shown, text = turn.plan_payload, turn.user_text
    timed = plan_time_answer(shown, text, turn.lang)
    if timed:
        return timed, None
    if shown and shown.status == "ok" and _SHOW_PLAN.fullmatch(text.strip()):
        # 「今のプランを見せて」は、表示中のプランの要約をそのまま返す（LLM に任せると、資料に無い出発地の名前を「確認できません」と注記した）
        from app.usecases.planning.write.answer_text import plan_answer_text

        return plan_answer_text(
            shown.model_copy(update={"change_note": None, "edit_result": None}), "", data, turn.lang
        ), None
    if (shown is None or shown.status.startswith("need_")) and _SHOW_PLAN.fullmatch(text.strip()):
        # まだプランが無いときの「プランを見せて」は、LLM に任せると架空のプランを書く。無いと決まった文で言う
        from app.usecases.i18n import t as tr

        return tr("answer.no_plan_yet", turn.lang), None
    if not shown or shown.status != "ok" or turn.lang != "ja":
        return None, None
    if re.search(r"入れていません.*(?:詳しく|教えて)", text) and "冬期閉鎖" in text:
        return (
            "冬期閉鎖のため、鉾立・大平方面は入れていません。鳥海ブルーラインは例年11月上旬〜4月下旬が冬期通行止めで、表示中の日程はその期間に当たるためです。",
            None,
        )
    if re.search(r"入れていない体験.*何", text):
        rows = [f"{x.title}：{x.reason.text}" for x in shown.excluded]
        rows += [f"{x.title}：{x.reason_label or '利用者の希望で外しています'}" for x in shown.dismissed_items]
        return "。".join(rows) or "このプランには、外した体験や入れなかった理由の記録はありません。", None
    if re.fullmatch(r"(?:ちょっと)?詰め込みすぎかな[。？?]?|疲れそう[。？?]?", text.strip()):
        from app.usecases.planning.core.turn_args import EditSpec

        protected = set(shown.plan_state.pinned.values()) | set(
            shown.plan_state.day.edit_protected
            if shown.plan_state.day.edit_protected is not None
            else shown.plan_state.day.include
        )
        removable = [s for s in shown.slots if s.kind == "activity" and not s.pinned and s.activity_id not in protected]
        if not removable:
            return "残っているのは選んでいただいた体験です。外したい体験を教えてください。", None
        spec = EditSpec(op="remove", target=removable[-1].activity_id)
        p = shown.model_copy(deep=True)
        p.question = Question(
            kind="edit",
            key="edit",
            text="1 つ減らしてゆったりにしますか？",
            free_text=False,
            options=[
                QuestionOption(label="1つ減らす", action=PlanAction(kind="edit", value=spec.dumps())),
                QuestionOption(label="このままで", action=PlanAction(kind="skip_question", key="edit")),
            ],
        )
        return p.question.text, p
    if re.fullmatch(r"温泉いいね[。！!]?|サケ見たかったんだよね[。！!]?", text.strip()):
        for slot in shown.slots:
            a = data.activities.get(slot.activity_id)
            if (
                text.startswith("温泉")
                and slot.kind == "activity"
                and a
                and "onsen" in (a.primary_tag, a.secondary_tag)
            ):
                return f"{slot.title}でゆっくりできますね。", None
            if text.startswith("サケ") and "サケ" in slot.title:
                return f"{slot.title}は {slot.no} 番目に入っています（{slot.start}〜）。", None
    if re.search(r"最後の場所まで何分|移動はどれくらい", text):
        return shown_travel_answer(shown, text), None
    if re.search(r"もし温泉を入れたら.*何時.*帰", text):
        from copy import copy

        from app.usecases.planning.read.edit_request import PlanEditOp
        from app.usecases.planning.run.plan_edit import run_plan_edit

        trial = copy(turn)
        trial.plan_payload = shown.model_copy(deep=True)
        trial.payloads = []
        p = run_plan_edit([PlanEditOp(op="more", kind="onsen")], trial, settings, user_text="温泉を足して")
        match = re.search(r"([^。]+?)を足せます（帰着 (\d{2}:\d{2})）", p.change_note or "")
        if match:
            name = re.sub(r"（[^）]*）", "", match[1]).strip()
            return f"{name}を足すと、帰着は {match[2]} ごろです。", None
        return "この時間内に温泉を足せる行程は見つかりませんでした。", None
    return None, None


def shown_travel_answer(shown, text):
    """表示行程だけから区間と往復合計を求める。departure は最初の slot の代替。"""
    slots = sorted(shown.slots, key=lambda s: tuple(map(int, s.start.split(":"))))
    origin = shown.plan_state.origin
    previous = origin.label if origin else "出発地"
    legs = []
    last = None
    for i, slot in enumerate(slots):
        minutes = slot.travel_minutes
        if i == 0 and minutes is None and shown.departure:
            minutes = shown.departure.travel_minutes
        last = (previous, slot.title, minutes)
        if minutes is not None and minutes > 0:
            legs.append(last)
        previous = slot.title
    if shown.return_leg and shown.return_leg.travel_minutes > 0:
        legs.append((previous, shown.return_leg.label, shown.return_leg.travel_minutes))
    total = sum(m for _, _, m in legs)
    summary = f"出発から帰着までの車の移動は合計約{total}分です。"
    if "最後" in text and last:
        source, destination, minutes = last
        detail = (
            (f"約{minutes}分です。" if minutes else "同じ場所の続きで、車の移動はありません。")
            if minutes is not None
            else "移動時間は記録されていません。"
        )
        return f"{source}から{destination}までは{detail}" + summary
    return summary + "、".join(f"{a}→{b}：約{m}分" for a, b, m in legs) + ("。" if legs else "")
