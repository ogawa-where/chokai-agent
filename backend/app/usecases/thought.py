"""記録にある材料だけで、短い考えの要約を作る（LLM・入出力なし）。"""
from __future__ import annotations

import hashlib
import json
import re

from app.schemas.plan import PlanPayload, PlanTraceRow
from app.usecases.i18n import t
from app.usecases.planning import edits

_JAPANESE = re.compile(r'[\u3040-\u30ff\u4e00-\u9fff]')
_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def _writer(payload, lang, avoid):
    raw = (str(payload.date), payload.area.id if payload.area else '', [s.activity_id for s in payload.slots]) if payload else ()
    seed = int.from_bytes(hashlib.sha256(json.dumps(raw).encode()).digest()[:4], 'big')
    rows = []

    def add(ja, en):
        choices = en if lang == 'en' else ja
        for offset in range(len(choices)):
            sentence = choices[(seed + offset) % len(choices)]
            if lang == 'en' and _JAPANESE.search(sentence):
                continue
            if not avoid or sentence not in avoid:
                rows.append(sentence)
                return
        # 同じ事実しかない場合にも、直前と同じ文は繰り返さない。
    return rows, add


def _why_ja(why, past=False):
    """理由の節を「〜なので／〜だったので」につなぐ（「予約が必要です」→「予約が必要なので」）。"""
    if why.endswith('です'):
        return why.removesuffix('です') + ('だったので' if past else 'なので')
    return why + 'ので'


def _why_en(why):
    # 文頭の大文字（"Rain is forecast…"）を節の中では小文字に。体験名で始まる理由（"Horse Riding…"）はそのまま
    first = why.split(' ', 1)[0]
    return why[:1].lower() + why[1:] if first in ('Rain', 'There', 'Around', 'Last', 'Walking', 'Whether', 'Since') else why


def _day(p, lang):
    if not p.date:
        return 'the visit' if lang == 'en' else '訪問日'
    d = p.date
    return f'{_MONTHS[d.month-1]} {d.day}' if lang == 'en' else f'{d.month}月{d.day}日'


def _weather(p, lang, add):
    day = _day(p, lang)
    if p.mode == 'rain':
        add([f'{day}は雨の予報だったので、屋内と短い散策を優先しました。', f'雨の予報に合わせ、{day}は屋内と短い散策を軸に組みました。'],
            [f'I prioritized indoor visits and short walks because rain was forecast for {day}.', f'With rain forecast for {day}, I built the day around indoor visits and short walks.'])
    elif p.weather.available:
        add([f'{day}は晴れの予報なので、外を歩く体験も入れました。', f'晴れの予報に合わせ、{day}は外を歩く体験も選びました。'],
            [f'I included outdoor experiences because fair weather was forecast for {day}.', f'With fair weather forecast for {day}, I also chose outdoor experiences.'])
    else:
        add([f'{day}の予報はまだ出ていないので、晴れの前提で組みました。', f'まだ予報がないため、{day}は晴れを前提に考えました。'],
            [f'Without a forecast for {day} yet, I planned on the assumption of fair weather.', f'I assumed fair weather when planning {day}, since no forecast was available yet.'])


