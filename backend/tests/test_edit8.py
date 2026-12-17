"""プランの直しの不具合（clean/edit8）: 確認への返事・足したものの言い方・昼食・変更なしの返答・頼んでいない変更・聞き返し。"""
import pytest
from edit5_support import acts, shown_plan
from test_edit7 import plan_of, reply_of, route

from app.core.settings import Settings
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import route_turn


async def second_turn(first, text, lang='ja', prev=None):
    """確認（first）を出した一巡のあとで text と答える。確認の payload を表示中のプランとして渡す。"""
    shown, weather = shown_plan(lang)
    events, _ = await route(first, lang, shown, weather)
    asked = plan_of(events)
    from app.schemas.plan import PlanPayload
    payload = PlanPayload.model_validate(asked)
    from edit5_support import turn_for
    turn = turn_for(payload, weather, text, lang)
    turn.prev_assistant = reply_of(events) if prev is None else prev
    ctx = TurnContext(messages=[{'role': 'assistant', 'content': turn.prev_assistant}, {'role': 'user', 'content': text}],
                      settings=Settings(intent_llm_enabled=False), turn=turn)
    out = [e async for e in route_turn(ctx)]
    return (out if ctx.answered else None), shown


# ---- B-1: 確認への返事（断りは何も変えない） ----

@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang', [
    ('いいえ', 'ja'), ('やっぱりいい', 'ja'), ('大丈夫です', 'ja'), ('そのままで', 'ja'), ('やめておく', 'ja'), ('いや、いいです', 'ja'),
    ('no', 'en'), ('never mind', 'en'), ('keep it', 'en'),
])
async def test_declining_a_confirmation_changes_nothing_and_says_so(text, lang):
    first = '温泉はいらないかな？' if lang == 'ja' else 'Should I skip the hot spring?'
    out, shown = await second_turn(first, text, lang)
    assert out is not None, text
    payload = plan_of(out)
    assert [s['activity_id'] for s in payload['slots'] if s.get('activity_id')] == acts(shown)
    assert payload['question'] is None
    assert reply_of(out) in ('わかりました。今のプランのままにします。', "Understood. I'll leave the plan as it is.")
