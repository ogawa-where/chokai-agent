"""Strict, pure stay answers. Full matches keep dates, places and questions out."""
import re
import unicodedata
from dataclasses import dataclass

from app.schemas.plan import PlanAction, Question, QuestionOption
from app.usecases.planning.context import DAY_START, PlanContext
from app.usecases.planning.intake import clock


@dataclass(frozen=True)
class StayParse:
    chip_id: str
    start: int | None = None
    end: int | None = None


def parse_stay(text: str, lang: str = 'ja', today: bool = False) -> StayParse | None:
    text = unicodedata.normalize('NFKC', text).strip().lower().rstrip('。.!')
    text = re.sub(r'(?:でお願いします|お願いします|くらい|ぐらい|ほど|です|please)$', '', text).strip()
    start = None
    m = re.match(r'^(\d{1,2})時(?:(\d{1,2})分)?から', text)
    if m:
        h, minute = int(m[1]), int(m[2] or 0)
        if h > 23 or minute > 59:
            return None
        start, text = h*60+minute, text[m.end():]
    # 今日の「夕方まで」は従来どおり17時。ほかの日だけ開始時刻の札にする。
    if not today:
        english = re.fullmatch(r'from (9|1[0-5])(?: (am|pm))?', text)
        if english and start is None:
            hour = int(english[1])
            if (english[2] == 'am' and hour >= 12) or (english[2] == 'pm' and hour < 12):
                return None
            return StayParse(f'stay:from{hour*60}')
        if start is not None and 540 <= start <= 900 and start % 60 == 0 and text in ('', '日の入りまで', '夕方まで'):
            return StayParse(f'stay:from{start}')
    aliases = {'半日':'240', 'half a day':'240', '午前だけ':'am', '午前中':'am', 'morning only':'am',
               '午後だけ':'pm', '午後から':'pm', 'afternoon':'pm', 'afternoon only':'pm',
               '日の入りまで':'full', 'until sunset':'full', '一日':'full', '1日中':'full',
               '一日中':'full', 'all day':'full', '夕方まで':'evening', 'until evening':'evening'}
    choice = aliases.get(text)
    if choice == 'evening':
        return StayParse('stay:full', start, 1020)
    if not choice:
        m = re.fullmatch(r'(\d+(?:\.5)?)\s*(?:時間|hours?|hrs?)(半)?', text)
        if not m:
            return None
        minutes = int(float(m[1])*60) + (30 if m[2] else 0)
        if not 0 < minutes <= 1440:
            return None
        choice = str(minutes)
    return StayParse('stay:'+choice, start, start+int(choice) if start is not None and choice.isdigit() else None)


def _kept_start(st, ctx):
    """すでに言われた開始時刻（13時）。滞在の長さの答えはここから数える（計画71 R7）。"""
    c = st.conditions.start_time
    if c.status != 'confirmed' or c.value is None:
        return None
    return max(c.value, ctx.earliest or 0)


def stay_question(st, ctx, lang='ja'):
    today = ctx.day == ctx.now.date()
    plain = 'How long would you like to stay?' if lang == 'en' else 'どのくらい過ごしますか？'
    if today and _kept_start(st, ctx) is None:
        text = (f"I'll plan it starting now (around {clock(ctx.earliest or DAY_START, lang)}). How long would you like to stay?" if lang == 'en' else
                f'今から（{clock(ctx.earliest or DAY_START, lang)}ごろ）出発で組みます。どのくらい過ごしますか？')
    else:
        text = plain  # 開始時刻が決まっているときに「今から」と言わない
    options = [('180','2〜3時間','2–3 hours'),('240','半日（4時間ほど）','Half a day (about 4 hours)'),('full','日の入りまで','Until sunset')] if today else [
        ('full','一日（9時〜日の入り）','All day (9 am to sunset)'),('from600','10時から（日の入りまで）','From 10 am (to sunset)'),('am','午前だけ（9時〜13時）','Morning only (9 am to 1 pm)'),('pm','午後だけ（13時〜日の入り）','Afternoon only (1 pm to sunset)')]
    options.append(('custom','時間で決める','Choose times'))
    return Question(key='stay', text=text, options=[QuestionOption(label=en if lang=='en' else ja, answer=en if lang=='en' else ja, action=PlanAction(kind='chip',chip_id='stay:'+v)) for v,ja,en in options])


def apply_stay(st, choice, now, data, weather, lang, parsed=None):
    from_start = int(choice[4:]) if re.fullmatch(r'from[0-9]+', choice) else None
    if from_start is not None and not 540 <= from_start <= 900:
        from_start = None
    if from_start is None and choice not in ('custom', 'full', 'am', 'pm') and not (choice.isdigit() and 0 < int(choice) <= 1440):
        from app.usecases.planning.preferences import ActionError
        raise ActionError('Invalid stay length' if lang=='en' else '滞在時間が読み取れません')
    if choice == 'custom':
        st.asked = list(dict.fromkeys([*st.asked, 'stay_custom']))
        st.prompted_time = False
        from app.usecases.planning.preferences import _push_history
        _push_history(st, 'stay', 'custom', None, None)
        return ''
    ctx = PlanContext.build(data, st, now, weather)
    start = (ctx.earliest or DAY_START) if ctx.day == now.date() else (780 if choice=='pm' else DAY_START)
    kept = _kept_start(st, ctx)
    if kept is not None:
        start = max(kept, 780) if choice == 'pm' else kept
    if from_start is not None:
        start = from_start
    if parsed and parsed.start is not None:
        start = parsed.start
    end = None
    if choice.isdigit():
        end = start + int(choice)
    elif choice == 'am':
        end = 780
    if parsed and parsed.end is not None:
        end = parsed.end
    capped = end is not None and end > ctx.day_end
    if end is not None:
        end = min(end, ctx.day_end)
    for key, value in [('start_time',start),('end_time',end)]:
        cond = getattr(st.conditions,key)
        cond.value, cond.status = value, 'confirmed'
    st.asked = list(dict.fromkeys([*st.asked,'start_time','stay']))
    st.prompted_time = True
    from app.usecases.planning.preferences import _push_history
    _push_history(st, 'stay', 'text' if parsed and from_start is None else choice, 'capped' if capped else None, None)
    if capped:
        return f"I've kept it until sunset ({clock(ctx.day_end,lang)})." if lang=='en' else f'日の入り（{clock(ctx.day_end,lang)}）までにしました。'
    if from_start is not None:
        if lang == 'en':
            hour, minute = divmod(start, 60)
            time = f'{hour if hour <= 12 else hour-12}' + (f':{minute:02d}' if minute else '')
            return f'From {time} {"am" if hour < 12 else "pm"}, then.'
        return f'{clock(start,lang)}からですね。'
    if choice.isdigit():
        hours = int(choice)/60
        duration = f'{hours:g} hours' if lang=='en' else f'{hours:g}時間'
        return f'From {clock(start,lang)} for {duration}.' if lang=='en' else f'{clock(start,lang)}から{duration}ですね。'
    if choice == 'full' and ctx.day == now.date():
        return 'Until sunset, then.' if lang=='en' else '日の入りまでですね。'
    labels = {'full':('一日ですね。','All day, then.'),'am':('午前だけですね。','Morning only, then.'),'pm':('午後だけですね。','Afternoon only, then.')}
    return labels[choice][lang=='en']
