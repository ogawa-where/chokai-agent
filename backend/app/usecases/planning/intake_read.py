"""Offline intake answers. Unknown clauses and factual questions stay with the agent."""
import re
import unicodedata

TOPICS = r"紅葉|滝|海|温泉|景色|写真|夕日|山|歩きたい|のんびり|動物|子どもが楽しめる|autumn leaves|foliage|waterfalls?|sea|ocean|hot springs?|scenery|photos?|photography|sunset|mountains?|walking|relax|animals?|kids like"


def topic(text):
    from app.usecases.pending_reply import question
    return None if question(text) else re.search(TOPICS, text, re.I)


def observe(state, text):
    """A stated interest answers the purpose question without inventing a value."""
    from app.usecases.planning.intake import active
    from app.usecases.plan_day import mask_place_names
    if active(state) and '日帰り' not in text and topic(mask_place_names(text)) and 'values' not in state.asked:
        state.asked.append('values')
    if active(state) and topic(text):
        from app.usecases.plan_day import _INTEREST_WORDS
        from app.usecases.planning.preferences import observe as interest_observe
        for tag, patterns in _INTEREST_WORDS.items():
            if any(re.search(pattern, text, re.I) for pattern in patterns):
                interest_observe(state, tag, 1, 1, status='inferred')
                state.interests[tag].evidence = topic(text)[0]


def fully_read(text, today, data, lang):
    from app.usecases import plan_day as p
    from app.usecases.pending_reply import question
    from app.usecases.planning.origin import stated_origin, resolve_place
    if question(text) or len(text) > 120 or re.fullmatch(r'\s*\d+\s*', text):
        return False
    t = unicodedata.normalize('NFKC', text).lower()
    if not (topic(t) or stated_origin(text, data, lang) or p.car_mention(t) or p.safety_mentions(t) or p.resolve_date(None, t, today) or p.parse_time_text(t, p.sun_times(today)) or re.search(r'人|にん|ふたり|二人|さい|歳|小[1-6]|\b(?:people|adults?|kids?|children|of us|easy|normal|active)\b', t)):
        return False
    # Remove whole recognized clauses first; never accept an arbitrary suffix.
    for part in re.split(r'[、。,;！!]', t):
        part = part.strip()
        if not part:
            continue
        if resolve_place(part, data, lang) or stated_origin(part, data, lang):
            continue
        if p.resolve_date(None, part, today):
            # Date reader locates dates in prose: check the remainder as well.
            part = re.sub(r'(?:来週の?|今週の?)?[月火水木金土日]曜(?:日)?|明後日|明日|今日|tomorrow|today|(?:next )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|\d{4}-\d{2}-\d{2}|\d{1,2}月\d{1,2}日', '', part)
        part = re.sub(TOPICS, '', part, flags=re.I)
        part = re.sub(r'\d{1,2}(?::\d{2}|時(?:半|\d+分)?|さい|歳|才|人|にん)|小[1-6]|\d+', '', part)
        part = re.sub(r'子ども|子供|大人|上が|下が|父が|母が|私の|ともだち|友だち|友達|一人|ひとり|ふたり|二人|車なし|車|レンタカー|体力|らく|普通|ふつう|しっかり|昼過ぎ|昼すぎ|ひる|昼|未定|わからない|わかんない|たぶん|くらい|ぐらい|ごろ|頃|には|までに|まで|から|帰りたい|帰る|戻る|着けば|着きそう|着く|になりそう|スタート|です|ます|とか|で|も|と|を|が|は|に|の|たい|撮りたい|とりたい|見たい|入れたい|歩け|楽しめる', '', part)
        part = re.sub(r"\b(?:adults?|kids?|children|people|of us|actually|make|end|finish|are|and|we|i|have|a|car|yes|no|with|my|by|from|start|at|around|until|to|back|arrive|noon|am|pm|easy|normal|active|want|see|take|add|include|it|the|please)\b", '', part)
        if part.strip(' .:—-'):
            return False
    return True


