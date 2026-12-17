"""プランの直しの誤読（clean/edit7）: 質問の形の「外す」は確認する・昼食の場所の頼み・否定・昼食の外す／入れる・午後の入れ替え・対象のない頼み。"""
import pytest
from edit5_support import NOW, D, acts, run, shown_plan, turn_for

from app.core.settings import Settings
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import ROUTE, route_turn


async def route(text, lang='ja', shown=None, weather=None, **ctx_args):
    """コードだけの経路（LLM を呼ぶ前の段）を通す。答えた段のイベントを返す。LLM のグラフに進むなら None。"""
    if shown is None:
        shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    ctx = TurnContext(messages=[{'role': 'user', 'content': text}], settings=Settings(intent_llm_enabled=False), turn=turn, **ctx_args)
    events = [e async for e in route_turn(ctx)]
    return events if ctx.answered else None, turn


def reply_of(events):
    return ''.join(e['data'].text if hasattr(e['data'], 'text') else e['data'].get('text', '') for e in events if e['event'] == 'token')


def plan_of(events):
    return next((e['data'] for e in events if e['event'] == 'plan'), None)


def option_specs(plan):
    from app.usecases.planning.core.turn_args import EditSpec
    return [EditSpec.loads(o['action']['value']) for o in plan['question']['options'] if o['action']['kind'] == 'edit']


# ---- H1: プランの中の体験を外す言い方が質問・相談の形で出たら、決まった文で確認する ----

@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang', [
    ('温泉はいらないかな？', 'ja'), ('温泉は外した方がいいかな', 'ja'), ('温泉はいらないよね？', 'ja'), ('あぽん西浜はなくてもいいかな？', 'ja'),
    ('温泉を外してもいいですか？', 'ja'), ('温泉は外せますか？', 'ja'),
    ('Should I skip the hot spring?', 'en'), ("I don't need the hot spring, do I?", 'en'), ('Can we drop the hot spring?', 'en'),
])
async def test_a_removal_phrased_as_a_question_asks_to_confirm_instead_of_saying_it_is_done(text, lang):
    shown, weather = shown_plan(lang)
    events, turn = await route(text, lang, shown, weather)
    assert events is not None, text
    reply = reply_of(events)
    name = 'あぽん西浜' if lang == 'ja' else 'Apon Nishihama'
    assert name in reply and ('外しますか？' in reply or reply.startswith('Remove')) and '外しました' not in reply
    payload = plan_of(events)
    assert [s['activity_id'] for s in payload['slots'] if s.get('activity_id')] == acts(shown)  # プランは変えない
    assert payload['question']['kind'] == 'edit'
    specs = option_specs(payload)
    assert specs[0].op == 'remove' and specs[0].target == 'ACT-1001'


@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang,word', [('海はいらないかな？', 'ja', '海'), ('神社は外した方がいいですか？', 'ja', '神社'), ('土田牧場はいらないかな？', 'ja', '土田牧場'),
                                          ('Should I skip the sea?', 'en', 'sea')])
async def test_an_experience_not_in_the_plan_is_said_to_be_absent(text, lang, word):
    shown, weather = shown_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None
    reply = reply_of(events)
    assert word in reply and ('入っていません' in reply or 'nothing to remove' in reply)
    assert plan_of(events)['question'] is None


@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang', [
    ('温泉って要らない人もいますか', 'ja'), ('温泉を外したらどうなる？', 'ja'), ('どうして温泉はいらないの？', 'ja'), ('温泉がいらないって子どももいますか？', 'ja'),
    ('Do people skip the hot spring?', 'en'), ('What if I skip the hot spring?', 'en'), ('Why would anyone skip the hot spring?', 'en'),
    ('温泉を外して', 'ja'), ('remove the hot spring', 'en'),
])
async def test_general_questions_and_plain_requests_do_not_get_the_confirmation(text, lang):
    shown, weather = shown_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    reply = reply_of(events) if events else ''
    assert 'ACT-1001' not in reply and '外しますか' not in reply and not reply.startswith('Remove ')


# ---- H2: お昼の場所の頼みは、好み（地元の味）でなく場所の指定として読む ----

