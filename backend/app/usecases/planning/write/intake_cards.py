"""聞き取りの受け止めの文（utterance）と、問いのカード・選択肢の答えの文を作る。"""

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from app.schemas.plan import VALUE_IDS, PlanAction, PlanState, Question, QuestionOption
from app.usecases.answers.caveats import is_present, required_caveats
from app.usecases.dialogue.plan_day_routing import conditional_consultation
from app.usecases.i18n import t
from app.usecases.planning.apply.intake_answer import remark_ack, remarks
from app.usecases.planning.apply.intake_answer import topic as read_topic
from app.usecases.planning.apply.preferences import has_weak_member
from app.usecases.planning.core import verify
from app.usecases.planning.core.assemble import AssembleResult
from app.usecases.planning.core.dates import clock_label, weekday_ja
from app.usecases.planning.core.origin import (
    is_closed_origin_question,
    outside_destination,
    state_origin_label,
    stated_origin,
)
from app.usecases.planning.core.plan_context import PlanContext, active, tag_label
from app.usecases.planning.read.edit_parse import mentioned_activities
from app.usecases.planning.read.preference_mentions import drop_negated
from app.usecases.planning.write import render, render_assumptions, render_reason
from app.usecases.planning.write import voi as voi_probe
from app.usecases.planning.write.render import build_slots

KEYS = {"visit_date", "start_time", "party", "party_size", "youngest", "has_car", "effort", "interest", "values"}


def fill_answers(q, lang):
    for i, o in enumerate(q.options):
        a = o.action
        if q.key == "party" and i < 4:
            o.answer = t("answer.party_" + ("solo", "two", "group", "children")[i], lang)
        elif q.key == "party_size":
            o.answer = t("answer.party_count", lang, n=a.value)
        elif q.key == "youngest":
            # 英語のラベルは年齢の範囲で、"is" のあとに続けられる形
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
        label = (
            label.replace("Preschool children", "preschool age")
            .replace("Grades", "in grades")
            .replace("Children", "aged")
        )
    return label


def date_label(d, lang):
    if lang == "en":
        return f"{('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')[d.weekday()]}, {('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')[d.month - 1]} {d.day}"
    return f"{d.month}月{d.day}日（{weekday_ja(d)}）"


def safety_prefix(user_text, now, data, lang="ja", *, solo_time=False, answer=""):
    """初回の注意の一文を知識から引く。回答にすでに入っていれば空。"""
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


@dataclass
class _Say:
    """utterance の各段が共有する入力と、積み上げていく受け止めの文。"""

    p: Any
    before: Any
    now: Any
    weather: Any
    data: Any
    lang: str
    action: Any
    hints: Any
    question_text: str | None
    user_text: str
    ack: str = ""
    prefix: str = ""
    touch: str = ""
    value_ack: str = ""
    choice: Any = None
    named: list = field(default_factory=list)
    closed_origin: bool = False
    stay_answer: Any = False
    children_added: bool = False
    kid_remark: bool = False

    def __post_init__(self) -> None:
        self.st, self.c, self.old = self.p.plan_state, self.p.plan_state.conditions, self.before.conditions
        self.index = len(KEYS.intersection(self.before.asked)) % 3
        self.values: list[str] = []
        self.date_changed = self.c.visit_date != self.old.visit_date and self.c.visit_date.value is not None


def _add_time_values(u: _Say, stay_answer: object) -> None:
    """出発・終わりの時刻の受け止めを values に足し、範囲は 1 つの語にまとめる。"""
    c, data, lang, now, old, st, values, weather = u.c, u.data, u.lang, u.now, u.old, u.st, u.values, u.weather
    for key in () if stay_answer else ("start_time", "end_time"):
        v, prev = getattr(c, key), getattr(old, key)
        if v != prev and v.value is not None:
            value = clock_label(v.value, lang)
            if key == "end_time" and c.visit_date.value:
                ctx = PlanContext.build(data, st, now, weather)
                if v.value == ctx.sun.sunset:
                    value = "sunset" if lang == "en" else "日の入りごろ"
            values.append(
                ("until " if key == "end_time" else "from ") + value
                if lang == "en"
                else value + ("まで" if key == "end_time" else "から")
            )
    if len(values) >= 2 and values[-2].endswith("から") and values[-1].endswith("まで"):
        values[-2:] = [values[-2] + values[-1]]  # 範囲は 1 つの語で（「10時から15時まで」）
    elif len(values) >= 2 and values[-2].startswith("from ") and values[-1].startswith("until "):
        values[-2:] = [values[-2] + " to " + values[-1].removeprefix("until ")]


