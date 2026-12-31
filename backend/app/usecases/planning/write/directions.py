"""「別の案」を頼まれたときだけ、探索する方向を一つ選ぶ。"""

import re
import unicodedata
from collections import Counter

from app.schemas.plan import PlanAction, Question, QuestionOption
from app.usecases.planning.core.plan_context import tag_label
from app.usecases.planning.read.edit_parse import mentioned_tags

REQUEST = re.compile(
    r"(?:別の|違う|他の|ほかの)(?:案|プラン)|もう\s*(?:1|一)案|\b(?:another plan|different plan|other options)\b", re.I
)


def requested(text):
    text = unicodedata.normalize("NFKC", text)
    return bool(REQUEST.search(text)) and not re.search(r"別の日|ほかの日|他の日|\banother day\b", text, re.I)


def direction(text):
    """具体的な方向は選び直さず、そのまま既存操作にする。"""
    # 具体的な方向の語を拾う
    if re.search(r"ゆったり|のんびり|ゆっくり|relax|leisure|slower", text, re.I):
        return "relaxed"
    if re.search(r"体を動か|もっと歩|more active|more exercise", text, re.I):
        return "active"
    if re.search(r"雨|屋内|rain|indoor", text, re.I):
        return "rain"
    if re.search(r"おまかせ|surprise me|different combination", text, re.I):
        return "surprise"
    tags = mentioned_tags(text)
    return "interest:" + tags[0] if tags else None


def question(shown, data, lang):
    en = lang == "en"
    state = shown.plan_state
    ids = [s.activity_id for s in shown.slots if s.activity_id]
    options = []

    def add(key, ja, english):
        options.append(
            QuestionOption(label=english if en else ja, action=PlanAction(kind="chip", chip_id="direction:" + key))
        )

    if state.conditions.effort.value != "easy" and len(ids) > 1 and any(a not in state.pinned.values() for a in ids):
        add("relaxed", "もっとゆったり", "More relaxed")
    if state.conditions.effort.value != "hard":
        add("active", "もっと体を動かす", "More active")
    if state.weather_mode != "rain":
        add("rain", "雨でも楽しめる", "Enjoyable even in rain")
    # 今の行程に少ない興味の種類を最大 2 つ足す
    counts = Counter(data.activities[a].primary_tag for a in ids if a in data.activities)
    tags = [t for t in data.tag_labels if not (state.interests.get(t) and state.interests[t].avoid)]
    for tag in sorted(tags, key=lambda t: counts[t])[: min(2, 4 - len(options))]:
        label = tag_label(data, tag, lang)
        add("interest:" + tag, label + "をもっと", "More " + label)
    add("surprise", "おまかせで別の組み合わせ", "Surprise me with a different combination")
    return Question(
        key="proposal_direction",
        kind="condition",
        max_choices=1,
        text="What kind of plan would you like?" if en else "どんな案にしましょう？",
        options=options,
        free_text=True,
    )