def _edit(p, previous, data, lang, add):
    h = p.plan_state.history[-1]
    try:
        detail = json.loads(h.change or '{}')
    except ValueError:
        detail = {}
    status = detail.get('status', h.reason)
    if status == 'applied':
        op = (h.target or '').partition(':')[0]
        intent = {'add': ('体験を入れる', 'include the experience'), 'add_one': ('寄り道を増やす', 'add a stop'), 'remove': ('体験を外す', 'remove the experience'), 'move': ('時間帯を変える', 'change the timing'), 'extend': ('日の終わりを延ばす', 'extend the day'), 'shorten': ('早く帰る', 'finish earlier'), 'replace': ('体験を入れ替える', 'change the experiences'), 'keep': ('希望の体験を残す', 'keep the requested experiences')}.get(op, ('希望に合わせる', 'follow the request'))
        if previous:
            # change_note と同じ文は使わず、差分を目的に続ける。
            before, after = edits.activities(previous), edits.activities(p)
            added = [x for a, x in after.items() if a not in before]
            moved = [x for a, x in after.items() if a in before and x.start != before[a].start]
            removed = [x for a, x in before.items() if a not in after]
            changes = [f'{edits.title(x, data, lang)}を{edits.period(x, lang)}に配置' for x in moved + added]
            changes += [f'{edits.title(x, data, lang)}を行程から除外' for x in removed]
            en_changes = [f'placed {edits.title(x, data, lang)} in the {edits.period(x, lang)}' for x in moved + added]
            en_changes += [f'left {edits.title(x, data, lang)} out of the itinerary' for x in removed]
            if changes:
                ja, en = 'し、'.join(changes), ' and '.join(en_changes)
                add([f'{intent[0]}ため、{ja}しました。', f'{intent[0]}という希望を受けて、{ja}しました。'], [f'To {intent[1]}, I {en}.', f'I {en} to {intent[1]}.'])
        if previous is None or not (changes if previous else []):
            add(['希望を反映するため、行程を組み直しました。', '依頼に合わせて、成立する行程を選び直しました。'], ['I rebuilt the itinerary to accommodate the request.', 'I selected a feasible itinerary in response to the request.'])
        if p.return_leg:
            tm = p.return_leg.time
            add([f'この組み方で帰着は{tm}になりました。', f'帰着は{tm}になる組み方を選びました。'], [f'The resulting return time was {tm}.', f'I arranged a return at {tm}.'])
        if p.status == 'ok' and not p.return_leg:
            add(['この条件で成立する行程を選びました。', '希望を反映できる組み方を残しました。'], ['I selected an itinerary that worked within these conditions.', 'I kept the arrangement that accommodated the request.'])
    elif status == 'offered':
        # 「このままで」は案ではないので数えない。案は「延ばす」案・「◯◯に替える」案の形で言う
        options = [o for o in detail.get('options', []) if o not in ('このままで', 'Keep as is')]
        names = '」と「'.join(options)
        # 実際に残った案の種類だけを言う（試していない案は作らない）。
        if detail.get('reason') == 'already':
            add([(f'すでに行程にある体験だったので、「{names}」の案を試して残しました。' if names else 'すでに行程にある体験でした。'), (f'今の行程にある体験だったため、「{names}」を案にしました。' if names else '今の行程にある体験だと確かめました。')],
                ['I found that the experience was already included and kept the available choices.', 'Since the experience was already in the itinerary, I prepared the available choices.'])
        else:
            add([f'今の条件では入らなかったので、試し組みで成り立った「{names}」の案だけを残しました。', f'そのままでは入らないため、組み直して確かめた「{names}」を案にしました。'],
                ['I tried the request within the current conditions and kept only the feasible alternatives.', 'Since the request did not fit as it stood, I retained the alternatives that worked.'])
        add(['次にどの案にするかを伺う形にしました。', '案を選んでいただけるようにしました。'], ['I then prepared a choice of alternatives.', 'I left the next choice for you to make.'])
    else:
        reason = {'time_window': ('時間', 'the available time'), 'season': ('季節', 'the season'), 'rain': ('雨', 'rain'), 'closed': ('休業・営業時間', 'opening hours'), 'travel': ('移動', 'travel time'), 'not_found': ('体験を特定できないこと', 'the unidentified experience'), 'already': ('すでに含まれていること', 'the experience already being included')}.get(detail.get('reason'), ('今の条件', 'the current conditions'))
        add([f'試しましたが、{reason[0]}の都合で入りませんでした。', f'{reason[0]}の制約があり、試した組み方では入りませんでした。'], [f'I tried, but the request did not fit because of {reason[1]}.', f'I could not fit the request within the constraints of {reason[1]}.'])
        add(['成立する変更は残せませんでした。', '今の行程を保つことにしました。'], ['I could not retain a feasible change.', 'I kept the existing itinerary.'])


