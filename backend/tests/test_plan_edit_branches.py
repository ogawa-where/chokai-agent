"""_run_plan_edit・run_edit の、ほかのテストが通らない枝を固定する特性化テスト（分ける前の出力が期待値）。
日付と現在時刻は固定（NOW・DAY）。set の反復順に頼る値は比べない。"""
from dataclasses import replace
from types import SimpleNamespace

import pytest
from planning_fakes import fair
from test_planning_edit_engine import DAY, NOW, D, run, setup

from app.schemas.plan import Dismissed
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn
from app.usecases.planning.read.edit_request import PlanEditOp
from app.usecases.planning.run import plan_edit as pe

CASES = {}


def case(fn):
    CASES[fn.__name__] = fn
    return fn


def turn(shown, text='', lang='ja', previous='', mutate=None):
    t = PlanTurn(plan_payload=shown.model_copy(deep=True), user_text=text, lang=lang, now=NOW, weather=fair(DAY, now=NOW), prev_assistant=previous)
    if mutate:
        mutate(t)
    return t


def snap(p):
    """返答・状態・失敗の理由・選べる案・体験の並びだけを取り出す。"""
    q = p.question
    return dict(note=p.change_note, status=p.edit_result['status'], changed=p.edit_result['changed'],
                applied=p.edit_result['applied'], not_applied=[(f['op'], f['reason']) for f in p.edit_result['not_applied']],
                options=[o.label for o in q.options] if q else None, acts=list(activities(p)))


def edit(shown, ops, **kw):
    return snap(pe.run_plan_edit(ops, turn(shown, **kw)))


def op(name, **kw):
    return PlanEditOp(op=name, **kw)


@pytest.fixture(scope='module')
def a():
    """9:00 出発の 3 か所（丸池様・サケの遡上見学・あぽん西浜）にお昼が入った行程。"""
    return run(setup(540))


@pytest.fixture(scope='module')
def b():
    """13:00 出発で 1 か所だけの行程。"""
    return run(setup(780))


@pytest.fixture(scope='module')
def c():
    """15:00 出発で体験が 1 つも入らない行程（no_plan）。"""
    return run(setup(900))


@pytest.fixture(scope='module')
def d():
    """8:00 出発の行程。"""
    return run(setup(480))


# --- 計画データ・状態の入口 -----------------------------------------------------------------

def test_no_shown_plan_raises():
    with pytest.raises(ValueError, match='A shown plan is required'):
        pe._run_plan_edit([op('fewer')], PlanTurn(user_text='', now=NOW, weather=fair(DAY, now=NOW)))


@case
def preferences_sort_facility_candidates(a, mp):
    def mutate(t):
        t.plan_payload.plan_state.preferences = ['quiet']
    return edit(a, [op('add', kind='indoor')], mutate=mutate)


@case
def sea_closed_all_blocked(a, mp):
    mp.setattr(pe, 'evaluate', lambda *args, **kw: SimpleNamespace(block=True))
    return edit(a, [op('add', kind='sea')])


@case
def sea_closed_in_english(a, mp):
    mp.setattr(pe, 'evaluate', lambda *args, **kw: SimpleNamespace(block=True))
    return edit(a, [op('add', kind='sea')], lang='en')


# --- 操作が読めない・もう満たしている -----------------------------------------------------------

@case
def unresolved_kind(a, mp):
    return edit(a, [op('add', kind='zzz')])


@case
def move_without_period(a, mp):
    return edit(a, [op('move', target='1')])


@case
def replace_without_replacement(a, mp):
    return edit(a, [op('replace', target='1', with_='zzz')])


@case
def lunch_unresolved_name(a, mp):
    return edit(a, [op('set_lunch', target='zzzz')])


@case
def add_unresolved_target(a, mp):
    return edit(a, [op('add', target='zzz')])


@case
def keep_only_unresolved(a, mp):
    return edit(a, [op('keep_only', target='zzz')])


@case
def extend_evening_with_target_and_time(a, mp):
    return edit(a, [op('extend_evening', target='ACT-0214', time='20:00')])


@case
def extend_evening_with_add_tries_one_more(a, mp):
    return edit(a, [op('add', target='ACT-0214'), op('extend_evening')])


@case
def time_failure_falls_back_to_reader_ops(a, mp):
    return edit(a, [op('extend_evening', target='ACT-0809', time='zzz')], text='帰りが遅くなってもいい')


# --- 時刻の変更 -------------------------------------------------------------------------------

@case
def start_time_rejected_by_condition(a, mp):
    return edit(a, [op('set_start', time='16:00')])