async def read_pending(turn, settings):
    from app.usecases import plan_day as p
    from app.usecases.planning.intake import active, utterance
    from app.usecases.pending_reply import clarification_payload, with_pending_card
    shown = turn.plan_payload
    if not shown or not shown.status.startswith('need_') or not active(shown.plan_state):
        return None
    now = turn.now or p.datetime.now(p.JST)
    data = p.get_planning_data(settings)
    text = turn.user_text
    unknown_time = bool(re.search(r'(?:(?:時|着く|時間).*(?:わからない|わかんない|未定)|(?:arrival|time).*(?:unknown|not sure)|don.t know.*(?:arrive|time))', text, re.I))
    lunch = bool(re.fullmatch(r'(?:お昼いらない|昼は弁当持ってく|お昼は持っていく|ok and lunch somewhere kids like)', text, re.I))
    readable = fully_read(text, now.date(), data, turn.lang)
    edit = bool(re.search(r'戻して|ちがう|swap .*shorter|finish earlier', text, re.I))
    if not (readable or unknown_time or lunch):
        if edit:
            payload = clarification_payload(shown, text, turn.lang, kind='choose')
            ack = 'You can change that once the plan is ready. ' if turn.lang == 'en' else 'プランができてから直せます。'
            body = payload.question.text.removeprefix(payload.question.lead)
            payload.question.lead, payload.question.text = ack, ack + body
            turn.payloads.append(payload)
            return payload
        return None
    before = turn.current_state()
    state = before.model_copy(deep=True)
    auto = False
    if shown.question and shown.question.key == 'values' and not topic(text):
        if 'values_pass:1' in state.asked:
            state.asked.append('values')
            state.asked.append('values_auto')
            auto = True
        else:
            state.asked.append('values_pass:1')
    if unknown_time:
        state.prompted_time = True
        state.asked = list(dict.fromkeys([*state.asked, 'start_time', 'stay']))
    if lunch:
        state.day.lunch_packed = turn.lang != 'en'
        if turn.lang == 'en':
            state.learned['lunch_children'] = True
    turn.plan_state = state
    # current_state prefers the supplied payload, so carry the updated copy there.
    saved = turn.plan_payload
    turn.plan_payload = shown.model_copy(update={'plan_state': state})
    turn.intake_reading = True
    try:
        args = p.PlanDayArgs()
        effort = re.fullmatch(r"(easy|normal|active)(?: walking)?(?:,? please)?[.!]*", text.strip(), re.I)
        if effort:
            args.effort = p.EffortArg(value={'active':'hard', 'normal':'normal', 'easy':'easy'}[effort[1].lower()], evidence=text)
        payload = await p.run_plan_day(args, turn, settings)
    finally:
        turn.intake_reading = False
        turn.plan_payload = saved
    ack = ''
    if auto:
        ack = "I'll choose how to spend the day. " if turn.lang == 'en' else '過ごし方はおまかせで進めますね。'
    if unknown_time:
        ack += "I'll leave the arrival time undecided for now. " if turn.lang == 'en' else '到着時刻は未定で進めますね。'
    if lunch:
        ack += ('Lunch suitable for children — got it. ' if turn.lang == 'en' else 'お昼は持っていく、ですね。' if '持' in text else 'お昼は不要ですね。')
    if ack and payload.question:
        from app.usecases.i18n import t
        for stale in {t('intake.help.omakase', turn.lang), t('intake.help.choose', turn.lang)}:
            payload.question.lead = payload.question.lead.replace(stale, '')
            payload.question.text = payload.question.text.replace(stale, '', 1)
    if ack:
        if payload.question:
            payload.question.text = ack + payload.question.text
            payload.question.lead = ack + payload.question.lead
        else:
            payload.notes.insert(0, ack.strip())
    return payload
