"""「別の案」を頼まれたときだけ、探索する方向を一つ選ぶ。"""
import re
import unicodedata
from collections import Counter

from app.schemas.plan import PlanAction, Question, QuestionOption
from app.usecases.planning.preferences import tag_label

REQUEST = re.compile(r'(?:別の|違う|他の|ほかの)(?:案|プラン)|もう\s*(?:1|一)案|\b(?:another plan|different plan|other options)\b', re.I)


def requested(text):
    text = unicodedata.normalize('NFKC', text)
    return bool(REQUEST.search(text)) and not re.search(r'別の日|ほかの日|他の日|\banother day\b', text, re.I)


def direction(text):
    """具体的な方向は選び直さず、そのまま既存操作にする。"""
    if re.search(r'ゆったり|のんびり|ゆっくり|relax|leisure|slower', text, re.I):
        return 'relaxed'
    if re.search(r'体を動か|もっと歩|more active|more exercise', text, re.I):
        return 'active'
    if re.search(r'雨|屋内|rain|indoor', text, re.I):
        return 'rain'
    if re.search(r'おまかせ|surprise me|different combination', text, re.I):
        return 'surprise'
    from app.usecases.planning.edit_parse import _tags
    tags = _tags(text)
    return 'interest:' + tags[0] if tags else None


def question(shown, data, lang):
    en = lang == 'en'
    state = shown.plan_state
    ids = [s.activity_id for s in shown.slots if s.activity_id]
    options = []

    def add(key, ja, english):
        options.append(QuestionOption(label=english if en else ja,
            action=PlanAction(kind='chip', chip_id='direction:' + key)))

    if state.conditions.effort.value != 'easy' and len(ids) > 1 and any(a not in state.pinned.values() for a in ids):
        add('relaxed', 'もっとゆったり', 'More relaxed')
    if state.conditions.effort.value != 'hard':
        add('active', 'もっと体を動かす', 'More active')
    if state.weather_mode != 'rain':
        add('rain', '雨でも楽しめる', 'Enjoyable even in rain')
    counts = Counter(data.activities[a].primary_tag for a in ids if a in data.activities)
    tags = [t for t in data.tag_labels if not (state.interests.get(t) and state.interests[t].avoid)]
    for tag in sorted(tags, key=lambda t: counts[t])[:min(2, 4 - len(options))]:
        label = tag_label(data, tag, lang)
        add('interest:' + tag, label + 'をもっと', 'More ' + label)
    add('surprise', 'おまかせで別の組み合わせ', 'Surprise me with a different combination')
    return Question(key='proposal_direction', kind='condition', max_choices=1,
        text='What kind of plan would you like?' if en else 'どんな案にしましょう？',
        options=options, free_text=True)


def rebuild(shown, key, now, weather, data, lang):
    from app.schemas.plan import Dismissed
    from app.usecases.planning.engine import plan
    from app.usecases.planning.preferences import ActionError
    state = shown.plan_state.model_copy(deep=True)
    ids = list(dict.fromkeys(s.activity_id for s in shown.slots if s.activity_id))
    levels = ['easy', 'normal', 'hard']
    level = levels.index(state.conditions.effort.value)
    en = lang == 'en'
    action = None
    original_dismissed = list(state.dismissed)
    if key in ('relaxed', 'active'):
        target = levels[max(0, level - 1) if key == 'relaxed' else min(2, level + 1)]
        action = PlanAction(kind='set_condition', key='effort', value=target)
        if key == 'relaxed' and len(ids) > 1:
            protected = set(state.pinned.values())
            removable = max((a for a in ids if a not in protected),
                    key=lambda a: (data.activities[a].difficulty, data.activities[a].fitness, ids.index(a)), default=None)
            if removable:
                state.day.keep_only = [a for a in ids if a != removable]
        note = ('I made a more relaxed plan' if en else 'ゆったりめの案を組みました') if key == 'relaxed' else ('I made a more active plan' if en else '体を動かす案を組みました')
    elif key == 'rain':
        action = PlanAction(kind='set_condition', key='weather_mode', value='rain')
        note = 'I made a plan for rain' if en else '雨でも楽しめる案を組みました'
    elif key.startswith('interest:') and key[9:] in data.tag_labels:
        tag = key[9:]
        action = PlanAction(kind='chip', chip_id='more:' + tag)
        label = tag_label(data, tag, lang)
        note = 'I made a plan with more ' + label if en else label + 'を楽しむ案を組みました'
    elif key == 'surprise':
        # この組み直しだけ除外し、嫌いな体験としては保存しない。
        protected = set(state.pinned.values())
        state.dismissed += [Dismissed(id=a, automatic=True) for a in ids if a not in protected and a not in {d.id for d in state.dismissed}]
        note = 'I made a different combination' if en else '別の組み合わせの案を組みました'
    else:
        raise ActionError('Unknown proposal direction')
    result = plan(state, now, weather, action=action, data=data, lang=lang)
    result.plan_state.dismissed = original_dismissed
    if result.status == 'ok':
        result.change_note = note
        result.proposal_note = note[:24]
    return result
