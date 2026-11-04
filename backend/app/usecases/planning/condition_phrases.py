"""自然文の条件を決定的に読む。日付・時刻・安全条件は既存の読み取りを共有する。"""
import re
import unicodedata

# 否定を含む表現は句全体で照合し、さらに後続の打ち消しを除く。
PHRASES = (
    ('effort', 'easy', r"体力[にはが]*自信[がはも]*ない|体力[がは]*ない|自信[がは]*ない|疲れやすい|あまり歩けない|歩くの[はが]苦手|ゆるめ|無理なく|年配なので|膝が悪い|疲れない|\beasy\b|\bnot confident\b|\bcan'?t walk much\b"),
    ('effort', 'hard', r'体力[はが]ある|体力に自信[がは]ある|もっと歩きたい|しっかり歩く|登りたい|\bactive\b|\bi can walk a lot\b'),
    ('effort', 'normal', r'ふつうで|普通に'),
    ('has_car', False, r'車がなくて|車がない|車なし|電車で|バスで|免許がない|公共交通|\bwithout a car\b|\bby train\b'),
    ('has_car', True, r'車で行く|レンタカー|車あり'),
    ('youngest', 'elementary_low', r'小学生|子ども連れ|子供連れ|子どもと一緒'),
    ('youngest', 'preschool', r'幼児|赤ちゃん'),
    ('has_75plus', True, r'祖父母|高齢の親|75歳以上'),
    ('wheelchair', True, r'車いす'),
    ('pets', True, r'ペット'),
    ('party_size', 1, r'ひとり'),
    ('party_size', 2, r'二人|夫婦'),
    ('weather_mode', 'rain', r'雨でも|雨天|屋内で'),
)
NEG_AFTER = re.compile(r'^(?:ではない|じゃない|ではなく|じゃなく|でなく|は不要|はなし|はいない|がいない|はいません|は連れない|なし|抜き|は留守番|は連れていかない)')


def phrase_matches(text):
    text = unicodedata.normalize('NFKC', text).lower().replace('’', "'")
    return [(m, key, value) for key, value, pattern in PHRASES
            for m in re.finditer(pattern, text, re.I)
            if not NEG_AFTER.search(text[m.end():])
            and not re.search(r'\b(?:not|no)\s*$', text[:m.start()])]


def read_conditions(text, today=None):
    from app.usecases import plan_day as p
    from app.usecases.planning.edit_parse import _tags, mentioned_activities
    text = unicodedata.normalize('NFKC', text).lower()
    out = {k: v for k, (v, _) in p.safety_mentions(text).items()}
    car = p.car_mention(text)
    if car:
        out['has_car'] = car[0]
    for m, key, value in sorted(phrase_matches(text), key=lambda x: x[0].start()):
        out[key] = value
    named = p._named_effort(text)
    if named:
        out['effort'] = named
    count = re.search(r'(?<!子ども)(?<!子供)(?<!大人)(?<!\d)(\d+)人', text)
    if count and 1 <= int(count[1]) <= 50:
        out['party_size'] = int(count[1])
    # 体験名のタグは条件として拾わず、従来の名指し操作へ渡す。
    if not mentioned_activities(text, p.get_planning_data()):
        tags = _tags(text)
        if tags:
            out['interest'] = tags[0]
    if today:
        day = p.resolve_date(None, text, today)
        if day:
            out['visit_date'] = day.isoformat()
        times = p.parse_time_text(text, p.sun_times(day or today))
        if times:
            for key, value in zip(('start_time', 'end_time'), times):
                if value is not None:
                    out[key] = value
    return out


def condition_only(text, today=None):
    from app.usecases.planning.edit_parse import mentioned_activities, is_edit_request
    from app.crud.activity_store import get_planning_data
    from app.usecases.plan_day import lunch_request
    if lunch_request(text):
        return False
    remainder = unicodedata.normalize('NFKC', text).lower()
    for m, _, _ in reversed(sorted(phrase_matches(remainder), key=lambda x: x[0].start())):
        remainder = remainder[:m.start()] + remainder[m.end():]
    # 「車なしで」の「なしで」は体験を外す動詞ではない。
    remainder = re.sub(r'車なしで|without a car', '', remainder)
    return bool(read_conditions(text, today)) and not (
        mentioned_activities(text, get_planning_data()) or is_edit_request(remainder))


def apply_conditions(state, text, today, data, lang='ja', *, include_schedule=False):
    from app.schemas.plan import PlanAction
    from app.usecases.planning.preferences import apply_action
    for key, value in read_conditions(text, today).items():
        # 日付・時刻・関心は apply_args の既存の処理に任せる。
        if key == 'interest' or not include_schedule and key in ('visit_date', 'start_time', 'end_time'):
            continue
        current = state.weather_mode if key == 'weather_mode' else getattr(state.conditions, key).value
        if current == value:
            continue
        state = apply_action(state, PlanAction(kind='set_condition', key=key, value=value),
                             today=today, data=data, current_area=None, current_slots={}, lang=lang).state
    return state