@case
def condition_action_raises_value_error(a, mp):
    def boom(*args, **kw):
        raise ValueError('boom')
    mp.setattr(pe, 'apply_action', boom)
    return edit(a, [op('set_start', time='11:00')])


@case
def end_time_too_early_keeps_plan(a, mp):
    return edit(a, [op('set_end', time='10:00')])


@case
def end_time_too_early_keeps_plan_in_english(a, mp):
    return edit(a, [op('set_end', time='10:00')], lang='en')


@case
def end_time_too_early_with_pinned_stop(a, mp):
    def pinned(t):
        t.plan_payload.plan_state.pinned = {'morning': 'ACT-0214'}
    return edit(a, [op('set_end', time='10:00')], mutate=pinned)


@case
def start_time_too_late_keeps_plan(a, mp):
    return edit(a, [op('set_start', time='15:00')])


# --- 施設属性の依頼 -----------------------------------------------------------------------------

@case
def replace_by_the_sea_when_single_stop(b, mp):
    return edit(b, [op('replace', kind='sea', target='1')])


@case
def add_by_the_sea_text(a, mp):
    return edit(a, [], text='海の近くを入れて')


@case
def replace_waterfall_target_protected(a, mp):
    return edit(a, [op('replace', kind='waterfall', target='1')])


# --- 1 か所だけのときの「減らす」・お昼の組み直し -----------------------------------------------

@case
def single_fewer_without_shorter_replacement(b, mp):
    from app.catalog import activity_store
    fixed = replace(D.activities['ACT-1001'], dmin=D.activities['ACT-1001'].dmax)
    data = replace(D, activities={**D.activities, fixed.id: fixed})
    mp.setattr(activity_store, 'get_planning_data', lambda *args, **kw: data)

    def dismiss_others(t):
        t.plan_payload.plan_state.dismissed = [Dismissed(id=x) for x in D.activities if x != 'ACT-1001']
    return edit(b, [op('fewer')], mutate=dismiss_others)


@case
def lunch_searched_again_when_first_build_loses_it(a, mp):
    real = pe.engine.plan
    calls = []

    def first_without_lunch(*args, **kw):
        plan = real(*args, **kw)
        calls.append(1)
        if len(calls) == 1:
            plan = plan.model_copy(deep=True)
            plan.slots = [s for s in plan.slots if not s.lunch]
        return plan
    mp.setattr(pe.engine, 'plan', first_without_lunch)
    return edit(a, [op('fewer')])


# --- run_edit（ボタンの操作を適用する側）---------------------------------------------------------

def applied(shown, spec, lang='ja'):
    out = pe.run_edit(spec, shown.plan_state, shown, NOW, fair(DAY, now=NOW), D, lang)
    q = out.payload.question
    return dict(status=out.status, reason=out.reason, text=out.text, options=[label for label, _ in out.options],
                question=[o.label for o in q.options] if q else None, acts=list(activities(out.payload)))


@case
def run_edit_morning_move_when_start_is_afternoon(b, mp):
    return applied(b, EditSpec(op='move', target='ACT-1001', when='morning'))


@case
def run_edit_closed_activity_gives_rule_reason(a, mp):
    return applied(a, EditSpec(op='add', target='ACT-0811'))


@case
def run_edit_unknown_activity(a, mp):
    return applied(a, EditSpec(op='add', target='ACT-9999'))


@case
def run_edit_add_to_empty_plan_with_travel_note(c, mp):
    return applied(c, EditSpec(op='add', target='ACT-0214'))


@case
def run_edit_add_one_replacement_not_verified(d, mp):
    return applied(d, EditSpec(op='add_one', target='ACT-0106'))