def _add_party_values(u: _Say, values: list[str]) -> tuple[list[str], bool, bool]:
    """人数・年齢・同行者の受け止めを values に足す。values と、子どもの同行を言ったか・希望で受けたかを返す。"""
    before, c, lang, old, st, user_text = u.before, u.c, u.lang, u.old, u.st, u.user_text
    if c.has_75plus != old.has_75plus and c.has_75plus.value:
        values.append("someone aged 75 or over" if lang == "en" else "75歳以上の方も一緒")
    friends = re.search(r"(?:ともだち|友だち|友達|友人)\s*(\d+)(?:人|にん)", user_text)
    if friends and c.party_size != old.party_size:
        values.append(f"お友だち{friends[1]}人とあなたの{c.party_size.value}人")
    children_added = "party_children" in st.asked and "party_children" not in before.asked
    # 「雨でも子どもが飽きないとこ」は希望の一文で受けるので、「お子さんも一緒」を重ねない
    kid_remark = bool({"kids", "lunch"} & set(remarks(user_text or "")))
    if children_added and not kid_remark:
        values.append("coming with children" if lang == "en" else "お子さんも一緒")
    if c.party_size != old.party_size and not (friends and lang != "en"):
        values.append(
            (
                ("just you" if c.party_size.value == 1 else f"{c.party_size.value} adults")
                if lang == "en"
                else ("ひとり" if c.party_size.value == 1 else f"大人{c.party_size.value}人")
            )
            if c.youngest.value == "none"
            else (
                f"{c.party_size.value} of you including the children"
                if lang == "en"
                else f"お子さんも入れて{c.party_size.value}人"
            )
        )
    if c.youngest != old.youngest and c.youngest.value != "none" and c.youngest.status == "confirmed":
        values.append(
            t("answer.youngest", lang, label=youngest_label(c.youngest.value, lang))
            .removesuffix("です")
            .replace("の子ども", "")
        )
    if any("お子さんも入れて" in v or "including the children" in v for v in values):
        # 「お子さんも入れて4人」で子どもの同行は言えているので重ねない
        values = [v for v in values if v not in ("お子さんも一緒", "coming with children")]
    return values, children_added, kid_remark


def _values_ack(u: _Say, values: list[str], children_added: bool, kid_remark: bool) -> str:
    """受け止める値から、基本の一文を決める（札の答えには、その答えの文に置き換える）。"""
    action, c, index, lang, old = u.action, u.c, u.index, u.lang, u.old
    ack = t(f"intake.ack{index}", lang, value=(", " if lang == "en" else "、").join(values)) if values else ""
    if children_added and len(values) == 1 and not kid_remark:
        ack = "Coming with children, then." if lang == "en" else "お子さんも一緒ですね。"
    if c.effort != old.effort and c.effort.status == "confirmed" and c.effort.value == "easy":
        ack = "Easy walking, then." if lang == "en" else "ゆっくり歩ける程度ですね。"
    if len(values) == 1 and c.has_car != old.has_car:
        ack = t(f"intake.car_{'yes' if c.has_car.value else 'no'}{index}", lang)
    situational_ack = (
        _SITUATIONAL_ACK.get((action.key, str(action.value))) if action and action.kind == "set_condition" else None
    )
    if situational_ack:
        # 状況の問いへの答えには、その答えの受け答えを返す
        ack = situational_ack[1 if lang == "en" else 0]
    if action and action.kind == "skip_question":
        ack = t(f"intake.skip{index}", lang)
    return ack