def plan_thought(payload: PlanPayload, previous: PlanPayload | None, trace: list[PlanTraceRow], data, lang: str = 'ja', *, avoid: str | None = None, user_text: str | None = None) -> str | None:
    if not trace or payload.suggest_new_conversation:
        return None
    p = payload
    rows, add = _writer(p, lang, avoid)
    if edits.is_edit_turn(p):
        _edit(p, previous, data, lang, add)
    elif p.status == 'ok':
        if p.first_ok or previous is None or previous.status != 'ok':
            from app.usecases.planning.situational import answered_topics
            for why, topic in answered_topics(p.plan_state)[:2]:
                add([f'{_why_ja(why, past=True)}、{topic}を伺いました。'], [f'Since {_why_en(why)}, I asked {topic}.'])
        _weather(p, lang, add)
        from app.usecases.planning.origin import same_point
        if p.return_leg and p.plan_state.destination and not same_point(p.plan_state.destination, p.plan_state.origin):
            label = p.return_leg.label
            add([f'帰りは{label}までにして、終わりの時刻を合わせました。'], [f'I set the return destination to {label} and adjusted the finishing time.'])
        excluded = [edits.title(x, data, lang) for x in p.excluded if 'SEASON' in x.reason.rule_id][:2]
        if excluded:
            names = (', ' if lang == 'en' else 'と').join(excluded)
            add([f'この時期は{names}が季節外なので外しました。', f'{names}は季節が合わないため、候補から外しました。'], [f'I left out {names} because ' + ('they were' if len(excluded) > 1 else 'it was') + ' out of season.', f'Because of the season, I excluded {names}.'])
        focus = next((s for s in p.slots if s.activity_id and s.activity_id == p.plan_state.focus), None)
        values = (' and ' if lang == 'en' else '・').join(t(f'value.wish.{v}', lang) for v in p.plan_state.chosen_values)
        center = edits.title(focus, data, lang) if focus else None
        theme_text = p.theme.text if (p.theme and not focus) else None
        if values and not center:
            add([f'{values}という希望を大事にして組みました。', f'{values}とのことだったので、その希望を軸にしました。'], [f'I planned the day around your wish to {values}.', f'I used your wish to {values} to guide the itinerary.'])
        if center:
            add([f'{values}という希望から、{center}を中心にしました。' if values else f'{center}を中心に組みました。', f'{center}を軸に、希望に合う行程を考えました。'], [f'I built the day around {center}' + (f' to {values}.' if values else '.'), f'I used {center} as the focus of the itinerary.'])
        elif theme_text:
            add([f'テーマは「{theme_text}」です。', f'「{theme_text}」を軸に行程を考えました。'],
                [f'The theme I chose is "{theme_text}".', f'I shaped the itinerary around the theme "{theme_text}".'])
        if p.date:
            from datetime import datetime
            from app.usecases.planning.context import PlanContext
            from app.usecases.planning.dates import JST
            from app.usecases.planning.gates import evening_ok
            ctx = PlanContext.build(data, p.plan_state, datetime.combine(p.date, datetime.min.time(), JST), None)
            evening = next((s for s in p.slots if s.after_sunset and s.activity_id in data.activities
                            and evening_ok(data.activities[s.activity_id], ctx, edits.minutes(s.start), edits.minutes(s.end))), None)
            if evening:
                name = edits.title(evening, data, lang)
                add([f'{name}は夜も営業しているので夕方に回しました。', f'夕方にも営業している{name}を、遅い時間に配置しました。'],
                    [f'I placed {name} later because its opening hours covered the evening visit.', f'Since its opening hours allowed it, I scheduled {name} in the evening.'])
        lunch = next((s.lunch for s in p.slots if s.lunch), None)
        if lunch and (lunch.packed or lunch.name):
            name = lunch.name
            add(['お昼は持参の前提にしました。', '昼食を持参する形で組みました。'] if lunch.packed else [f'お昼は{name}にしました。', f'昼食には{name}を選びました。'], ['I planned for a packed lunch.', 'I assumed you would bring lunch.'] if lunch.packed else [f'I chose {name} for lunch.', f'For lunch, I selected {name}.'])
        if p.departure and p.departure.travel_minutes is not None:
            d = p.departure
            car = '車で' if p.plan_state.conditions.has_car.value else ''
            add([f'{d.label}からの移動は{car}約{d.travel_minutes}分と見込みました。', f'{d.label}からの移動を{car}約{d.travel_minutes}分として組みました。'], [f'I allowed about {d.travel_minutes} minutes from {d.label}' + (' by car.' if car else '.'), f'I planned around a journey of about {d.travel_minutes} minutes from {d.label}' + (' by car.' if car else '.')])
        if len(rows) < 2:
            names = (', ' if lang == 'en' else 'と').join(edits.title(s, data, lang) for s in p.slots if s.activity_id)
            if names:
                add([f'体験には{names}を選びました。', f'{names}を行程に入れました。'], [f'I selected {names} for the itinerary.', f'I included {names} in the day.'])
        if len(rows) < 2:
            add(['指定された条件で行程を組みました。', 'いただいた条件に沿って行程をまとめました。'], ['I assembled the itinerary within the supplied conditions.', 'I put together the itinerary using the conditions provided.'])
    elif p.status in ('need_question', 'need_date', 'need_time', 'need_experience'):
        chosen = next((c for c in p.question_candidates if p.question and c.id == p.question.candidate_id), None)
        if p.date and any(r.key == 'weather' for r in trace) and not chosen:
            day = _day(p, lang)
            if p.weather.available:
                forecast = '雨の予報' if p.mode == 'rain' else '晴れの予報'
                en = 'rain' if p.mode == 'rain' else 'fair weather'
                add([f'{day}の天気を確かめました（{forecast}）。', f'{day}について天気を確認しました（{forecast}）。'], [f'I checked the weather for {day}: {en}.', f'My weather check for {day} showed {en}.'])
            else:
                # 計画41：問いのターンの payload は予報の要約を持たない。「予報はまだありません」と言わない（実機で雨の問いと食い違った）
                add([f'{day}の天気と季節を確かめました。', f'{day}について天気と季節を確認しました。'], [f'I checked the weather and season for {day}.', f'I looked at the weather and season for {day}.'])
        key = p.question.key if p.question else 'visit_date' if p.status == 'need_date' else 'start_time'
        subject = {'party': ('人数', 'party size'), 'has_car': ('車', 'transport'), 'start_time': ('時間', 'timing'), 'effort': ('体力', 'activity level'), 'interest': ('関心', 'interests'), 'values': ('大事にしたいこと', 'priorities'), 'visit_date': ('日付', 'the date'), 'experience': ('体験', 'experiences'), 'youngest': ('お子さんの年齢', 'children’s ages'), 'origin': ('出発する場所', 'where you will set off'), 'stay': ('過ごす時間', 'how long you will stay'), 'lunch': ('お昼', 'lunch'), 'start_past': ('出発の時刻', 'the start time')}.get(key, ('希望', 'preferences'))
        if chosen:
            add([f'{_why_ja(chosen.why)}、{chosen.topic}を伺うことにしました。'], [f'Since {_why_en(chosen.why)}, I decided to ask {chosen.topic}.'])
        else:
            add([f'次は{subject[0]}を伺うことにしました。', f'続いて{subject[0]}を確かめる問いを用意しました。'], [f'I prepared a question about {subject[1]} next.', f'I chose to ask about {subject[1]} next.'])
        if len(rows) < 2:
            add(['行程を組む前に、希望を確かめることにしました。', '先に条件を伺ってから組むことにしました。'], ['I decided to clarify the request before building the itinerary.', 'I held off on assembling the day until the conditions were clearer.'])
    return (' ' if lang == 'en' else '').join(rows[:4]) or None


