"""表示中の行程についての条件・代案。資料にない設備は断言しない。"""
import re
import unicodedata


def information_reply(text, shown, data, lang):
    if not shown or shown.status != 'ok':
        return None
    en = lang == 'en'
    if re.search(r'ベンチ|休める|休憩.*(?:入れ|足し)|\b(?:bench|sit.*rest|place to rest)\b', text, re.I):
        places = []
        for row in shown.slots:
            if row.lunch and row.lunch.spot_id in data.lunch_spots:
                spot = data.lunch_spots[row.lunch.spot_id]
                places.append(spot.name.get(lang, row.title) + ': ' + spot.food.get(lang, ''))
            elif row.activity_id in data.activities:
                act = data.activities[row.activity_id]
                if act.indoor_outdoor == 'indoor':
                    places.append(act.name(lang))
        if places:
            return (('You can take a break at ' if en else '今の行程では、') + ' / '.join(places[:2])
                    + ('. Bench availability is not recorded in the data.' if en else 'で休憩できます。ベンチの有無は資料に記載がありません。'))
        return ('No resting facility is documented at the current stops. Which stop would you like to replace with an indoor venue?' if en
                else '今の立ち寄り先には休憩設備の記載がありません。どの立ち寄りを屋内施設に替えますか？')
    if re.search(r'お昼|昼食|ごはん|\b(?:lunch|meal)\b', text, re.I) and re.search(r'座って|店で|安い|やすい|子ども.*食べ|\b(?:sit|seated|cheap|children.*eat)\b', text, re.I):
        lunch = next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id in data.lunch_spots), None)
        if lunch:
            spot = data.lunch_spots[lunch.spot_id]
            name = spot.name.get(lang, lunch.name)
            food = spot.food.get(lang, '')
            return (f'Lunch is at {name}: {food}. Seating, prices and child portions are only confirmed where stated in this description.' if en
                    else f'今のお昼は{name}です。資料の食事の記載は「{food}」です。席・値段・子ども向けの食事は、この記載で分かる範囲に限られます。')
        return ('There is no restaurant lunch in this plan. Which lunch venue would you like?' if en
                else '今のプランには店でのお昼が入っていません。お昼の場所はどこにしますか？')
    return None


def proposal_reply(turn, settings=None):
    """代わりを尋ねたときは試し組みを提示し、同意前の行程を保持する。"""
    from app.crud.activity_store import get_planning_data
    from app.usecases.planning.edit_parse import EditContext, resolve_reference, EditSpec
    from app.usecases.planning.edit_ops import PlanEditOp, run_plan_edit
    from app.schemas.plan import Question, QuestionOption, PlanAction
    from app.usecases.planning.edits import activities, title, push_edit
    shown = turn.latest or turn.plan_payload
    if not shown or shown.status != 'ok' or not re.search(r'代わりに(?:何|なに)|\bwhat.*instead\b|\balternative\b', turn.user_text, re.I):
        return None
    data = get_planning_data(settings)
    old = activities(shown)
    ctx = EditContext(shown_ids=list(old), shown_titles={a: s.title for a, s in old.items()}, prev_assistant=turn.prev_assistant, prev_user=turn.prev_user)
    target = resolve_reference('', ctx, data)
    result = shown.model_copy(deep=True)
    en = turn.lang == 'en'
    if not target:
        reply = 'Which stop would you like an alternative to?' if en else 'どの体験の代わりを探しましょうか？'
    else:
        trial_turn = turn.model_copy(deep=True) if hasattr(turn, 'model_copy') else __import__('copy').deepcopy(turn)
        op = PlanEditOp(op='replace' if target in old else 'add', target=target if target in old else None, kind='other')
        candidate = run_plan_edit([op], trial_turn, settings, user_text='替えて' if target in old else '追加して')
        added = set(activities(candidate)) - set(old)
        if candidate.status == 'ok' and added:
            aid = next(iter(added))
            name = title(activities(candidate)[aid], data, turn.lang)
            spec = EditSpec(op='replace' if target in old else 'add', target=target if target in old else aid, with_id=aid if target in old else None)
            reply = (f'{name} fits instead. Shall I use it?' if en else f'代わりなら{name}が今の時間に入ります。替えますか？')
            result.question = Question(kind='edit', key='edit', text='', options=[
                QuestionOption(label='Replace' if en else '替える', action=PlanAction(kind='edit', value=spec.dumps())),
                QuestionOption(label='Keep as is' if en else 'このままで', action=PlanAction(kind='skip_question', key='edit'))])
        else:
            reply = 'No alternative fits the current time and conditions.' if en else '今の時間と条件に入る代わりの体験は見つかりませんでした。'
    result.change_note = reply
    result.first_ok = False
    push_edit(result.plan_state, 'alternative', 'offered', {}, reply)
    return result