def _say_values(u: _Say) -> None:
    """受け止める値（日付・時刻・人数・年齢・車・出発地・体力）を集め、基本の一文を決める。"""
    (
        ack,
        action,
        before,
        c,
        children_added,
        data,
        date_changed,
        index,
        kid_remark,
        lang,
        now,
        old,
        st,
        stay_answer,
        user_text,
        values,
        weather,
    ) = (
        u.ack,
        u.action,
        u.before,
        u.c,
        u.children_added,
        u.data,
        u.date_changed,
        u.index,
        u.kid_remark,
        u.lang,
        u.now,
        u.old,
        u.st,
        u.stay_answer,
        u.user_text,
        u.values,
        u.weather,
    )
    if date_changed:
        values.append(date_label(c.visit_date.value, lang))
    stay_answer = action and ((action.chip_id or "").startswith("stay:") or action.key == "stay")
    _add_time_values(u, stay_answer)
    values, children_added, kid_remark = _add_party_values(u, values)
    if c.has_car != old.has_car:
        values.append(
            ("by car" if c.has_car.value else "without a car")
            if lang == "en"
            else ("車で" if c.has_car.value else "車なし")
        )
    if st.origin != before.origin and st.origin is not None and st.origin.status == "confirmed":
        # 出発地の答えにも受け答えを返す
        values.append(f"from {state_origin_label(st.origin, data, lang)}" if lang == "en" else f"{st.origin.label}から")
    if c.effort != old.effort and c.effort.status == "confirmed":
        values.append(
            ("easy walking" if lang == "en" else "ゆっくり歩ける程度")
            if c.effort.value == "easy"
            else t(f"effort.{c.effort.value}", lang)
        )
    if values and lang == "en":
        values[0] = values[0][:1].upper() + values[0][1:]
    if lang != "en" and values and values[-1] == "車で":
        values[-1] = "車"  # 「車でですね」にしない（あとに続く語があるときは「車で、…」のまま）
    ack = _values_ack(u, values, children_added, kid_remark)
    u.ack = ack
    u.children_added = children_added
    u.kid_remark = kid_remark
    u.stay_answer = stay_answer
    u.values = values


def _say_choice(u: _Say) -> None:
    """札で選んだ体験・価値の受け止め。"""
    ack, before, choice, data, lang, st = u.ack, u.before, u.choice, u.data, u.lang, u.st
    choice = next((h for h in reversed(st.history) if h.kind == "choose"), None)
    if choice and choice.seq > max((h.seq for h in before.history), default=0):
        if choice.target == "omakase":
            ack = t("note.omakase", lang)
        elif choice.target in data.activities:
            ack = t("intake.good_choice", lang, title=data.activities[choice.target].name(lang))
        elif choice.target in data.tag_labels:
            ack = t("note.choice", lang, what=render.tag_label(data, choice.target, lang))
    u.ack = ack
    u.choice = choice


def _say_skip_and_values(u: _Say) -> None:
    """何も受け止めなかったときの「承知しました」と、価値の文の受け止め。"""
    ack, before, closed_origin, data, index, lang, question_text, st, stay_answer, value_ack = (
        u.ack,
        u.before,
        u.closed_origin,
        u.data,
        u.index,
        u.lang,
        u.question_text,
        u.st,
        u.stay_answer,
        u.value_ack,
    )
    closed_origin = is_closed_origin_question(question_text)
    if not ack and not stay_answer and not closed_origin and KEYS.intersection(before.asked):
        ack = t(f"intake.skip{index}", lang)
    # 価値の文で日付・人数などの受け止めを消さない
    value_ack = values_ack(before, st, data, lang)
    if value_ack:
        if question_text:
            question_text = question_text.replace(value_ack, "").lstrip()
        if ack in {t(f"intake.skip{i}", lang) for i in range(3)}:
            ack = ""  # 受け止めのあとに「承知しました。」を重ねない
        ack = value_ack + (" " if lang == "en" and ack else "") + ack
    u.ack = ack
    u.closed_origin = closed_origin
    u.question_text = question_text
    u.value_ack = value_ack


def _mentioned_site_names(u: _Say, named_site_ids: set[str]) -> list[str]:
    """利用者の文に出た場所の名前を、名指しの体験の場所を除いて集める。"""
    before, choice, closed_origin, data, lang, st, user_text = (
        u.before,
        u.choice,
        u.closed_origin,
        u.data,
        u.lang,
        u.st,
        u.user_text,
    )
    # 名指しの体験は「…も入れますね。」で正式名を返すので、その場所の名前は重ねない
    named_sites = [
        site.display_name(lang)
        for site in data.sites.values()
        if site.id not in named_site_ids
        and any(
            name and len(name) >= 2 and name.casefold() in user_text.casefold() for name in (site.name, site.name_en)
        )
    ]
    # かな書きの名指しや英語の別名も、その場所の正式名で受け止める
    chosen = choice.target if choice and choice.seq > max((h.seq for h in before.history), default=0) else None
    # 出発地を言った文の地名（「にかほ市の自宅から」）は、その市の名を持つ体験の名指しではない
    origin_set = (
        (st.origin != before.origin and st.origin is not None)
        or closed_origin
        or stated_origin(user_text, data, lang) is not None
    )
    named_text = (
        re.sub(r"[^、。,.!?]*?から(?:出発|行く)?|\bfrom\s+[^,.!?]+", "", user_text) if origin_set else user_text
    )
    for aid in mentioned_activities(named_text, data):
        if aid == chosen:
            continue  # 札で選んだ体験は「…ですね。」で正式名を返している
        site = data.sites.get(data.activities[aid].first_site) if data.activities[aid].site_ids else None
        if site is not None and site.id not in named_site_ids and site.display_name(lang) not in named_sites:
            named_sites.append(site.display_name(lang))
    return named_sites