def chat_thought(tools: list[dict], payload: PlanPayload | None, previous: PlanPayload | None, data, lang: str = 'ja', *, avoid: str | None = None, user_text: str | None = None) -> str | None:
    if payload and any(x.get('tool') == 'plan_day' for x in tools):
        return plan_thought(payload, previous, [PlanTraceRow(key='weather'), PlanTraceRow(key='plan')], data, lang, avoid=avoid, user_text=user_text)
    searches = [x for x in tools if x.get('tool') in ('search_knowledge', 'grep_knowledge')]
    if not searches:
        return None
    rows, add = _writer(payload, lang, avoid)
    first = searches[0]
    queries = first.get('queries') or []
    terms = '」「'.join(queries)
    add([f'「{terms}」で鳥海の資料を探しました。' if terms else '鳥海の資料を探しました。', f'鳥海の資料を「{terms}」で調べました。' if terms else '鳥海の資料を調べました。'], ["I searched Chōkai's information.", "I looked through Chōkai's information."])
    retry = next((x for x in searches[1:] if x.get('tool') == 'search_knowledge' and x.get('queries') and x.get('queries') != queries), None)
    if first.get('hit_count', 0) == 0 and retry:
        terms = '」「'.join(retry['queries'])
        add([f'最初の言葉では見つからなかったので、「{terms}」で探し直しました。', f'最初の検索に結果がなく、「{terms}」に言葉を替えて調べました。'], ['When the first search found nothing, I tried different terms.', 'I retried with different terms after the first search returned no matches.'])
    if any(x.get('tool') == 'grep_knowledge' for x in searches):
        add(['原文でも確かめました。', '資料の原文も確認しました。'], ['I also checked the original text.', 'I checked the source text as well.'])
    found = any(x.get('hit_count', 0) > 0 for x in searches)
    add(['見つかった内容をもとに答えました。', '資料で確認できた内容から答えをまとめました。'] if found else ['資料には見つからなかったので、確かなことだけを答えました。', '資料で確認できなかったため、確実に言えることに絞って答えました。'], ['I based my answer on what I found.', 'I used the information I found to answer.'] if found else ['I found no matches in the information, so I limited my answer to what was certain.', 'With no matches found, I answered only what I could be certain of.'])
    return (' ' if lang == 'en' else '').join(rows[:4]) or None


def chat_turn_thought(tools, payload, previous, settings, lang='ja', *, avoid=None, user_text=None):
    """routers から呼ぶ入口（routers は crud を直接 import しない。test_layering）。"""
    from app.crud.activity_store import get_planning_data
    return chat_thought(tools, payload, previous, get_planning_data(settings), lang, avoid=avoid, user_text=user_text)
