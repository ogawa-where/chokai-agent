from datetime import date
import pytest
from app.crud.activity_store import get_planning_data
from app.usecases.plan_day import PlanDayArgs, apply_args, day_shape_request, _day_shape_actions, _slot_sentences
from tests.planning_fakes import state, NOW, fair
from app.usecases.planning.engine import plan

D = get_planning_data()
DAY = date(2027, 5, 15)

@pytest.mark.parametrize('text,key,value', [
 ('午前にもう1つ入れたい','count_morning','+1'),('add one more in the morning','count_morning','+1'),
 ('午後にもう1つ追加して','count_afternoon','+1'),('one more in the afternoon','count_afternoon','+1'),
 ('もう1つ入れたい','count_total','+1'),('add another stop','count_total','+1'),
 ('詰め込みたい','pace','full'),('もっと少なくして、ゆっくり','pace','slow'),('fewer stops, slower pace','pace','slow'),
 ('減らして','count_total','-1'),('午後は温泉だけでいい','period_tag','afternoon:onsen'),('only an onsen in the afternoon','period_tag','afternoon:onsen'),
 ('お昼は午前の近くで','lunch_position','morning'),('lunch near the morning','lunch_position','morning'),
 ('お昼は午後の近く','lunch_position','afternoon'),('lunch near the afternoon','lunch_position','afternoon'),
 ('お昼は途中で','lunch_position','between'),('lunch halfway','lunch_position','between'),
 ('お昼は牧場で','lunch_spot',None),('lunch at the farm','lunch_spot',None),
 ('お昼は九十九島の近くで','lunch_near',None),('lunch near Kujukushima','lunch_near',None),
])
def test_requests(text,key,value):
    assert day_shape_request(text)
    actions = dict(_day_shape_actions(text,D,state(DAY)))
    assert key in actions
    if value is not None:
        assert actions[key] == value
    shown = plan(state(DAY), NOW, fair(DAY))
    applied = apply_args(PlanDayArgs(),shown.plan_state,text,DAY,D,shown_status='ok',current_slots={f'{s.slot}#{i}':s.activity_id for i,s in enumerate(shown.slots) if s.activity_id})
    assert applied.state.day != shown.plan_state.day

@pytest.mark.parametrize('text',['お昼はどこで食べられますか？','午前にもう1つ入れなくていい','午前にもう1つ入れないで',"don't add another stop",'Where can we have lunch?','午後は知らないものだけ'])
def test_no_request(text):
    assert not _day_shape_actions(text,D)

@pytest.mark.parametrize('status',[None,'need_time','need_question'])
def test_no_shown_plan(status):
    st=state(DAY)
    out=apply_args(PlanDayArgs(),st,'午前にもう1つ入れたい',DAY,D,shown_status=status)
    assert out.state.day == st.day


def lunch_context():
    from app.usecases.planning.context import PlanContext
    from app.usecases.planning.assemble import assemble
    from app.usecases.planning.verify import verify_plan
    st=state(DAY,has_car=True,party_size=2,youngest='none')
    st.asked=['party','youngest','has_car','effort','interest']
    ctx=PlanContext.build(D,st,NOW,fair(DAY))
    res=assemble(ctx,{},[],verify_plan)
    row=next(x for x in res.plan.items if x.kind=='lunch')
    spots=list(D.lunch_spots.values())[:2]
    row.lunch_options={'between':spots[0],'morning':spots[1],'afternoon':spots[0]}
    return st,ctx,res,row

@pytest.mark.parametrize('lang',['ja','en'])
def test_lunch_question_lowest_priority_once_after_plan(lang):
    from app.usecases.planning import render
    st,ctx,res,row=lunch_context()
    q=render.question(st,res,ctx,lang)
    assert q and q.kind == q.key == 'lunch'
    assert len(q.options)==3
    assert q.options[1].action.key=='lunch_position'
    assert q.options[1].action.value=='morning'
    p=plan(st,NOW,fair(DAY),q.options[1].action,lang=lang)
    assert 'lunch' in p.plan_state.asked
    st.asked.append('lunch')
    assert render.question(st,res,ctx,lang) is None
    st.asked.remove('lunch');st.intake=True
    assert render.question(st,res,ctx,lang) is None
    st.asked.append("intake_done")
    assert render.question(st,res,ctx,lang).kind == "lunch"
    st.intake=False;st.asked.remove('party')
    st.conditions.party_size.status='default';st.conditions.youngest.status='default'
    assert render.question(st,res,ctx,lang).key=='party'


def test_lunch_options_require_different_results():
    from app.usecases.planning import render
    st,ctx,res,row=lunch_context()
    spot=next(iter(D.lunch_spots.values()))
    for result in (spot,None):
        row.lunch_options=dict.fromkeys(['between','morning','afternoon'],result)
        assert next(s.lunch for s in render.build_slots(res,ctx) if s.lunch).options==[]
    row.lunch_options={'between':spot,'morning':None,'afternoon':spot}
    assert len(next(s.lunch for s in render.build_slots(res,ctx) if s.lunch).options)==3
    assert render.question(st,res,ctx) is None


