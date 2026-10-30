"""Pure, localized intake utterances and natural option answers."""
import re
from app.usecases.planning.origin import state_origin_label
from app.usecases.i18n import t
from app.usecases.planning.dates import weekday_ja

KEYS = {"visit_date", "start_time", "party", "party_size", "youngest", "has_car", "effort", "interest", "values"}


def active(state):
    return state.intake and "intake_done" not in state.asked


def fill_answers(q, lang):
    for i, o in enumerate(q.options):
        a = o.action
        if q.key == "party" and i < 4:
            o.answer = t("answer.party_" + ("solo", "two", "group", "children")[i], lang)
        elif q.key == "party_size":
            o.answer = t("answer.party_count", lang, n=a.value)
        elif q.key == "youngest":
            # English labels are age ranges, suitable after "is".
            o.answer = t("answer.youngest", lang, label=youngest_label(a.value, lang))
        elif q.key == "has_car":
            o.answer = t("answer.car_yes" if a.value else "answer.car_no", lang)
        elif q.key == "effort":
            o.answer = t(f"answer.effort_{a.value}", lang)
        elif q.key == "interest":
            o.answer = t("answer.interest", lang, tag=o.label)


def youngest_label(value, lang):
    label = t(f"youngest.{value}", lang)
    if lang == "en":
        label = label.replace("Preschool children", "preschool age").replace("Grades", "in grades").replace("Children", "aged")
    return label


def date_label(d, lang):
    if lang == "en":
        return f"{('Mon','Tue','Wed','Thu','Fri','Sat','Sun')[d.weekday()]}, {('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec')[d.month-1]} {d.day}"
    return f"{d.month}月{d.day}日（{weekday_ja(d)}）"


def clock(n, lang):
    if lang == "en":
        from app.usecases.planning.dates import hm
        return hm(n)
    return f"{n//60}時" + ("半" if n%60 == 30 else f"{n%60}分" if n%60 else "")


def safety_prefix(user_text, now, data, lang="ja", *, solo_time=False, answer=""):
    """初回の注意は知識の文を使い、既出なら重ねない。"""
    from app.usecases.caveats import required_caveats, is_present
    if solo_time and not (
        re.search(r"一人|ひとり|1人|単独|\b(?:alone|solo|by myself)\b", user_text, re.I)
        and re.search(r"早朝|朝早く|夕方|夜|\b(?:early|dusk|evening)\b", user_text, re.I)
    ):
        return ""
    warnings = required_caveats(user_text, "", now, data)
    if solo_time:
        warnings = [w for w in warnings if w.rule_id == "GATE-SOLO-5"]
    if not warnings:
        return ""
    warning = next((w for w in warnings if w.rule_id == "GATE-SOLO-5"), warnings[0])
    if is_present(warning.rule_id, answer):
        return ""
    raw = warning.lead_en if lang == "en" and warning.lead_en else warning.what
    sentence = re.split(r"(?<=[。])|(?<=\.)(?=\s)", raw)[0].strip()
    return sentence if sentence.endswith(("。", ".", "?", "？")) else sentence + ("." if lang == "en" else "。")