def lunch_plan(spot, lang='ja', include=None):
    from edit5_support import DAY
    from planning_fakes import fair, state

    from app.usecases.planning.run.engine import plan
    weather = fair(DAY, now=NOW)
    st = state(DAY, party_size=2, start_time=540, has_car=True)
    st.day.include = include or {'ACT-0216': 'morning', 'ACT-1002': 'afternoon'}
    st.day.lunch_spot = spot
    return plan(st, NOW, weather, lang=lang), weather


def lunch_of(payload):
    rows = payload['slots'] if isinstance(payload, dict) else payload.slots
    return next((((s['lunch'] or {}).get('spot_id')) if isinstance(s, dict) else s.lunch.spot_id for s in rows if (s.get('lunch') if isinstance(s, dict) else s.lunch)), None)


def day_shape(payload):
    rows = payload['slots'] if isinstance(payload, dict) else payload.slots
    leg = payload['return_leg'] if isinstance(payload, dict) else payload.return_leg
    return [(s['activity_id'] if isinstance(s, dict) else s.activity_id, s['slot'] if isinstance(s, dict) else s.slot) for s in rows if (s.get('activity_id') if isinstance(s, dict) else s.activity_id)], (leg or {}).get('time') if isinstance(leg, dict) else (leg.time if leg else None)


@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang', [('お昼は道の駅でとりたいな', 'ja'), ('お昼は道の駅で', 'ja'), ('ランチはねむの丘がいい', 'ja'), ("I'd like to have lunch at the roadside station", 'en')])
async def test_a_lunch_place_request_for_the_place_already_planned_changes_nothing(text, lang):
    shown, weather = lunch_plan('LUNCH-0001', lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None
    payload = plan_of(events)
    assert lunch_of(payload) == 'LUNCH-0001' and day_shape(payload) == day_shape(shown)
    reply = reply_of(events)
    assert ('もう' in reply or 'already' in reply) and ('ねむの丘' in reply or 'Nemu-no-Oka' in reply)
    assert '終了' not in reply and '帰着' not in reply and 'ended' not in reply.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang,target', [('お昼は道の駅で食べたいな', 'ja', 'LUNCH-0001'), ('お昼は土田牧場で', 'ja', 'LUNCH-0002'), ('lunch at the roadside station please', 'en', 'LUNCH-0001')])
async def test_a_lunch_place_request_never_moves_the_day_without_asking(text, lang, target):
    """昼食の場所の頼みで、体験の並び・帰着は変えない。変えるなら、変わることを言って確かめる。"""
    shown, weather = lunch_plan('LUNCH-0005', lang)
    events, _ = await route(text, lang, shown, weather)
    assert events is not None
    payload = plan_of(events)
    reply = reply_of(events)
    if lunch_of(payload) == target:
        assert day_shape(payload) == day_shape(shown)
    else:
        assert lunch_of(payload) == 'LUNCH-0005' and day_shape(payload) == day_shape(shown)
        assert '17:00' not in reply and '15:45' not in reply
    assert '地元の味' not in reply and 'local food' not in reply.lower()


@pytest.mark.asyncio
async def test_a_lunch_place_that_does_not_exist_is_said_without_changing_anything():
    shown, weather = lunch_plan('LUNCH-0001')
    events, _ = await route('お昼は寿司屋でとりたいな', 'ja', shown, weather)
    assert events is not None
    payload = plan_of(events)
    assert lunch_of(payload) == 'LUNCH-0001' and day_shape(payload) == day_shape(shown)
    assert '寿司屋' in reply_of(events)


@pytest.mark.asyncio
@pytest.mark.parametrize('text', ['お昼の道の駅は何時までですか？', '道の駅のレストランは何時から？', 'お昼に道の駅は開いてる？'])
async def test_a_question_about_a_lunch_place_is_not_a_request(text):
    shown, weather = lunch_plan('LUNCH-0002')
    from app.usecases.planning.run import edit_asks
    turn = turn_for(shown, weather, text, 'ja')
    assert edit_asks.lunch_place_reply(turn, D) is None