_ACCEPT_WORDS = {
    'それで', 'それでいい', 'それでいいです', 'それでお願い', 'それでお願いします', 'それでおねがいします', 'これでいい', 'これでいいです', 'いいね', 'いいよ', 'いいです', '決まり',
    'ok', 'okay', 'はい', 'うん', 'ええ', 'お願い', 'お願いします', 'おねがい', 'おねがいします', 'そうして', 'そうする', 'そうしてください',
    'yes', 'yes please', 'yep', 'yeah', 'sure', 'please', 'do it', 'go ahead', 'sounds good', "that's fine", 'that works', 'perfect', 'fine',
}
_FILLER_HEAD = re.compile(r'^(?:じゃあ|じゃ|では|なら|それなら|あ、|あー|うーん)[、,\s]*')
_FILLERS = re.compile(
    r'^(?:ふーん|ふうん|ふーむ|へえ|へぇ|へー|なるほど(?:ね|です)?|ほう|ほほう|ふむ|そっか|そうか|そうなんだ|そうなんですね|'
    r'hmm+|hm+|oh|ah|i see|interesting|huh)(?=[\s、,。.!！~〜…，．]|$)[\s、,。.!！~〜…，．]*', re.I)


def pure_acceptance(text):
    """発話が受け入れの一言だけ（＋句読点・つなぎ）のとき真。後ろに依頼・質問が続くなら偽。"""
    t = unicodedata.normalize('NFKC', text or '').strip().casefold()
    t = _FILLER_HEAD.sub('', t)
    pieces = [p for p in re.split(r'[\s、,。.!！?？~〜…]+', t) if p]
    if not pieces:
        return False
    # 「yes please」「do it」のような2語の定型は、続けて照合する
    joined = ' '.join(pieces)
    if joined in _ACCEPT_WORDS:
        return True
    return all(p in _ACCEPT_WORDS for p in pieces)


def strip_filler(text):
    """先頭の相づち（ふーん・へえ・なるほど・hmm）を落として、続く問いを読む。続きが無ければ元のまま。"""
    base = (text or '').strip()
    rest = _FILLERS.sub('', base, count=1)
    if rest and rest != base and re.search(r'\w', rest):
        return rest.strip()
    return text


def acceptance_edit_spec(shown, text):
    """直前に案（替える・延ばす・足す）の選択肢が出ていて、受け入れだけを言ったとき、最初の案の操作を返す。"""
    from app.usecases.planning.edit_parse import EditSpec
    q = getattr(shown, 'question', None)
    if not shown or shown.status != 'ok' or not q or q.kind != 'edit' or not pure_acceptance(text):
        return None
    for option in q.options:
        if option.action.kind == 'edit' and option.action.value:
            try:
                return EditSpec.loads(option.action.value)
            except (ValueError, KeyError, TypeError):
                return None
    return None


_SUNSET_WORD = re.compile(r'夕日|夕陽|夕焼け|日の入り|日没|サンセット|\bsunsets?\b', re.I)
_SUNSET_WISH = re.compile(r'見れ|見られ|見たい|見に|眺め|入れ|行きたい|寄り|組み込|足し|追加|ある[？?]?$|\b(?:see|watch|view|catch|add|include|fit|spot|place)\b', re.I)
_SUNSET_TIME_Q = re.compile(r'何時|いつ|時刻|時間は|\b(?:what time|when|how late)\b', re.I)
_SUNSET_VIEW = re.compile(r'夕日|夕陽|夕焼け|日本海|水平線|海を望|海を一望|海に沈', re.I)


def sunset_request(text):
    t = unicodedata.normalize('NFKC', text or '')
    return bool(_SUNSET_WORD.search(t) and _SUNSET_WISH.search(t) and not _SUNSET_TIME_Q.search(t))


def sunset_candidates(data, old):
    """日の入りが見える体験：データの説明・題に夕日・日本海の眺めがあり、海辺（海の近く）にあるもの。"""
    from app.usecases.planning.edit_ops import near_sea
    found = []
    for act in data.activities.values():
        if act.id in old:
            continue
        blob = act.title + ' ' + str(act.raw.get('summary') or '') + ' ' + ' '.join(act.raw.get('aliases') or [])
        if _SUNSET_VIEW.search(blob) and near_sea(act, data):
            found.append(act)
    return found