def utterance(p, before, now, weather, data, lang="ja", action=None, hints=(), question_text=None, user_text=""):
    """Compose a single question; never include a change note. Mutate only result state."""
    from app.usecases.planning import render
    from app.usecases.planning.context import PlanContext
    st, c, old = p.plan_state, p.plan_state.conditions, before.conditions
    index = len(KEYS.intersection(before.asked)) % 3
    values = []
    date_changed = c.visit_date != old.visit_date and c.visit_date.value is not None
    if date_changed:
        values.append(date_label(c.visit_date.value, lang))
    stay_answer = action and ((action.chip_id or "").startswith("stay:") or action.key == "stay")
    for key in (() if stay_answer else ("start_time", "end_time")):
        v, prev = getattr(c, key), getattr(old, key)
        if v != prev and v.value is not None:
            value = clock(v.value, lang)
            if key == "end_time" and c.visit_date.value:
                ctx = PlanContext.build(data, st, now, weather)
                if v.value == ctx.sun.sunset:
                    value = "sunset" if lang == "en" else "日の入りごろ"
            values.append(("until " if key == "end_time" else "from ") + value if lang == "en" else value + ("まで" if key == "end_time" else "から"))
    if len(values) >= 2 and values[-2].endswith("から") and values[-1].endswith("まで"):
        values[-2:] = [values[-2] + values[-1]]  # 範囲は1つの語で（「10時から15時まで」）
    elif len(values) >= 2 and values[-2].startswith("from ") and values[-1].startswith("until "):
        values[-2:] = [values[-2] + " to " + values[-1].removeprefix("until ")]
    if c.has_75plus != old.has_75plus and c.has_75plus.value:
        values.append("someone aged 75 or over" if lang == "en" else "75歳以上の方も一緒")
    friends = re.search(r"(?:ともだち|友だち|友達)\s*(\d+)(?:人|にん)", user_text)
    if friends and c.party_size != old.party_size:
        values.append(f"お友だち{friends[1]}人とあなたの{c.party_size.value}人")
    children_added = "party_children" in st.asked and "party_children" not in before.asked
    # 計画71 R8：「雨でも子どもが飽きないとこ」は希望の一文（read_pending）で受ける。「お子さんも一緒」を重ねない
    from app.usecases.planning.intake_read import remarks
    kid_remark = bool({"kids", "lunch"} & set(remarks(user_text or "")))
    if children_added and not kid_remark:
        values.append("coming with children" if lang == "en" else "お子さんも一緒")
    if c.party_size != old.party_size and not (friends and lang != "en"):
        values.append((("just you" if c.party_size.value == 1 else f"{c.party_size.value} adults") if lang == "en" else ("ひとり" if c.party_size.value == 1 else f"大人{c.party_size.value}人")) if c.youngest.value == "none" else (f"{c.party_size.value} of you including the children" if lang == "en" else f"お子さんも入れて{c.party_size.value}人"))
    if c.youngest != old.youngest and c.youngest.value != "none" and c.youngest.status == "confirmed":
        values.append(t("answer.youngest", lang, label=youngest_label(c.youngest.value, lang)).removesuffix("です").replace("の子ども", ""))
    if any("お子さんも入れて" in v or "including the children" in v for v in values):
        # 「お子さんも入れて4人」で子どもの同行は言えている（計画71 R3：「…、お子さんも一緒ですね」の重なり）
        values = [v for v in values if v not in ("お子さんも一緒", "coming with children")]
    if c.has_car != old.has_car:
        values.append(("by car" if c.has_car.value else "without a car") if lang == "en" else ("車で" if c.has_car.value else "車なし"))
    if st.origin != before.origin and st.origin is not None and st.origin.status == "confirmed":
        # 計画36：出発地の答えにも受け答えを返す（「では、そのまま進めます」にならないように）
        values.append(f"from {state_origin_label(st.origin, data, lang)}" if lang == "en" else f"{st.origin.label}から")
    if c.effort != old.effort and c.effort.status == "confirmed":
        values.append(("easy walking" if lang == "en" else "ゆっくり歩ける程度")
                      if c.effort.value == "easy" else t(f"effort.{c.effort.value}", lang))
    if values and lang == "en":
        values[0] = values[0][:1].upper() + values[0][1:]
    ack = t(f"intake.ack{index}", lang, value=(", " if lang == "en" else "、").join(values)) if values else ""
    if children_added and len(values) == 1 and not kid_remark:
        ack = "Coming with children, then." if lang == "en" else "お子さんも一緒ですね。"
    if c.effort != old.effort and c.effort.status == "confirmed" and c.effort.value == "easy":
        ack = "Easy walking, then." if lang == "en" else "ゆっくり歩ける程度ですね。"
    if len(values) == 1 and c.has_car != old.has_car:
        ack = t(f"intake.car_{'yes' if c.has_car.value else 'no'}{index}", lang)
    situational_ack = _SITUATIONAL_ACK.get((action.key, str(action.value))) if action and action.kind == "set_condition" else None
    if situational_ack:
        # 計画41：状況の問いへの答えには、その答えの受け答えを返す（「では、そのまま進めます」にしない）
        ack = situational_ack[1 if lang == "en" else 0]
    if action and action.kind == "skip_question":
        ack = t(f"intake.skip{index}", lang)
    choice = next((h for h in reversed(st.history) if h.kind == "choose"), None)
    if choice and choice.seq > max((h.seq for h in before.history), default=0):
        if choice.target == "omakase":
            ack = t("note.omakase", lang)
        elif choice.target in data.activities:
            ack = t("intake.good_choice", lang, title=data.activities[choice.target].name(lang))
        elif choice.target in data.tag_labels:
            ack = t("note.choice", lang, what=render.tag_label(data, choice.target, lang))
    from app.usecases.planning.origin import is_closed_origin_question, stated_origin
    closed_origin = is_closed_origin_question(question_text)
    if not ack and not stay_answer and not closed_origin and KEYS.intersection(before.asked):
        ack = t(f"intake.skip{index}", lang)
    # 計画61：価値の文で日付・人数などの受け止めを消さない。
    value_ack = values_ack(before, st, data, lang)
    if value_ack:
        if ack in {t(f"intake.skip{i}", lang) for i in range(3)}:
            ack = ""  # 受け止めのあとに「承知しました。」を重ねない
        ack = value_ack + (" " if lang == "en" and ack else "") + ack
    named = [h.target for h in st.history if h.kind == "named" and h.seq > max((x.seq for x in before.history), default=0)]
    named_site_ids = {sid for aid in named if aid in data.activities for sid in data.activities[aid].site_ids}
    if choice and choice.seq > max((h.seq for h in before.history), default=0) and choice.target in data.activities:
        named_site_ids.update(data.activities[choice.target].site_ids)
    if user_text:
        # 名指しの体験は「…も入れますね。」で正式名を返すので、その場所の名前は重ねない。
        named_sites = [site.display_name(lang) for site in data.sites.values()
                       if site.id not in named_site_ids
                       and any(name and len(name) >= 2 and name.casefold() in user_text.casefold()
                               for name in (site.name, site.name_en))]
        # 計画61：かな書きの名指し（「りゅうがはら」）や英語の別名（Mototaki Underflow）も、その場所の正式名で受け止める。
        from app.usecases.planning.edit_parse import mentioned_activities
        chosen = choice.target if choice and choice.seq > max((h.seq for h in before.history), default=0) else None
        # 出発地を言った文の地名（「にかほ市の自宅から」）は、その市の名を持つ体験の名指しではない
        origin_set = st.origin != before.origin and st.origin is not None or closed_origin or stated_origin(user_text, data, lang) is not None
        named_text = re.sub(r"[^、。,.!?]*?から(?:出発|行く)?|\bfrom\s+[^,.!?]+", "", user_text) if origin_set else user_text
        for aid in mentioned_activities(named_text, data):
            if aid == chosen:
                continue  # 札で選んだ体験は「…ですね。」で正式名を返している
            site = data.sites.get(data.activities[aid].first_site) if data.activities[aid].site_ids else None
            if site is not None and site.id not in named_site_ids and site.display_name(lang) not in named_sites:
                named_sites.append(site.display_name(lang))
        topics = []
        for pattern, ja, en in (
            (r"紅葉|autumn leaves|fall colors", "紅葉", "autumn leaves"),
            (r"温泉|hot springs?", "温泉", "hot springs"),
            (r"子ども|子供|子連れ|children|kids?", "お子さんも一緒", "coming with children"),
            (r"雨が心配|worried about rain", "雨が心配なんですね", "you're worried about rain"),
        ):
            if re.search(pattern, user_text, re.I) and not ((kid_remark or any("お子さんも入れて" in v or "including the children" in v for v in values)) and ja == "お子さんも一緒"):
                topic = en if lang == "en" else ja
                if topic.casefold() not in {v.casefold() for v in values}:
                    topics.append(topic)
        child_count = re.search(r"子(?:ども|供)([1-9]\d*)人|\b(one|two|three|four|\d+) (?:children|kids?)\b", user_text, re.I)
        if child_count:
            count = child_count[1] or child_count[2]
            label = f"with {count} children" if lang == "en" else f"子ども{count}人と一緒"
            values = [label if v.casefold() in ('with children', '子どもと一緒', 'coming with children', 'お子さんも一緒') else v for v in values]
            topics = [label if v.casefold() in ('with children', '子どもと一緒', 'coming with children', 'お子さんも一緒') else v for v in topics]
        parts = list(dict.fromkeys([*values, *named_sites, *topics]))
        if parts:
            # 利用者の語を1文で受ける。プロフィールの差分から話題を作らない。
            joined = (", " if lang == "en" else "、").join(parts)
            joined = joined[:1].upper() + joined[1:] if lang == "en" else joined
            ack = (joined + (" — " if lang == "en" else "、") + value_ack if value_ack
                   else joined + " — got it." if lang == "en" else joined.removesuffix("ですね") + "ですね。")
        if re.search(r"温泉|hot springs?", user_text, re.I) and not any(re.search(r"温泉|hot springs?", a.name(lang), re.I) for a in data.activities.values()):
            ack += "温泉に入る体験は候補にありません。" if lang != "en" else " There are no hot spring bathing experiences in the options."
    from app.usecases.planning.intake_read import topic
    interest = topic(user_text)
    word = {"のぼりたい": "山に登りたい", "登りたい": "山に登りたい"}.get(interest[0], interest[0]) if interest else ""
    if re.search(r'nature', user_text, re.I):
        word = 'Nature and quiet places' if re.search(r'quiet', user_text, re.I) else 'Nature'
    elif re.search(r'自然', user_text) and re.search(r'静かな場所', user_text):
        word = '自然と静かな場所'
    elif lang == 'en' and word:
        word = word.capitalize()
    elif interest and re.search(r'海のほう', user_text):
        word = '海のほう'
    if interest and word.casefold() not in ack.casefold():
        if ack in {t(f"intake.skip{i}", lang) for i in range(3)}:
            ack = ""
        ack = (word + " — got it. " if lang == "en" else word + "ですね。") + ack
    for aid in dict.fromkeys(named):
        if aid in data.activities:
            ack += (" " if lang == "en" and ack else "") + t("intake.named_add", lang, title=data.activities[aid].name(lang))
    prefix = ""
    from app.usecases.pending_reply import conditional_consultation
    if conditional_consultation(user_text):
        ack = "I can plan a day that works for those conditions." if lang == "en" else "その条件でも楽しめるように組めます。"
    if user_text and not (set(before.asked) - {"voi", "agentq"}) and re.search(r"一人|ひとり|単独|早朝|夕方|夜|熊|クマ|\b(?:alone|solo|early|evening|night|bear)\b", user_text, re.I):
        prefix = safety_prefix(user_text, now, data, lang)
    from app.usecases.planning.origin import outside_destination
    outside = not (set(before.asked) - {"voi", "agentq"}) and outside_destination(user_text, data)
    if outside:
        prefix = ("This app plans day trips in Chokai Quasi-National Park; I'll plan your day there." if lang == "en" else "このアプリは鳥海国定公園の日帰りプランです。鳥海国定公園で組みますね。")
        ack = ""
    from app.usecases.planning.intake_read import remark_ack
    rem_ack = remark_ack(user_text, lang).strip() if user_text and not outside else ""
    if rem_ack:
        # 計画71 R8：雨・子ども向け・お昼の希望は、言ったとおりに受け止める
        if ack in {t(f"intake.skip{i}", lang) for i in range(3)}:
            ack = ""
        ack = ack + (" " if lang == "en" and ack else "") + rem_ack
    touch = ""
    if date_changed and weather and weather.forecast_ok:
        from app.usecases.planning.engine import _assemble
        forecast_ctx, res = _assemble(st, now, weather, data)
        summary = render.weather_summary(res, forecast_ctx, lang)
        if summary.available:
            # Match the selected plan's prefecture and rain mode, not the first forecast.
            match = re.match(r"\s*(晴れ?|くもり|曇り?|雨|雪)", summary.text or "")
            if match:
                category = match[1]
                fc_pop = summary.pop
                category = "晴れ" if category.startswith("晴") else "くもり" if category.startswith("曇") else category
                text = {"晴れ": "Clear skies", "くもり": "Cloudy skies", "雨": "Rain", "雪": "Snow"}[category] if lang == "en" else category
                pop = t("intake.pop", lang, pop=fc_pop) if fc_pop is not None and category in ("雨", "雪") else ""
                touch = t("intake.forecast", lang, weather=text, pop=pop)
                if lang == "en" and category in ("晴れ", "くもり"):
                    touch = touch.replace(" is forecast", " are forecast")
    if not touch and st.focus in data.activities and "focus_duration" not in st.asked:
        act = data.activities[st.focus]
        duration = render.duration_label(act, lang)
        if (act.dmin or act.dmax) and duration and p.status != "need_date":
            dur = duration.removeprefix("about ").removeprefix("約")
            touch = t("intake.duration", lang, title=act.name(lang), duration=dur)
            st.asked.append("focus_duration")
    key = p.question.key if p.question else "start_time" if p.status == "need_time" else "visit_date"
    question = question_text or (t("voi.party", lang) if key == "party" and "voi" in st.asked else None) or t("intake.time" if key == "start_time" else "note.need_date" if key == "visit_date" else "intake.effort" if key == "effort" else f"question.{key}", lang)
    if key == "visit_date" and c.visit_date.value and c.visit_date.value < now.date():
        question = t("note.past_date", lang)
    if not question.endswith(("。", "？") if lang != "en" else (".", "?")):
        question += "." if lang == "en" else "。"
    sentences = []
    for part in (prefix, ack, *hints, touch, question):
        part = part.strip()
        if part:
            if not part.endswith((".", "?", "。", "？")):
                part += "." if lang == "en" else "。"
            sentences.append(part)
    text = (" " if lang == "en" else "").join(sentences)
    if p.question:
        p.question.lead = (" " if lang == "en" else "").join(sentences[:-1])
        if p.question.lead and lang == "en":
            p.question.lead += " "
        p.question.text = text
    else:
        p.notes = [text]
    p.change_note = None