def _topic_words(user_text: str, lang: str, kid_remark: bool, values: list[str]) -> list[str]:
    """利用者の文から、受け止める話題の語（紅葉・温泉・子ども・雨）を集める。"""
    topics = []
    wanted = drop_negated(user_text)  # 「温泉は入りたくない」の温泉は、受け止める話題にしない
    for pattern, ja, en in (
        (r"紅葉|autumn leaves|fall colors", "紅葉", "autumn leaves"),
        (r"温泉|hot springs?", "温泉", "hot springs"),
        (r"子ども|子供|子連れ|children|kids?", "お子さんも一緒", "coming with children"),
        (r"雨が心配|worried about rain", "雨が心配なんですね", "you're worried about rain"),
    ):
        if re.search(pattern, wanted, re.I) and not (
            (kid_remark or any("お子さんも入れて" in v or "including the children" in v for v in values))
            and ja == "お子さんも一緒"
        ):
            topic = en if lang == "en" else ja
            if topic.casefold() not in {v.casefold() for v in values}:
                topics.append(topic)
    return topics


def _relabel_children(user_text: str, lang: str, values: list[str], topics: list[str]) -> tuple[list[str], list[str]]:
    """子どもの人数を言ったとき、「子どもと一緒」の語を人数入りの語に置き換える。"""
    child_count = re.search(
        r"子(?:ども|供)([1-9]\d*)人|\b(one|two|three|four|\d+) (?:children|kids?)\b", user_text, re.I
    )
    if child_count:
        count = child_count[1] or child_count[2]
        label = f"with {count} children" if lang == "en" else f"子ども{count}人と一緒"
        values = [
            label if v.casefold() in ("with children", "子どもと一緒", "coming with children", "お子さんも一緒") else v
            for v in values
        ]
        topics = [
            label if v.casefold() in ("with children", "子どもと一緒", "coming with children", "お子さんも一緒") else v
            for v in topics
        ]
    return values, topics


def _say_names_and_topics(u: _Say) -> None:
    """名指しの体験・場所と話題の語を 1 文で受ける。"""
    ack, before, choice, closed_origin, data, kid_remark, lang, named, st, user_text, value_ack, values = (
        u.ack,
        u.before,
        u.choice,
        u.closed_origin,
        u.data,
        u.kid_remark,
        u.lang,
        u.named,
        u.st,
        u.user_text,
        u.value_ack,
        u.values,
    )
    named = [
        h.target for h in st.history if h.kind == "named" and h.seq > max((x.seq for x in before.history), default=0)
    ]
    named_site_ids = {sid for aid in named if aid in data.activities for sid in data.activities[aid].site_ids}
    if choice and choice.seq > max((h.seq for h in before.history), default=0) and choice.target in data.activities:
        named_site_ids.update(data.activities[choice.target].site_ids)
    if user_text:
        named_sites = _mentioned_site_names(u, named_site_ids)
        topics = _topic_words(user_text, lang, kid_remark, values)
        values, topics = _relabel_children(user_text, lang, values, topics)
        parts = list(dict.fromkeys([*values, *named_sites, *topics]))
        if parts:
            # 利用者の語を 1 文で受ける（プロフィールの差分から話題を作らない）
            joined = (", " if lang == "en" else "、").join(parts)
            joined = joined[:1].upper() + joined[1:] if lang == "en" else joined
            ack = (
                joined + (" — " if lang == "en" else "、") + value_ack
                if value_ack
                else joined + " — got it."
                if lang == "en"
                else joined.removesuffix("ですね") + "ですね。"
            )
        if re.search(r"温泉|hot springs?", user_text, re.I) and not any(
            re.search(r"温泉|hot springs?", a.name(lang), re.I) for a in data.activities.values()
        ):
            ack += (
                "温泉に入る体験は候補にありません。"
                if lang != "en"
                else " There are no hot spring bathing experiences in the options."
            )
    u.ack = ack
    u.named = named
    u.values = values


