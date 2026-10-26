"""Strict, pure stay answers. Full matches keep dates, places and questions out."""
from dataclasses import dataclass
import re
import unicodedata
from app.schemas.plan import PlanAction, Question, QuestionOption
from app.usecases.planning.context import PlanContext, DAY_START
from app.usecases.planning.intake import clock


@dataclass(frozen=True)
class StayParse:
    chip_id: str
    start: int | None = None
    end: int | None = None


def parse_stay(text: str, lang: str = 'ja') -> StayParse | None:
    text = unicodedata.normalize('NFKC', text).strip().lower().rstrip('。.!')
    text = re.sub(r'(?:でお願いします|お願いします|くらい|ぐらい|ほど|です|please)$', '', text).strip()
    start = None
    m = re.match(r'^(\d{1,2})時(?:(\d{1,2})分)?から', text)
    if m:
        h, minute = int(m[1]), int(m[2] or 0)
        if h > 23 or minute > 59:
            return None
        start, text = h*60+minute, text[m.end():]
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


def stay_question(st, ctx, lang='ja'):
    today = ctx.day == ctx.now.date()
    text = (f"I'll plan it starting now (around {clock(ctx.earliest or DAY_START, lang)}). How long would you like to stay?" if lang == 'en' else
            f'今から（{clock(ctx.earliest or DAY_START, lang)}ごろ）出発で組みます。どのくらい過ごしますか？') if today else (
            'How long would you like to stay?' if lang == 'en' else 'どのくらい過ごしますか？')
    options = [('180','2〜3時間','2–3 hours'),('240','半日（4時間ほど）','Half a day (about 4 hours)'),('full','日の入りまで','Until sunset')] if today else [
        ('full','一日（9時〜日の入り）','All day (9 am to sunset)'),('am','午前だけ（9時〜13時）','Morning only (9 am to 1 pm)'),('pm','午後だけ（13時〜日の入り）','Afternoon only (1 pm to sunset)')]
    options.append(('custom','時間で決める','Choose times'))
    return Question(key='stay', text=text, options=[QuestionOption(label=en if lang=='en' else ja, answer=en if lang=='en' else ja, action=PlanAction(kind='chip',chip_id='stay:'+v)) for v,ja,en in options])


def apply_stay(st, choice, now, data, weather, lang, parsed=None):
    if choice not in ('custom', 'full', 'am', 'pm') and not (choice.isdigit() and 0 < int(choice) <= 1440):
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
    _push_history(st, 'stay', 'text' if parsed else choice, 'capped' if capped else None, None)
    if capped:
        return f"I've kept it until sunset ({clock(ctx.day_end,lang)})." if lang=='en' else f'日の入り（{clock(ctx.day_end,lang)}）までにしました。'
    if choice.isdigit():
        hours = int(choice)/60
        duration = f'{hours:g} hours' if lang=='en' else f'{hours:g}時間'
        return f'From {clock(start,lang)} for {duration}.' if lang=='en' else f'{clock(start,lang)}から{duration}ですね。'
    if choice == 'full' and ctx.day == now.date():
        return 'Until sunset, then.' if lang=='en' else '日の入りまでですね。'
    labels = {'full':('一日ですね。','All day, then.'),'am':('午前だけですね。','Morning only, then.'),'pm':('午後だけですね。','Afternoon only, then.')}
    return labels[choice][lang=='en']