_SITUATIONAL_ACK = {
    ("booking", "keep"): ("予約して行くんですね", "Got it, you'll book it"),
    ("booking", "drop"): ("予約の要らない体験で考えますね", "I'll look at experiences that don't need booking"),
    ("bear", "keep"): ("入れておきますね", "I'll keep it in"),
    ("bear", "drop"): ("ほかの体験にしますね", "I'll choose another experience"),
    ("weather_mode", "rain"): ("屋内中心で組みますね", "I'll keep it mostly indoors"),
    ("weather_mode", "fair"): ("雨でも外を歩く体験を入れますね", "I'll include outdoor walks even in the rain"),
    ("peak_first", "True"): ("見ごろの場所を優先しますね", "I'll put the seasonal highlights first"),
    ("peak_first", "False"): ("見ごろにはこだわらずに組みますね", "I won't prioritise seasonal spots"),
    ("avoid_previous", "True"): ("今回は別の場所を中心にしますね", "I'll focus on different places this time"),
    ("avoid_previous", "False"): ("前と同じ場所も含めて組みますね", "I'll include places from last time too"),
}


def values_ack(before, state, data, lang="ja"):
    seq = max((h.seq for h in before.history), default=0)
    new = [h for h in state.history if h.seq > seq]
    answered = any(h.kind == "choose" and h.reason == "values" for h in new)
    observed = any(h.kind == "value" and h.reason == "text" for h in new)
    if not (answered or observed or state.chosen_values != before.chosen_values):
        return ""
    if not state.chosen_values:
        return t("values.omakase_ack", lang) if answered else ""
    labels = [data.value_labels[v]["short_en" if lang == "en" else "short_ja"] for v in state.chosen_values]
    return t("values.ack", lang, values=(" and " if lang == "en" else "と、").join(labels))