def _say_interest_word(u: _Say) -> None:
    """発話の関心語（「温泉」「自然」など）の受け止め。"""
    ack, lang, user_text = u.ack, u.lang, u.user_text
    interest = read_topic(user_text)
    word = {"のぼりたい": "山に登りたい", "登りたい": "山に登りたい"}.get(interest[0], interest[0]) if interest else ""
    if re.search(r"nature", user_text, re.I):
        word = "Nature and quiet places" if re.search(r"quiet", user_text, re.I) else "Nature"
    elif re.search(r"自然", user_text) and re.search(r"静かな場所", user_text):
        word = "自然と静かな場所"
    elif lang == "en" and word:
        word = word.capitalize()
    elif interest and re.search(r"海のほう", user_text):
        word = "海のほう"
    if interest and word.casefold() not in ack.casefold():
        if ack in {t(f"intake.skip{i}", lang) for i in range(3)}:
            ack = ""
        # 英語は受け止め（「— got it.」）を 1 回だけにする（「Nature — got it. Sun, Dec 20, … — got it.」と重ねない）
        ack = (
            word + (("; " if re.search(r"— got it\.\s*$", ack) else " — got it. ") if ack else " — got it.")
            if lang == "en"
            else word + "ですね。"
        ) + ack
    u.ack = ack


def _say_remarks(u: _Say) -> None:
    """名指しの追加・条件つきの相談・安全の一言・圏外・希望の一文。"""
    ack, before, data, lang, named, now, prefix, user_text = (
        u.ack,
        u.before,
        u.data,
        u.lang,
        u.named,
        u.now,
        u.prefix,
        u.user_text,
    )
    for aid in dict.fromkeys(named):
        if aid in data.activities:
            ack += (" " if lang == "en" and ack else "") + t(
                "intake.named_add", lang, title=data.activities[aid].name(lang)
            )
    prefix = ""
    if conditional_consultation(user_text):
        ack = (
            "I can plan a day that works for those conditions."
            if lang == "en"
            else "その条件でも楽しめるように組めます。"
        )
    if (
        user_text
        and not (set(before.asked) - {"voi", "agentq"})
        and re.search(
            r"一人|ひとり|単独|早朝|夕方|夜|熊|クマ|\b(?:alone|solo|early|evening|night|bear)\b", user_text, re.I
        )
    ):
        prefix = safety_prefix(user_text, now, data, lang)
    outside = not (set(before.asked) - {"voi", "agentq"}) and outside_destination(user_text, data)
    if outside:
        prefix = (
            "This app plans day trips in Chokai Quasi-National Park; I'll plan your day there."
            if lang == "en"
            else "このアプリは鳥海国定公園の日帰りプランです。鳥海国定公園で組みますね。"
        )
        ack = ""
    rem_ack = remark_ack(user_text, lang).strip() if user_text and not outside else ""
    if rem_ack:
        # 雨・子ども向け・お昼の希望は、言ったとおりに受け止める
        if ack in {t(f"intake.skip{i}", lang) for i in range(3)}:
            ack = ""
        ack = ack + (" " if lang == "en" and ack else "") + rem_ack
    u.ack = ack
    u.prefix = prefix


def _say_touch(u: _Say) -> None:
    """天気・中心の体験の所要時間の一言。"""
    data, date_changed, lang, now, p, st, touch, weather = (
        u.data,
        u.date_changed,
        u.lang,
        u.now,
        u.p,
        u.st,
        u.touch,
        u.weather,
    )
    touch = ""
    if date_changed and weather and weather.forecast_ok:
        forecast_ctx, res = verify.assemble_day(st, now, weather, data)
        summary = render_assumptions.weather_summary(res, forecast_ctx, lang)
        if summary.available:
            # 先頭の予報ではなく、選んだプランの県と雨モードに合う予報を使う
            match = re.match(r"\s*(晴れ?|くもり|曇り?|雨|雪)", summary.text or "")
            if match:
                category = match[1]
                fc_pop = summary.pop
                category = "晴れ" if category.startswith("晴") else "くもり" if category.startswith("曇") else category
                text = (
                    {"晴れ": "Clear skies", "くもり": "Cloudy skies", "雨": "Rain", "雪": "Snow"}[category]
                    if lang == "en"
                    else category
                )
                # 「くもり時々雨」の「時々雨」まで言う（「くもり」だけだと雨の日版の文と食い違う）。「所により霧」などの長い補足は言わない
                plural = category in ("晴れ", "くもり")
                more = re.match(r"\s*(?:晴れ?|くもり|曇り?)(一時|時々|後)(雨|雪)(?![かで])", summary.text or "")
                if more and category in ("晴れ", "くもり"):
                    word = {"雨": "rain", "雪": "snow"}[more[2]]
                    text = (
                        category + more[1] + more[2]
                        if lang != "en"
                        else (
                            f"{text} turning to {word}"
                            if more[1] == "後"
                            else f"{text} with {'occasional' if more[1] == '時々' else 'brief'} {word}"
                        )
                    )
                    category = more[2]
                pop = (
                    t("intake.pop", lang, pop=fc_pop)
                    if fc_pop is not None and (category in ("雨", "雪") or summary.rainy)
                    else ""
                )
                touch = t("intake.forecast", lang, weather=text, pop=pop)
                if lang == "en" and plural:
                    touch = touch.replace(" is forecast", " are forecast")
    if not touch and st.focus in data.activities and "focus_duration" not in st.asked:
        act = data.activities[st.focus]
        duration = render_reason.duration_label(act, lang)
        if (act.dmin or act.dmax) and duration and p.status != "need_date":
            dur = duration.removeprefix("about ").removeprefix("約")
            touch = t("intake.duration", lang, title=act.name(lang), duration=dur)
            st.asked.append("focus_duration")
    u.touch = touch