@pytest.mark.asyncio
async def test_day_snapshot_events_and_sources():
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.conversations import _save_snapshot
    from app.schemas.plan import PlanAction, Question, QuestionOption
    repos=MemoryRepos();user=await repos.create_user('DAYTEST1','Day','ja');conv=await repos.create_conversation(user.id,'Day')
    st=state(DAY)
    first=plan(st,NOW,fair(DAY))
    action=PlanAction(kind='set_condition',key='lunch_position',value='morning')
    first.question=Question(kind='lunch',key='lunch',text='Lunch?',options=[QuestionOption(label='Morning',action=action)])
    await _save_snapshot(repos,user.id,conv.id,first,'chat',None,None)
    second=plan(first.plan_state,NOW,fair(DAY),action)
    await _save_snapshot(repos,user.id,conv.id,second,'plan',action,None,answer_via='tap')
    assert second.plan_state.history[-1].reason=='question'
    third=plan(second.plan_state,NOW,fair(DAY),PlanAction(kind='set_condition',key='lunch_position',value='afternoon'))
    await _save_snapshot(repos,user.id,conv.id,third,'plan',None,None)
    applied=apply_args(PlanDayArgs(),third.plan_state,'お昼は途中で',DAY,D,shown_status='ok')
    fourth=plan(applied.state,NOW,fair(DAY))
    await _save_snapshot(repos,user.id,conv.id,fourth,'chat',None,None)
    events=await repos.list_events(user.id)
    assert [e.data['source'] for e in events if e.kind=='lunch_chosen']==['question','control','text']
    counts=[e.data for e in events if e.kind=='activity_count']
    assert len(counts)==4
    assert all(c['total']==c['morning']+c['afternoon'] and isinstance(c['packed'],bool) for c in counts)


@pytest.mark.parametrize('lang',['ja','en'])
def test_packed_food_checks_come_from_matching_spot_data(lang):
    from app.usecases.planning import render
    st,ctx,res,row=lunch_context()
    owner=next(x for x in res.plan.items if x.act)
    owner.act=D.activities['ACT-0101']
    owner.begin=540;owner.end=960
    row.packed=True
    row.spot=None
    info=next(s.lunch for s in render.build_slots(res,ctx,lang) if s.lunch)
    matching=[spot for spot in D.lunch_spots.values() if spot.site_id in owner.act.site_ids]
    assert matching
    for spot in matching:
        assert any(spot.name[lang] in check and spot.food[lang] in check for check in info.checks)
    unrelated=next(spot for spot in D.lunch_spots.values() if spot.site_id not in owner.act.site_ids)
    assert all(unrelated.name[lang] not in check for check in info.checks)


@pytest.mark.asyncio
async def test_lunch_question_typed_answer():
    from app.usecases.plan_day import PlanTurn,run_plan_day
    from app.schemas.plan import Question,QuestionOption,PlanAction
    shown=plan(state(DAY),NOW,fair(DAY))
    shown.question=Question(kind='lunch',key='lunch',text='お昼はどのあたりがいいですか？',options=[QuestionOption(label='午前の近く',action=PlanAction(kind='set_condition',key='lunch_position',value='morning'))])
    turn=PlanTurn(plan_state=shown.plan_state,plan_payload=shown,user_text='午前の近くで',now=NOW,weather=fair(DAY))
    result=await run_plan_day(PlanDayArgs(),turn)
    assert result.plan_state.day.lunch_position=='morning'
    assert 'lunch' in result.plan_state.asked
    assert next(h for h in reversed(result.plan_state.history) if h.kind=='lunch').reason=='question'


@pytest.mark.parametrize('lang',['ja','en'])
def test_reply_four_rows_chronological_and_lunch_experience(lang):
    import re
    st,ctx,res,row=lunch_context()
    from app.usecases.planning import render
    from app.usecases.plan_day import plan_answer_text
    p=plan(st,NOW,fair(DAY),lang=lang)
    rows=render.build_slots(res,ctx,lang)
    activity=next(s for s in rows if s.activity_id)
    lunch=next(s for s in rows if s.lunch)
    spot=next(iter(D.lunch_spots.values()))
    lunch.kind='lunch';lunch.title=spot.name[lang];lunch.start='12:00'
    lunch.lunch.packed=False;lunch.lunch.spot_id=spot.id;lunch.lunch.experience=spot.experience[lang]
    p.slots=[activity.model_copy(update={'start':'9:00'}),activity.model_copy(update={'start':'10:30'}),lunch,activity.model_copy(update={'slot':'afternoon','start':'14:00'})]
    p.change_note='Updated lunch.' if lang=='en' else 'お昼を変えました。'
    text=plan_answer_text(p,lang=lang)
    assert text.startswith(p.change_note)
    assert text.index('9:00') < text.index('10:30') < text.index(spot.name[lang]) < text.index('14:00')
    assert spot.experience[lang].rstrip('。.') in text
    if lang=='en':assert not re.search(r'[ぁ-ゖァ-ヺ一-龯]',text)


def test_latest_lunch_request_replaces_previous_override():
    from app.usecases.planning.preferences import apply_action
    from app.schemas.plan import PlanAction
    st=state(DAY)
    def change(key,value):
        nonlocal st
        st=apply_action(st,PlanAction(kind='set_condition',key=key,value=value),today=DAY,data=D,current_area=None,current_slots={}).state
    change('lunch_spot',next(iter(D.lunch_spots)))
    change('lunch_near','ACT-0216')
    assert st.day.lunch_spot is None and st.day.lunch_near
    change('lunch_position','afternoon')
    assert st.day.lunch_near is None and st.day.lunch_spot is None


def test_english_summary_is_bounded_json_without_japanese():
    import json,re
    from app.usecases.plan_day import summarize_payload,plan_block_text
    st=state(DAY,effort='normal',has_car=True);st.day.pace='full'
    p=plan(st,NOW,fair(DAY),lang='en')
    summary=summarize_payload(p,limit=600,lang='en')
    assert len(summary)<=600
    assert len(json.loads(summary)['rows'])==len(p.slots)
    assert not re.search(r'[ぁ-ゖァ-ヺ一-龯]',summary+plan_block_text(p,p.plan_state,D,lang='en'))