def values_question(state, data, lang="ja"):
    from app.schemas.plan import Question, QuestionOption, PlanAction, VALUE_IDS
    state.asked.append("values")
    opts = []
    previous = []
    if state.intake and "voi" in state.asked and "values_confirm" not in state.asked and not state.chosen_values:
        previous = [v for v in VALUE_IDS if v in state.values
                    and state.values[v].status == "confirmed" and state.values[v].mean >= 1.0
                    and state.values[v].n > 0]
        previous.sort(key=lambda v: (-state.values[v].mean * state.values[v].n, VALUE_IDS.index(v)))
        previous = previous[:2]
    text = t("question.values", lang)
    if previous:
        state.asked.append("values_confirm")
        labels = [data.value_labels[v]["short_en" if lang == "en" else "short_ja"] for v in previous]
        text = t("values.confirm", lang, values=(" and ".join(label.removeprefix("the ") for label in labels)
                                               if lang == "en" else "と、".join(labels)))
        opts.append(QuestionOption(label=t("values.same", lang), answer=t("values.same_answer", lang),
                    action=PlanAction(kind="set_condition", key="values", value=",".join(previous))))
    for v in VALUE_IDS:
        label = data.value_labels[v][lang]
        opts.append(QuestionOption(value_id=v, label=label, answer=t("values.answer", lang, label=label),
                    action=PlanAction(kind="set_condition", key="values", value=v)))
    opts.append(QuestionOption(label=t("values.omakase", lang), answer=t("values.omakase_answer", lang),
                action=PlanAction(kind="set_condition", key="values", value="omakase")))
    return Question(kind="values", key="values", max_choices=2, text=text, options=opts)


