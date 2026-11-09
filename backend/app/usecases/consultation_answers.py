"""会話状態と表示済みの根拠から答えられる質問。"""
import re

from app.schemas.plan import PlanState
from app.usecases.question_intent import topic, rain_change_request


def preference_answer(turn, data):
    if not re.search(r'好み.*(?:覚え|おぼえ)|(?:覚え|おぼえ).*好み', turn.user_text):
        return None
    state = turn.current_state()
    if turn.previous_plan:
        previous = PlanState.model_validate(turn.previous_plan.get('plan_state') or {})
        for field in ('values', 'interests'):
            current = getattr(state, field)
            for key, value in getattr(previous, field).items():
                if key not in current or current[key].status == 'unknown' and current[key].n == 0:
                    current[key] = value
        state.learned = {**previous.learned, **state.learned}
        if not state.chosen_values:
            state.chosen_values = previous.chosen_values
    states = [state]
    labels = {'view': '景色', 'learn': '自然や歴史を知ること', 'move': '体を動かすこと',
              'rest': 'ゆっくり過ごすこと', 'local': '地域の文化', 'unique': 'この地域ならではの体験'}
    likes = []
    for state in states:
        likes += [labels[k] for k, v in state.values.items() if k in labels and v.n > 0 and v.mean > 0 and not v.avoid and (v.status == 'confirmed' or v.registered)]
        likes += [labels[k] for k in state.chosen_values if k in labels and not (k in state.values and state.values[k].avoid)]
        likes += [data.tag_labels[k] for k, v in state.interests.items() if k in data.tag_labels and v.mean > 0 and not v.avoid and (v.status == 'confirmed' or v.registered)]
        for key, yes, no in [('rain_outdoor', '雨でも外を歩きたいこと', '雨の日は屋内中心がよいこと'),
                             ('peak_first', '見ごろを優先したいこと', '見ごろにはこだわらないこと'),
                             ('avoid_previous', '前回と違う体験がよいこと', '前回と同じ体験でもよいこと')]:
            if key in state.learned:
                likes.append(yes if state.learned[key] else no)
    likes = list(dict.fromkeys(likes))
    if not likes:
        return 'この相談で選んだ好みは、次の案に生かします。'
    return '「' + '」「'.join(likes[:3]) + '」がお好みだと覚えています。次の案にも生かします。'


def rain_plan_answer(text, shown, data, lang='ja'):
    if not shown or shown.status != 'ok' or not shown.date:
        return None
    if not (topic(text, 'rain') or re.search(r'天気|予報|forecast|weather', text, re.I)):
        return None
    # 「その日は雨？」のような予報だけの質問は予報の経路へ。ここは「雨でも大丈夫？」のような向き不向きの質問だけ
    if rain_change_request(text) or not topic(text, 'concern'):
        return None
    # 別の日や組み直しの依頼は、通常の経路で処理する。
    from app.usecases.planning.dates import find_date_phrases
    if find_date_phrases(text, shown.date) or re.search(r'替え|変え|組み|して|にして', text):
        return None
    if lang == 'en':
        lines = []
        for slot in shown.slots:
            act = data.activities.get(slot.activity_id)
            if act:
                impact = 'relatively little affected by rain' if act.weather <= 1 else 'may need a shorter visit or a different route in bad weather' if act.weather == 2 else 'sensitive to rain'
                lines.append(f'{act.name("en")}: {act.indoor_outdoor}, {impact}.')
        return '\n'.join(lines + ['Check the forecast and local conditions before leaving. I can suggest a rainy-day plan.'])
    wx = shown.weather
    day = f'{shown.date.month}月{shown.date.day}日'
    if wx.available and wx.text:
        pop = f'、降水確率{wx.pop}%' if wx.pop is not None else ''
        lines = [f'{day}は{wx.text}{pop}の予報です（気象庁）。']
    else:
        lines = [f'{day}の予報はまだ取得できていません。']
    weak = False
    for slot in shown.slots:
        act = data.activities.get(slot.activity_id)
        if not act:
            continue
        place = {'indoor': '屋内', 'outdoor': '屋外', 'mixed': '屋内・屋外'}.get(act.indoor_outdoor, '屋内外の区分は不明')
        if act.weather <= 1:
            tolerance = '雨の影響は比較的少なめです'
        elif act.weather == 2:
            tolerance = '荒天時は短縮・順路変更が必要です'
            weak = True
        else:
            tolerance = '雨の影響を受けやすい体験です'
            weak = True
        lines.append(f'{slot.title}は{place}で、{tolerance}。')
    if weak:
        lines.append('雨でも楽しめる案に組み直せます。')
    return '\n'.join(lines)


def area_help_answer(text):
    if re.search(r'エリア.*(?:どう|選び方|選ぶ方法)', text):
        return 'プランの条件の「エリア」から地図で選べます。「にかほと遊佐で」のように話しかけても絞れます。'
    return None


def rebuild_areas(turn, areas, data):
    from datetime import datetime
    from app.usecases.planning.dates import JST
    from app.usecases.planning.engine import plan
    shown = turn.plan_payload
    state = shown.plan_state.model_copy(deep=True)
    state.conditions.areas.value = areas
    state.conditions.areas.status = 'confirmed' if areas else 'default'
    state.excluded_areas = []
    state.day.edit_area = None
    result = plan(state, turn.now or datetime.now(JST), turn.weather, data=data, lang=turn.lang)
    same = result.status == 'ok' and result.slots == shown.slots
    if not areas:
        reply = 'エリアの指定を外して組み直しました。'
    else:
        names = '・'.join(data.areas[a].split('（')[0] for a in areas)
        reply = f'今の行程はもともと{names}の中です。' if same else f'{names}エリアだけで組み直しました。'
    if result.status != 'ok':
        reply += 'この条件に収まる行程は見つかりませんでした。'
    result.change_note = reply
    result.edit_result = {'status': 'unchanged' if same else 'applied', 'applied': ['areas'], 'not_applied': [], 'changed': not same, 'reply': reply}
    turn.payloads.append(result)
    return result