def _say_compose(u: _Say) -> None:
    """問いの文を決め、文をつないで p に書く。"""
    ack, c, hints, lang, now, p, prefix, question_text, st, touch = (
        u.ack,
        u.c,
        u.hints,
        u.lang,
        u.now,
        u.p,
        u.prefix,
        u.question_text,
        u.st,
        u.touch,
    )
    key = p.question.key if p.question else "start_time" if p.status == "need_time" else "visit_date"
    question = (
        question_text
        or (t("voi.party", lang) if key == "party" and "voi" in st.asked else None)
        or t(
            "intake.time"
            if key == "start_time"
            else "note.need_date"
            if key == "visit_date"
            else "intake.effort"
            if key == "effort"
            else f"question.{key}",
            lang,
        )
    )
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


def utterance(p, before, now, weather, data, lang="ja", action=None, hints=(), question_text=None, user_text=""):
    """問いを 1 つ作る（変更の注記は入れない）。各段（_say_*）が受け止めの文を作り、最後に問いとつなげて p に書く。"""
    u = _Say(p, before, now, weather, data, lang, action, hints, question_text, user_text)
    for stage in (
        _say_values,
        _say_choice,
        _say_skip_and_values,
        _say_names_and_topics,
        _say_interest_word,
        _say_remarks,
        _say_touch,
        _say_compose,
    ):
        stage(u)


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
    state.asked.append("values")
    opts = []
    text = t("question.values", lang)
    for v in VALUE_IDS:
        label = data.value_labels[v][lang]
        opts.append(
            QuestionOption(
                value_id=v,
                label=label,
                answer=t("values.answer", lang, label=label),
                action=PlanAction(kind="set_condition", key="values", value=v),
            )
        )
    opts.append(
        QuestionOption(
            label=t("values.omakase", lang),
            answer=t("values.omakase_answer", lang),
            action=PlanAction(kind="set_condition", key="values", value="omakase"),
        )
    )
    return Question(kind="values", key="values", max_choices=2, text=text, options=opts)


def premise_line(state, data, lang="ja"):
    """聞かずに置いた条件だけを、現在の値で前提として説明する。"""
    c, items = state.conditions, []
    if state.origin and state.origin.status == "device":
        items.append("setting off from your current location" if lang == "en" else "現在地から出発")
    if "premise:party_count" in state.asked:
        n = c.party_size.value
        qualifier = (
            "車いすを使う方"
            if c.wheelchair.value
            else "75歳以上の方"
            if c.has_75plus.value
            else "子ども"
            if c.youngest.value != "none"
            else ""
        )
        if lang == "en":
            number = {1: "one", 2: "two", 3: "three"}.get(n, str(n))
            who = (
                "a wheelchair user"
                if c.wheelchair.value
                else "someone aged 75 or over"
                if c.has_75plus.value
                else "children"
                if c.youngest.value != "none"
                else ""
            )
            items.append(f"{number} people including {who}" if who else "just you" if n == 1 else f"{number} adults")
        else:
            items.append(f"{qualifier}を含めて{n}人" if qualifier else "ひとり" if n == 1 else f"大人{n}人")
    if "premise:youngest" in state.asked:
        label = youngest_label(c.youngest.value, lang)
        items.append(f"the youngest being {label}" if lang == "en" else f"いちばん下は{label}")
    if "premise:has_car" in state.asked:
        items.append(
            ("traveling by car" if c.has_car.value else "without a car")
            if lang == "en"
            else "車あり"
            if c.has_car.value
            else "車なし"
        )
    if "premise:effort" in state.asked:
        effort = (
            {"easy": "easy walking", "normal": "moderate walking", "hard": "plenty of walking"}[c.effort.value]
            if lang == "en"
            else "歩くのは" + {"easy": "らく", "normal": "ふつう", "hard": "しっかり"}[c.effort.value]
        )
        if (
            c.effort.status == "inferred"
            and c.effort.value == "easy"
            and (c.has_75plus.value or c.youngest.value == "preschool")
        ):
            who = (
                ("someone aged 75 or over" if c.has_75plus.value else "young children")
                if lang == "en"
                else ("75歳以上の方" if c.has_75plus.value else "小さなお子さん")
            )
            effort += f" (to suit {who})" if lang == "en" else f"（{who}に合わせて）"
        items.append(effort)
    if not items:
        return ""
    if lang == "en":
        joined = ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else items[0]
        return f"I planned this for {joined}. If any of that is wrong, you can change it in the conditions below."
    return "・".join(items) + "という前提で組みました。違っていれば下の条件から直せます。"