def sunset_reply(turn, settings=None):
    """夕日を見たい依頼：その日の日の入りに合わせて、日の入りが見える体験を入れる案（延ばす・替える）にする。"""
    from app.crud.activity_store import get_planning_data
    from app.usecases.planning.dates import JST, sun_times
    from app.usecases.planning.edit_parse import EditSpec
    from app.usecases.planning.edits import _prepare, _satisfied, activities, clock, minutes, period, push_edit, title
    from app.usecases.planning.engine import plan
    from app.usecases.planning.context import PlanContext
    from app.schemas.plan import PlanAction, Question, QuestionOption
    from app.schemas.weather import WeatherContext
    from datetime import datetime
    shown = turn.latest or turn.plan_payload
    if not shown or shown.status != 'ok' or not sunset_request(turn.user_text):
        return None
    en = turn.lang == 'en'
    data = get_planning_data(settings)
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    weather = turn.weather or WeatherContext(fetched_at=now)
    old = activities(shown)
    sunset = sun_times(shown.date).sunset
    state = turn.current_state()
    result = shown.model_copy(deep=True)
    result.first_ok = False
    result.addon_offer = None
    options = []
    reply = None
    for act in sunset_candidates(data, old):
        # 日の入りの前後に当たるよう、終わりを延ばして夕方の枠に入れる
        spec = EditSpec(op='add', target=act.id, when='evening')
        trial = _prepare(spec, state, shown, data)
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        trial.day.edit_area = shown.area.id if shown.area else None
        candidate = plan(trial, now, weather, data=data, lang=turn.lang)
        row = activities(candidate).get(act.id) if candidate.status == 'ok' else None
        if row is None or not set(old) <= set(activities(candidate)) or not candidate.return_leg:
            continue
        if not (minutes(row.start) <= sunset <= minutes(row.end) + 15):
            continue
        until = ((minutes(candidate.return_leg.time) + 9) // 10) * 10
        trial.day.evening_until = until
        trial.conditions.end_time.value = until
        verified = plan(trial, now, weather, data=data, lang=turn.lang)
        vrow = activities(verified).get(act.id) if verified.status == 'ok' else None
        if vrow is None or not (minutes(vrow.start) <= sunset <= minutes(vrow.end) + 15) or not set(old) <= set(activities(verified)):
            continue
        accept = EditSpec(op='extend', until=until, target=act.id, when='evening', keep=list(activities(verified)))
        name = title(vrow, data, turn.lang)
        reply = (f'Sunset that day is at {clock(sunset)}. {name} ({vrow.start}–{vrow.end}) lets you see it, but the day would run until {clock(until)}. Extend it?' if en
                 else f'この日の日の入りは{clock(sunset)}です。日の入りに合わせて{name}（{vrow.start}〜{vrow.end}）を入れると、終わりが{clock(until)}ごろになります。延ばしますか？')
        options.append(('Extend' if en else '延ばす', accept))
        break
    if reply is None:
        reply = (f'Sunset that day is at {clock(sunset)}, but no place where you can watch it fits this day and plan (opening hours and travel). The plan stays as it is.' if en
                 else f'この日の日の入りは{clock(sunset)}です。日の入りが見える場所は、今の営業時間や移動の条件では入れられませんでした。プランはそのままです。')
    if options:
        result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[
            QuestionOption(label=label, action=PlanAction(kind='edit', value=spec.dumps())) for label, spec in options
        ] + [QuestionOption(label='Keep as is' if en else 'このままで', action=PlanAction(kind='skip_question', key='edit'))])
    else:
        result.question = None
    result.change_note = reply
    push_edit(result.plan_state, 'sunset', 'offered' if options else 'unchanged', {}, reply)
    return result


_DARK_QUESTION = re.compile(r'日の入り|日没|暗く|暗い|下山|日が暮れ|夕暮れ|ヘッドランプ|\b(?:sunset|dark|dusk|descend|descent|headlamp|head torch|nightfall)\b', re.I)


def sun_note(turn, lang='ja'):
    """日の入り・日没に触れる問いに、その日の日の入りの時刻（コードで計算した値）を答えの材料として渡す。"""
    from datetime import datetime, date as Date
    from app.usecases.planning.dates import JST, sun_times, hm
    text = unicodedata.normalize('NFKC', turn.user_text or '')
    if not _DARK_QUESTION.search(text):
        return None
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    day = None
    m = re.search(r'(\d{1,2})月(\d{1,2})日', text) or re.search(r'\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b', text, re.I)
    if m and len(m.groups()) == 2:
        try:
            day = Date(now.year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            day = None
    if day is None:
        shown = turn.plan_payload
        value = (shown.date if shown is not None else None) or turn.current_state().conditions.visit_date.value
        day = value if isinstance(value, Date) else now.date()
    sun = sun_times(day)
    if lang == 'en':
        return (f'Computed sun times for {day.isoformat()} (Sakata, by the code; use these values, and do not say the sunset time is unavailable): '
                f'sunrise {hm(sun.sunrise)}, sunset {hm(sun.sunset)}, end of civil twilight {hm(sun.dusk)}. Inside the forest and in the mountains it gets dark earlier than this.')
    return (f'【その日の日の入り（コードで計算した値。この値を使い、日の入り時刻を「確認できない」とは言わない）】{day.month}月{day.day}日（酒田）：'
            f'日の出 {hm(sun.sunrise)}、日の入り {hm(sun.sunset)}、市民薄明の終わり {hm(sun.dusk)}。山の中や森の中はこれより早く暗くなります。')
