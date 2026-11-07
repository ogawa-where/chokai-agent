"""資料にある体験・食事の候補を、聞き取りを始めず短く紹介する。"""
import re
from datetime import datetime
from app.usecases.planning.dates import JST
from app.usecases.planning.gates import season_check, closed_msg


def available(activity, day):
    return (activity.status == 'active' and activity.confidence == 'confirmed'
            and (not activity.valid_until or activity.valid_until >= day.isoformat())
            and season_check(activity, day)[0] == 'ok'
            and not closed_msg(activity, day))


def catalog_answer(turn, data):
    text = turn.user_text
    if turn.lang != 'ja':
        return None
    from app.usecases.planning.origin import OUTSIDE_PLACES
    if any(name in text for names in OUTSIDE_PLACES for name in names if not name.isascii()):
        return None
    children = children_answer(turn, data)
    if children:
        return children
    lunch = lunch_answer(turn, data)
    if lunch:
        return lunch
    rain = re.search(r'雨(?:の日|でも|のとき|の時).*?(?:場所|ところ|施設|体験|過ご|楽し)', text)
    if not rain or re.search(r'プラン|組んで|計画', text):
        return None
    day = (turn.now or datetime.now(JST)).astimezone(JST).date()
    candidates = [a for a in data.activities.values()
                  if a.indoor_outdoor == 'indoor' and a.weather <= 1 and available(a, day)
                  and '泊まる' not in a.title]
    candidates.sort(key=lambda a: (not a.self_guided, a.id))
    rows = []
    for a in candidates[:5]:
        booking = a.raw.get('booking') or {}
        note = '（事前予約）' if booking.get('required') else ''
        rows.append(f'・{a.title}{note}')
    if not rows:
        return '今日の季節に合う雨の日の候補は、手元の資料では確認できませんでした。'
    return ('雨の日は屋内の候補があります。\n' + '\n'.join(rows)
            + '\n開館・実施状況は各施設にご確認ください。')


def lunch_answer(turn, data):
    text = turn.user_text
    if not re.search(r'(?:お昼|昼食|ランチ).*?(?:どこ|場所|おすすめ|何)|ご当地グルメ|郷土料理', text):
        return None
    if re.search(r'組んで|替えて|変えて|外して', text):
        return None
    from app.usecases.planning.lunch import spot_open
    day = (turn.plan_payload.date if turn.plan_payload and turn.plan_payload.date else
           (turn.now or datetime.now(JST)).astimezone(JST).date())
    # 道路の閉鎖判定も既存の昼食チェックに委ねる。
    from app.usecases.planning.context import PlanContext
    state = turn.current_state().model_copy(deep=True)
    state.conditions.visit_date.value = day
    ctx = PlanContext.build(data, state, turn.now or datetime.now(JST), turn.weather)
    spots = [s for s in data.lunch_spots.values() if spot_open(s, ctx, 720, 780)[0]]
    shown = turn.plan_payload
    selected = next((slot.lunch.spot_id for slot in shown.slots if slot.lunch), None) if shown else None
    anchor = data.lunch_spots.get(selected)
    def key(spot):
        site = data.sites[spot.site_id]
        near = 0 if anchor is None else (site.lat-data.sites[anchor.site_id].lat)**2 + (site.lon-data.sites[anchor.site_id].lon)**2
        return (spot.id != selected, near, spot.id)
    spots.sort(key=key)
    regions = [('にかほ・象潟', ['にかほ']), ('遊佐・庄内', ['遊佐', '酒田'])]
    requested = next((words for label, words in regions if any(w in text for w in words) or label in text), None)
    if requested:
        spots = [s for s in spots if any(w in data.sites[s.site_id].municipality for w in requested)]
    rows = []
    for spot in spots[:4]:
        site = data.sites[spot.site_id]
        prefix = '今のプランのお昼：' if spot.id == selected else ''
        rows.append(f'・{site.municipality}：{prefix}{spot.name["ja"]}（{spot.food["ja"]}）')
    if not rows:
        return 'その地域の昼食候補は、手元の資料では確認できませんでした。'
    return ('昼食の候補です。\n' + '\n'.join(rows)
            + '\n営業時間・予約は各施設にご確認ください。')


# 展示・牧場見学を中心に、年齢制限のあるスポーツや酒蔵を混ぜない。
_CHILD_CANDIDATES = ('ACT-0903', 'ACT-0811', 'ACT-0701', 'ACT-0809')


def children_answer(turn, data):
    text = turn.user_text
    if not re.search(r'子ども|子供|こども|親子', text) or not re.search(r'場所|ところ|楽しめる|おすすめ|ある[？?]', text):
        return None
    if re.search(r'プラン|組んで|計画|予約|料金|安全|危険', text):
        return None
    day = (turn.now or datetime.now(JST)).astimezone(JST).date()
    rows = []
    for aid in _CHILD_CANDIDATES:
        a = data.activities.get(aid)
        if a and available(a, day):
            rows.append('・' + a.title)
    if not rows:
        return '今日の季節に合う子ども連れの候補は、手元の資料では確認できませんでした。'
    return ('展示や牧場見学なら、こんな候補があります。\n' + '\n'.join(rows)
            
            + '\nこの中から1日のプランも組めます。')