def first_premise(payload, before, data, lang="ja"):
    """聞き取りが初めて終わった返事に、前提の一文を付ける（スナップショットの保存前に印を付ける）。"""
    st = payload.plan_state
    if (
        payload.status == "ok"
        and ("voi" in st.asked or (st.origin and st.origin.status == "device"))
        and "intake_done" in st.asked
        and "intake_done" not in before.asked
        and "premise_shown" not in st.asked
    ):
        # 言葉で同行者が分かって人数を聞かなかったときは、人数が既定か推した値のままなので前提に出す
        for cond, marker in (
            ("party_size", "premise:party_count"),
            ("has_car", "premise:has_car"),
            ("effort", "premise:effort"),
        ):
            if getattr(st.conditions, cond).status != "confirmed" and marker not in st.asked:
                st.asked.append(marker)  # 聞かずに置いた値（既定・言葉から推した値）はすべて前提として見せる
        if (
            st.conditions.youngest.value != "none"
            and st.conditions.youngest.status != "confirmed"
            and "premise:youngest" not in st.asked
        ):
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


def _party_options(state: PlanState, voi: bool, lang: str) -> list[tuple[PlanAction, str]]:
    """同行者の問いの選択肢を組む（聞き取りの途中は、子ども・年配・車いすの札に差し替える）。"""
    # 子どもの同行は人数・年齢を確定しない
    party_options = []
    for size, label_key, adults_only in (
        (1, "solo", True),
        (2, "two", True),
        (3, "group", True),
        (None, "children", False),
    ):
        items = (
            [{"key": "party_size", "value": size}] if size is not None else [{"key": "party_children", "value": True}]
        )
        if adults_only:
            items.append({"key": "youngest", "value": "none"})
        party_options.append((PlanAction(kind="set_conditions", items=items), t(f"question.party_{label_key}", lang)))
    if voi:
        party_options[3] = (party_options[3][0], t("voi.children", lang))
        for key in ("older", "wheelchair"):
            items = [
                {"key": "has_75plus" if key == "older" else "wheelchair", "value": True},
                {"key": "youngest", "value": "none"},
            ]
            party_options.append((PlanAction(kind="set_conditions", items=items), t("voi." + key, lang)))
    return party_options


def _top_interest_tags(res: AssembleResult | None, ctx: PlanContext) -> list[str]:
    """計画の地域にある体験の関心タグを、多い順に 4 つ選ぶ。"""
    counts = Counter(
        tag
        for a in ctx.data.activities.values()
        if res is None or res.plan is None or ctx.data.site_of(a).area == res.plan.area
        for tag in (a.primary_tag, a.secondary_tag)
        if tag is not None
    )
    tags = sorted(counts, key=lambda tag: (-counts[tag], tag))[:4]
    return tags


def _key_question(state: PlanState, key: str, options: list[tuple[Any, str]], voi: bool, lang: str) -> Question:
    """選んだ条件の問い（本文・選択肢・飛ばす札）を組む。"""
    q = Question(
        key=key,
        text=t(f"question.{key}", lang),
        options=[
            QuestionOption(
                label=label,
                action=(
                    value if isinstance(value, PlanAction) else PlanAction(kind="set_condition", key=key, value=value)
                ),
            )
            for value, label in options
        ],
    )
    from app.usecases.planning.write.intake_cards import fill_answers

    fill_answers(q, lang)
    if voi and key == "party":
        q.text = t("voi.party", lang)
        for option, name in zip(q.options[4:], ("older", "wheelchair")):
            option.answer = t("voi.answer_" + name, lang)
    if state.intake and key in ("effort", "interest"):
        q.options.append(
            QuestionOption(
                label=t("intake.skip", lang),
                answer=t("answer.skip", lang),
                skip=True,
                action=PlanAction(kind="skip_question", key=key),
            )
        )
    if state.intake and key == "effort":
        q.text = t("intake.effort", lang)
    return q