def premise_line(state, data, lang="ja"):
    """Explain only omitted conditions, using their current values."""
    c, items = state.conditions, []
    if state.origin and state.origin.status == "device":
        items.append("setting off from your current location" if lang == "en" else "現在地から出発")
    if "premise:party_count" in state.asked:
        n = c.party_size.value
        qualifier = ("車いすを使う方" if c.wheelchair.value else "75歳以上の方" if c.has_75plus.value
                     else "子ども" if c.youngest.value != "none" else "")
        if lang == "en":
            number = {1: "one", 2: "two", 3: "three"}.get(n, str(n))
            who = ("a wheelchair user" if c.wheelchair.value else "someone aged 75 or over" if c.has_75plus.value
                   else "children" if c.youngest.value != "none" else "")
            items.append(f"{number} people including {who}" if who else "just you" if n == 1 else f"{number} adults")
        else:
            items.append(f"{qualifier}を含めて{n}人" if qualifier else "ひとり" if n == 1 else f"大人{n}人")
    if "premise:youngest" in state.asked:
        label = youngest_label(c.youngest.value, lang)
        items.append(f"the youngest being {label}" if lang == "en" else f"いちばん下は{label}")
    if "premise:has_car" in state.asked:
        items.append(("travelling by car" if c.has_car.value else "without a car") if lang == "en"
                     else "車あり" if c.has_car.value else "車なし")
    if "premise:effort" in state.asked:
        effort = ({"easy": "easy walking", "normal": "moderate walking", "hard": "plenty of walking"}[c.effort.value]
                  if lang == "en" else "歩くのは" + {"easy": "らく", "normal": "ふつう", "hard": "しっかり"}[c.effort.value])
        if c.effort.status == "inferred" and c.effort.value == "easy" and (c.has_75plus.value or c.youngest.value == "preschool"):
            who = ("someone aged 75 or over" if c.has_75plus.value else "young children") if lang == "en" else ("75歳以上の方" if c.has_75plus.value else "小さなお子さん")
            effort += f" (to suit {who})" if lang == "en" else f"（{who}に合わせて）"
        items.append(effort)
    if not items:
        return ""
    if lang == "en":
        joined = ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else items[0]
        return f"I planned this for {joined}. If any of that is wrong, you can change it in the conditions below."
    return "・".join(items) + "、で組みました。違っていれば下の条件から直せます。"


