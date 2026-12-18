"""編集の返事が、同じ一巡で返すプランの事実と合うことの検査（clean/fix14b）。操作の種類 × 代表のプラン（冬・夏・地域またぎ）で回す。"""
import re
import unicodedata
from datetime import date, datetime

from edit8_support import base_plan
from planning_fakes import fair, state

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.edit_request import PlanEditOp
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.run_plan_day import run_plan_day

D = get_planning_data()
NOW = datetime(2026, 12, 18, 10, tzinfo=JST)

_DONE = re.compile(r'入れました|足しました|追加しました|替えました|移しました|移し、|外しました|戻しました|にしました|を入れ')
_OFFER = re.compile(r'足せます|入れますか|なら選べます|替えますか|入りません|できません|入れられません|入っていません|もう.*入っています|より後まで|延ばせば|延ばす|収まらない|can add|Add it|can be added|does not fit|is already|cannot|no ', re.I)


def plans():
    """代表のプラン（冬・夏・地域またぎ）と、そのときの天気。"""
    winter, w_winter = base_plan('ja')
    day = date(2027, 7, 24)
    weather = fair(day, now=NOW)
    summer = plan(state(day, party_size=2, start_time=540, has_car=True), NOW, weather, lang='ja')
    t = PlanTurn(plan_payload=summer.model_copy(deep=True), user_text='x', lang='ja', now=NOW, weather=weather)
    cross = run_plan_edit([PlanEditOp(op='replace', target='ACT-0106', with_='ACT-0214')], t)
    return {'winter': (winter, w_winter), 'summer': (summer, weather), 'cross': (cross, weather)}


def requests(shown, lang='ja'):
    """プランの体験の名前から作る、操作の種類ごとの頼み。"""
    rows = [s for s in shown.slots if s.activity_id]
    a, b = rows[0].title, rows[-1].title
    if lang == 'en':
        a, b = D.activities[rows[0].activity_id].name('en'), D.activities[rows[-1].activity_id].name('en')
        return {
            'remove': [f'Remove {a}', f'Remove {b}', 'remove the hot spring', 'skip lunch'],
            'add': ['add a waterfall', 'add a shrine', 'add one more'],
            'replace': [f'Replace {a} with a waterfall', f'Replace {b} with something else'],
            'move': [f'Move {a} to the afternoon', f'Move {b} to the morning', f'Move {b} to the evening'],
            'swap': [f'Swap {a} and {b}', 'Swap the order of the first two stops'],
            'keep_only': [f'Keep only {a}'],
            'lunch': ['make lunch lighter', 'lunch at noon'],
            'time': ['start at 10', 'back by 15:00', 'finish earlier'],
        }
    return {
        'remove': [f'{a}を外して', f'{b}を外して', '温泉を外して', '最初の場所を外して', 'お昼を外して'],
        'add': ['滝を入れて', '神社を入れて', 'もう1つ入れて', '温泉を入れて'],
        'replace': [f'{a}を滝に替えて', f'{b}を別のものに替えて', f'{a}を温泉に替えて'],
        'move': [f'{a}を午後に移して', f'{b}を午前に移して', f'{b}を夕方に移して', f'{a}を午前に移して', '最後の場所を午前に移して'],
        'swap': [f'{a}と{b}を入れ替えて', '1番目と2番目を入れ替えて', f'{a}を{b}と入れ替えて'],
        'keep_only': [f'{a}だけ残して', f'{b}だけ残して'],
        'lunch': ['お昼を軽くして', 'お昼を12時にして', 'お昼を早めにして'],
        'time': ['出発を10時にして', '15時までに帰りたい', '出発を遅くして', '30分早く出たい', '午前中だけにして', '午後を軽くして'],
    }


def _names(text: str) -> set[str]:
    """文に出る体験の名前（データの正式名と、括弧の前の短い名前）。"""
    folded = unicodedata.normalize('NFKC', text)
    found = set()
    for act in D.activities.values():
        for name in {act.name('ja'), re.split(r'[（(]', act.name('ja'))[0].strip(), act.name('en')}:
            if len(name) >= 4 and name in folded:
                found.add(act.id)
    return found


def _clock_set(payload) -> set[str]:
    out = set()
    for s in payload.slots:
        out |= {s.start, s.end}
    for leg in (payload.departure, payload.return_leg):
        if leg:
            out.add(leg.time)
    return {f'{int(x.split(":")[0]):02d}:{x.split(":")[1]}' for x in out}


def _stated_times(payload) -> set[str]:
    """プランの条件に残っている時刻（出発・終わりの指定、延ばした終わり、日の入り）。「帰りを15:00までにしました」は、この条件のこと。"""
    cond, day = payload.plan_state.conditions, payload.plan_state.day
    minutes = [cond.start_time.value, cond.end_time.value, day.evening_until]
    out = {f'{m // 60:02d}:{m % 60:02d}' for m in minutes if m}
    if payload.sunset:
        out.add(str(payload.sunset)[:5].rjust(5, '0'))
    return out


def reply_problems(shown, result, user_text: str) -> list[str]:
    """返事（change_note）が、返すプランの事実と合わない点。(1) 入れた・替えたと言う体験がプランに無い (2) 返すプランに無い時刻を、確定した事実として言う
    (3) 表示中のプランが消えた・空になった。"""
    problems = []
    before, after = set(activities(shown)), set(activities(result))
    if before and (result.status != 'ok' or not after):
        problems.append(f'プランが消えた: status={result.status}')
    note = result.change_note or ''
    if not note:
        return problems
    for sentence in re.split(r'(?<=[。.!？?])', note):
        if not sentence.strip():
            continue
        offering = bool(_OFFER.search(sentence))
        said = _names(sentence)
        if _DONE.search(sentence) and not offering:
            for aid in said:
                if aid not in before and aid not in after and aid not in _names(user_text):
                    problems.append(f'知らない体験を言っている: {D.activities[aid].name("ja")}｜{sentence}')
            for aid in said - before:
                if aid not in after and not re.search(r'外しました', sentence):
                    problems.append(f'入れたと言う体験がプランに無い: {D.activities[aid].name("ja")}｜{sentence}')
        if not offering and re.search(r'帰着|出発|終わり|帰り', sentence):
            known = _clock_set(result) | _clock_set(shown) | _stated_times(result) | {f'{int(h):02d}:{m}' for h, m in re.findall(r'(\d{1,2}):(\d{2})', user_text)}
            known |= {f'{int(h):02d}:00' for h in re.findall(r'(\d{1,2})時', unicodedata.normalize('NFKC', user_text))}
            for h, m in re.findall(r'(\d{1,2}):(\d{2})', sentence):
                if f'{int(h):02d}:{m}' not in known and not re.search(r'外して|入りません|収まらない', sentence):
                    problems.append(f'返すプランに無い時刻を言っている: {h}:{m}｜{sentence}')
    return problems


async def run_request(text: str, shown, weather, lang='ja'):
    """実際の入口（plan_day。LLM の引数は空）で 1 ターン流して、返すプランを返す。"""
    turn = PlanTurn(plan_state=shown.plan_state, plan_payload=shown.model_copy(deep=True), user_text=text, lang=lang, now=NOW, weather=weather)
    turn.prev_assistant = 'プランです。' if lang == 'ja' else 'Here is the plan.'
    return await run_plan_day(PlanDayArgs(), turn)