def _lunch_question(res: AssembleResult, ctx: PlanContext, lang: str) -> Question | None:
    """昼食の場所が 2 か所以上あるとき、どのあたりで食べるかを聞く問いを組む。"""
    row = next((x for x in build_slots(res, ctx, lang) if x.lunch), None)
    options = row.lunch.options if row else []
    if len({o.spot_name for o in options if o.spot_name}) >= 2:
        return Question(
            kind="lunch",
            key="lunch",
            text="Where would you like to have lunch?" if lang == "en" else "お昼はどのあたりがいいですか？",
            options=[
                QuestionOption(
                    label=o.label + (f" ({o.spot_name})" if lang == "en" else f"（{o.spot_name}）")
                    if o.spot_name
                    else o.label,
                    action=PlanAction(kind="set_condition", key="lunch_position", value=o.position),
                )
                for o in options
            ],
        )
    return None


def question(state: PlanState, res: AssembleResult | None, ctx: PlanContext, lang: str = "ja") -> Question | None:
    """まだ聞いていない条件を 1 つ選んで問いにする（聞いたキーは asked に残す）。"""
    c = state.conditions
    mountain = state.interests.get("mountain")
    voi = state.intake and "voi" in state.asked
    party_options = _party_options(state, voi, lang)
    agentq = voi and "agentq" in state.asked
    if voi and not agentq and c.effort.status == "inferred" and c.effort.value == "easy":
        if has_weak_member(state):
            for marker in ("effort", "premise:effort", "skip:effort:weakest_member"):
                if marker not in state.asked:
                    state.asked.append(marker)
    candidates = [
        ("party", c.party_size.status == "default" and c.youngest.status == "default", party_options),
        (
            "youngest",
            c.youngest.status == "inferred"
            or (
                c.youngest.status == "default"
                and (c.party_size.status == "confirmed" or "party_children" in state.asked)
                and "party" in state.asked
                and (not state.intake or "party_children" in state.asked)
            ),
            [
                (v, t(f"youngest.{v}", lang))
                for v in ("preschool", "elementary_low", "elementary_high", "junior_high_plus")
            ],
        ),
        (
            "party_size",
            "party_children" in state.asked and c.youngest.status == "confirmed" and c.party_size.status == "default",
            [(n, t("val.people", lang, n=n)) for n in (1, 2, 3, 4, 5)],
        ),
        (
            "has_car",
            c.has_car.status == "default",
            [(True, t("question.car_yes", lang)), (False, t("question.car_no", lang))],
        ),
        (
            "effort",
            c.effort.status == "default"
            and (state.intake or (mountain is not None and mountain.mean > 0 and not mountain.avoid)),
            [(v, t(f"effort.{v}", lang)) for v in ("easy", "normal", "hard")],
        ),
    ]
    tags = _top_interest_tags(res, ctx)
    candidates.append(
        (
            "interest",
            (not state.intake or "experience" not in state.asked)
            and not any(i.n > 0 or i.mean != 0 or i.avoid for i in state.interests.values()),
            [(tag, tag_label(ctx.data, tag, lang)) for tag in tags],
        )
    )
    for key, needed, options in candidates:
        if agentq and key in ("has_car", "effort", "interest"):
            continue
        if needed and key not in state.asked and options:
            if voi and key in ("has_car", "effort", "interest"):
                ask, reason = voi_probe.matters(state, key, ctx.now, ctx.weather, ctx.data)
                if not ask:
                    state.asked.append(key)
                    if key != "interest":
                        state.asked.append("premise:" + key)
                    state.asked.append(f"skip:{key}:{reason}")
                    continue
            state.asked.append(key)
            return _key_question(state, key, options, voi, lang)
    if not active(state) and res and res.plan and "lunch" not in state.asked:
        return _lunch_question(res, ctx, lang)
    return None


def intake_question(state: PlanState, ctx: PlanContext, lang: str = "ja") -> Question | None:
    """組む前の問い。関心の選択肢は全体験から数える。"""
    if state.intake and "values" not in state.asked:
        from app.usecases.planning.write.intake_cards import values_question

        return values_question(state, ctx.data, lang)
    return question(state, None, ctx, lang)