def first_premise(payload, before, data, lang="ja"):
    """Mark the first completed intake reply before its snapshot is saved."""
    st = payload.plan_state
    if (payload.status in ("ok", "no_plan") and ("voi" in st.asked or st.origin and st.origin.status == "device") and "intake_done" in st.asked
            and "intake_done" not in before.asked and "premise_shown" not in st.asked):
        # 言葉で同行者（「子どもと」）が分かって「誰と」を聞かなかったとき、人数は既定か推した値のまま：前提に出す
        for cond, marker in (("party_size", "premise:party_count"), ("has_car", "premise:has_car"), ("effort", "premise:effort")):
            if getattr(st.conditions, cond).status != "confirmed" and marker not in st.asked:
                st.asked.append(marker)  # 聞かずに置いた値（既定・言葉から推した値）はすべて前提として見せる
        if st.conditions.youngest.value != "none" and st.conditions.youngest.status != "confirmed" and "premise:youngest" not in st.asked:
            st.asked.append("premise:youngest")
        if st.origin and st.origin.status == "device" and "premise:origin" not in st.asked:
            st.asked.append("premise:origin")
        line = premise_line(st, data, lang)
        if line:
            st.asked.append("premise_shown")
        return line
    return ""


def skip_requested(text):
    return bool(re.fullmatch(r"(?:決めずに進め(?:る|てください)|skip(?: this)? for now)[。.!！]*", text.strip(), re.I))