# BEGIN EXPECTED
EXPECTED = {'preferences_sort_facility_candidates': {'note': '鳥海温泉 遊楽里（日帰りプラン）の代わりに入る体験が、今の時間には見つかりませんでした。「あぽん西浜を外す」なら選べます。',
                                          'status': 'offered',
                                          'changed': False,
                                          'applied': [],
                                          'not_applied': [('add', 'no_matching_place')],
                                          'options': ['あぽん西浜を外す', 'このままで'],
                                          'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'sea_closed_all_blocked': {'note': '海の近くの場所は、この時期・この日は季節や営業の条件で入れられません。「あぽん西浜を外す」なら選べます。',
                            'status': 'offered',
                            'changed': False,
                            'applied': [],
                            'not_applied': [('add', 'sea_closed')],
                            'options': ['あぽん西浜を外す', 'このままで'],
                            'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'sea_closed_in_english': {'note': 'Places by the sea are closed for the season or not open on this day. You can choose Remove '
                                   'Apon Nishihama Hot Spring Day Bath.',
                           'status': 'offered',
                           'changed': False,
                           'applied': [],
                           'not_applied': [('add', 'sea_closed')],
                           'options': ['Remove Apon Nishihama Hot Spring Day Bath', 'Keep as is'],
                           'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'unresolved_kind': {'note': 'どの場所のことか読み取れませんでした。「あぽん西浜を外す」なら選べます。',
                     'status': 'offered',
                     'changed': False,
                     'applied': [],
                     'not_applied': [('add', 'unresolved_kind')],
                     'options': ['あぽん西浜を外す', 'このままで'],
                     'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'move_without_period': {'note': 'いつ（午前・午後・夕方）に移すかを教えてください。「あぽん西浜を外す」なら選べます。',
                         'status': 'offered',
                         'changed': False,
                         'applied': [],
                         'not_applied': [('move', 'missing_period')],
                         'options': ['あぽん西浜を外す', 'このままで'],
                         'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'replace_without_replacement': {'note': 'どの場所のことか読み取れませんでした。「あぽん西浜を外す」なら選べます。',
                                 'status': 'offered',
                                 'changed': False,
                                 'applied': [],
                                 'not_applied': [('replace', 'unresolved_replacement')],
                                 'options': ['あぽん西浜を外す', 'このままで'],
                                 'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'lunch_unresolved_name': {'note': 'どの場所のことか読み取れませんでした。「あぽん西浜を外す」なら選べます。',
                           'status': 'offered',
                           'changed': False,
                           'applied': [],
                           'not_applied': [('set_lunch', 'unresolved_lunch')],
                           'options': ['あぽん西浜を外す', 'このままで'],
                           'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'add_unresolved_target': {'note': 'どの場所のことか読み取れませんでした。「あぽん西浜を外す」なら選べます。',
                           'status': 'offered',
                           'changed': False,
                           'applied': [],
                           'not_applied': [('add', 'unresolved_target')],
                           'options': ['あぽん西浜を外す', 'このままで'],
                           'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'keep_only_unresolved': {'note': 'どの場所のことか読み取れませんでした。「あぽん西浜を外す」なら選べます。',
                          'status': 'offered',
                          'changed': False,
                          'applied': [],
                          'not_applied': [('keep_only', 'unresolved_target')],
                          'options': ['あぽん西浜を外す', 'このままで'],
                          'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'extend_evening_with_target_and_time': {'note': '帰りを20:00までにしました。',
                                         'status': 'applied',
                                         'changed': True,
                                         'applied': ['extend_evening'],
                                         'not_applied': [],
                                         'options': None,
                                         'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'extend_evening_with_add_tries_one_more': {'note': '丸池様・牛渡川 周辺散策はもうプランに入っています（9:50〜10:35）。旧青山本邸（1時間）を足せます（帰着 17:15）。入れますか？',
                                            'status': 'offered',
                                            'changed': False,
                                            'applied': [],
                                            'not_applied': [('extend_evening', 'unchanged'), ('add', 'unchanged')],
                                            'options': ['旧青山本邸を足す'],
                                            'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'time_failure_falls_back_to_reader_ops': {'note': '行程も時刻もそのままです。',
                                           'status': 'applied',
                                           'changed': True,
                                           'applied': ['extend_evening'],
                                           'not_applied': [],
                                           'options': None,
                                           'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'start_time_rejected_by_condition': {'note': '新しい時刻が読み取れないか、今と同じ時刻でした。',
                                      'status': 'offered',
                                      'changed': False,
                                      'applied': [],
                                      'not_applied': [('set_start', 'unresolved_or_unchanged_time')],
                                      'options': ['このままで'],
                                      'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'condition_action_raises_value_error': {'note': '新しい時刻が読み取れないか、今と同じ時刻でした。',
                                         'status': 'offered',
                                         'changed': False,
                                         'applied': [],
                                         'not_applied': [('set_start', 'unresolved_or_unchanged_time')],
                                         'options': ['このままで'],
                                         'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'end_time_too_early_keeps_plan': {'note': '今の出発から10:00までには、移動を含めて丸池様 / サケの遡上・採捕見学（月光川水系） / '
                                           'あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。',
                                   'status': 'offered',
                                   'changed': False,
                                   'applied': [],
                                   'not_applied': [('set_end', 'no_feasible_plan')],
                                   'options': ['このままで'],
                                   'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'end_time_too_early_keeps_plan_in_english': {'note': 'Maruike-sama Pond and Ushiwatari River Walk / Gakko River Salmon Run and '
                                                      'Harvest Viewing / Apon Nishihama Hot Spring Day Bath cannot fit before '
                                                      '10:00, including travel from the current departure. No shorter itinerary '
                                                      'was verified; the displayed plan stays.',
                                              'status': 'offered',
                                              'changed': False,
                                              'applied': [],
                                              'not_applied': [('set_end', 'no_feasible_plan')],
                                              'options': ['Keep as is'],
                                              'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'end_time_too_early_with_pinned_stop': {'note': '今の出発から10:00までには、移動を含めて丸池様 / サケの遡上・採捕見学（月光川水系） / '
                                                 'あぽん西浜が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。',
                                         'status': 'offered',
                                         'changed': False,
                                         'applied': [],
                                         'not_applied': [('set_end', 'no_feasible_plan')],
                                         'options': ['このままで'],
                                         'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'start_time_too_late_keeps_plan': {'note': '指定の時間と条件では体験を組めません。表示中のプランのまま、「このままで」を選べます。',
                                    'status': 'offered',
                                    'changed': False,
                                    'applied': [],
                                    'not_applied': [('set_start', 'no_feasible_plan')],
                                    'options': ['このままで'],
                                    'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'replace_by_the_sea_when_single_stop': {'note': '海の近くの場所は、この時間では移動が合いません。帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。',
                                         'status': 'offered',
                                         'changed': False,
                                         'applied': [],
                                         'not_applied': [('replace', 'no_feasible_plan')],
                                         'options': ['このままで'],
                                         'acts': ['ACT-1001']},
 'add_by_the_sea_text': {'note': '水辺の体験は、この時期・この時間では季節の閉鎖や営業・移動の条件で入れられないため、足していません。',
                         'status': 'offered',
                         'changed': False,
                         'applied': [],
                         'not_applied': [('more', 'time_window_or_gate')],
                         'options': ['このままで'],
                         'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'replace_waterfall_target_protected': {'note': '丸池様の代わりに入る体験が、今の時間には見つかりませんでした。',
                                        'status': 'offered',
                                        'changed': False,
                                        'applied': [],
                                        'not_applied': [('replace', 'no_matching_place')],
                                        'options': ['あぽん西浜を外す', 'このままで'],
                                        'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'single_fewer_without_shorter_replacement': {'note': '今は1か所だけです。この時間に入る短い代案がないため、出発時刻や地域を変える方法があります。',
                                              'status': 'offered',
                                              'changed': False,
                                              'applied': [],
                                              'not_applied': [('fewer', 'single_stop')],
                                              'options': ['このままで'],
                                              'acts': ['ACT-1001']},
 'lunch_searched_again_when_first_build_loses_it': {'note': 'あぽん西浜を外しました。帰着は13:40です。お昼は鳥海温泉 遊楽里（日帰りプラン）のままです。',
                                                    'status': 'applied',
                                                    'changed': True,
                                                    'applied': ['fewer'],
                                                    'not_applied': [],
                                                    'options': None,
                                                    'acts': ['ACT-0214', 'ACT-0905']},
 'run_edit_morning_move_when_start_is_afternoon': {'status': 'refused',
                                                   'reason': 'time_window',
                                                   'text': '出発が13:00なので、午前の時間がありません。',
                                                   'options': ['このままで'],
                                                   'question': ['このままで'],
                                                   'acts': ['ACT-1001']},
 'run_edit_closed_activity_gives_rule_reason': {'status': 'refused',
                                                'reason': 'closed',
                                                'text': '土日だけの営業です。',
                                                'options': ['このままで'],
                                                'question': ['このままで'],
                                                'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'run_edit_unknown_activity': {'status': 'refused',
                               'reason': 'not_found',
                               'text': 'その体験を見つけられませんでした。',
                               'options': ['このままで'],
                               'question': ['このままで'],
                               'acts': ['ACT-0214', 'ACT-0905', 'ACT-1001']},
 'run_edit_add_to_empty_plan_with_travel_note': {'status': 'offered',
                                                 'reason': 'travel',
                                                 'text': '移動に50分かかるため入りません。終わりを17:30まで延ばせば、午後に丸池様を入れられます。延ばしますか？',
                                                 'options': ['延ばす', 'このままで'],
                                                 'question': ['延ばす', 'このままで'],
                                                 'acts': []},
 'run_edit_add_one_replacement_not_verified': {'status': 'refused',
                                               'reason': 'time_window',
                                               'text': '今の時間（8:00〜16:44）では、元滝伏流水は入りません。',
                                               'options': ['このままで'],
                                               'question': ['このままで'],
                                               'acts': ['ACT-0106', 'ACT-1002', 'ACT-0216']}}
# END EXPECTED


@pytest.mark.parametrize('name', sorted(CASES))
def test_branch(name, request, monkeypatch):
    shown = request.getfixturevalue(CASES[name].__code__.co_varnames[0])
    assert CASES[name](shown, monkeypatch) == EXPECTED[name]
