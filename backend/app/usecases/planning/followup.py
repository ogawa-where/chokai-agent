"""表示中の行程についての条件・代案。資料にない設備は断言しない。"""
import re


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
