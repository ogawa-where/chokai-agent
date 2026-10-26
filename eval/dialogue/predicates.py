"""対話試験設計書 §3.3・§5.1 の決定的な述語（アプリ・I/O への依存なし）。"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

JST = ZoneInfo('Asia/Tokyo')


def resolve_date(value, today=None):
    """§3.2 の相対日付。next は当日を含めない次の曜日。"""
    today = today or datetime.now(JST).date()
    if isinstance(today, datetime):
        today = today.astimezone(JST).date()
    if isinstance(today, str):
        today = date.fromisoformat(today)
    if value in (None, 'unset'):
        return None
    if isinstance(value, date):
        return value.isoformat()
    if re.fullmatch(r'\+\d+', value):
        return (today + timedelta(days=int(value))).isoformat()
    if value.startswith('next:'):
        wd = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'].index(value[5:].lower())
        return (today + timedelta(days=(wd - today.weekday()) % 7 or 7)).isoformat()
    return date.fromisoformat(value).isoformat()


def resolve_refs(value, plan=None, prev=None, *, today=None, activity_tags=None):
    """§3.2 の体験参照。未解決の参照は黙って通さない。"""
    if isinstance(value, dict):
        return {k: resolve_refs(v, plan, prev, today=today, activity_tags=activity_tags) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_refs(v, plan, prev, today=today, activity_tags=activity_tags) for v in value]
    if isinstance(value, str) and value.startswith('$date_chip.'):
        return (plan or {})['date_chips'][int(value.rsplit('.', 1)[1])]['id']
    if isinstance(value, str) and value.startswith('$date_id.'):
        return 'date:' + resolve_date(value[len('$date_id.'):], today)
    if isinstance(value, str) and value.startswith('$option.'):
        # 計画30：体験・関心の札の N 番目（action の value か chip_id）
        option = ((plan or {}).get('question') or {})['options'][int(value.rsplit('.', 1)[1])]
        action = option['action']
        return action.get('value') if action.get('value') is not None else action.get('chip_id')
    if value == '$avoid_prev_tag':
        return 'avoid:' + (activity_tags or {})[resolve_refs('$prev', plan, prev)][0]
    if value == '$prev':
        if prev is None:
            raise ValueError('$prev に対応する直前の参照がありません')
        return prev
    if isinstance(value, str) and value.startswith('$slot.'):
        _, slot, index = value.split('.')
        items = [s for s in (plan or {}).get('slots', []) if s.get('slot') == slot and s.get('activity_id')]
        return items[int(index)]['activity_id']
    return value


def unquoted(text):
    """引用内のデータ名を言語判定から除く（§5.1）。英単語の apostrophe は引用開始にしない。"""
    # 対話試験 2026-10-19：対のある curly quotes だけを除き、don't / don’t は残す。
    text = re.sub(r'“[^“”]*”', '', text)
    text = re.sub(r"(?<!\S)‘[^‘’]*’(?=$|[\s.,!?;:。、！？])", '', text)
    pairs = {'「': '」', '『': '』', '"': '"', "'": "'", '`': '`'}
    stack, out = [], []
    for i, ch in enumerate(text):
        if ch == "'" and i and i + 1 < len(text) and text[i-1].isalnum() and text[i+1].isalnum():
            if not stack:
                out.append(ch)
            continue
        if stack and ch == stack[-1]:
            stack.pop()
        elif ch in pairs:
            stack.append(pairs[ch])
        elif not stack:
            out.append(ch)
    return ''.join(out)


def answer_language(text):
    text = unquoted(text)
    ja = len(re.findall(r'[\u3040-\u30ff\u3400-\u9fff]', text))
    en = len(re.findall(r'[A-Za-z]', text))
    return 'ja' if ja and ja >= en else ('en' if en else None)


def _list(value):
    return value if isinstance(value, list) else [value]


def check(name, expected, record, *, today=None, prev=None):
    """単一述語の真偽。未知の述語は設定ミスとして失敗させる。"""
    p = record.get('plan') or {}
    st = p.get('plan_state') or {}
    conditions = st.get('conditions') or {}
    slots = p.get('slots', [])
    answer = record.get('answer', '')
    expected = resolve_refs(expected, record.get('prev_plan'), prev if prev is not None else record.get('prev_ref'), today=today, activity_tags=record.get('activity_tags'))
    if name == 'plan.status':
        # 一覧なら、どれか（計画33：天気しだいで no_plan が正直な答えになる日）
        return p.get('status', 'none') in expected if isinstance(expected, list) else p.get('status', 'none') == expected
    if name == 'plan.date':
        return p.get('date') == resolve_date(expected, today)
    if name in ('plan.start', 'plan.end'):
        return conditions.get(name[5:] + '_time', {}).get('value') == expected
    if name == 'plan.count_min':
        return all(sum(bool(s.get('activity_id')) and s.get('slot') == period for s in slots) >= count for period, count in expected.items())
    if name == 'plan.lunch_kind':
        return any(s.get('kind') == expected and s.get('lunch') for s in slots)
    if name == 'plan.day':
        return all(st.get('day', {}).get(key) == value for key, value in expected.items())
    if name == 'plan.count_increased':
        before = (record.get('prev_plan') or {}).get('slots', [])
        return sum(bool(s.get('activity_id')) and s.get('slot') == expected for s in slots) > sum(bool(s.get('activity_id')) and s.get('slot') == expected for s in before)
    if name == 'plan.slots_min':
        return len(slots) >= expected
    if name == 'plan.slots_max':
        return len(slots) <= expected
    if name == 'plan.slot_has_tag':
        return any((expected['slot'] == '*' or s.get('slot') == expected['slot']) and expected['tag'] in s.get('tags', s.get('interest_tags', record.get('activity_tags', {}).get(s.get('activity_id'), []))) for s in slots)
    if name in ('plan.dismissed_includes', 'plan.dismissed_excludes'):
        ids = [d.get('id', d.get('activity_id')) for d in st.get('dismissed', p.get('dismissed_items', []))]
        return all((v in ids) == (name == 'plan.dismissed_includes') for v in _list(expected))
    if name == 'plan.interest_liked':
        return all((st.get('interests', {}).get(tag) or {}).get('mean', 0) > 0
                   and not (st.get('interests', {}).get(tag) or {}).get('avoid', False)
                   for tag in _list(expected))
    if name == 'saved.count':
        return record.get('saved_count') == expected
    if name == 'http.statuses_include':
        return all(v in record.get('statuses', []) for v in _list(expected))
    if name == 'plan.pinned':
        return st.get('pinned', {}).get(expected['slot']) == expected['ref']
    if name == 'plan.pinned_any':
        return expected in st.get('pinned', {}).values()
    if name == 'plan.question_kind':
        return ((p.get('question') or {}).get('kind') or 'condition') == expected
    if name == 'plan.options_min':
        return len((p.get('question') or {}).get('options', [])) >= expected
    if name == 'plan.condition':
        return conditions.get(expected['key'], {}).get('value') == expected['value']
    if name in ('plan.party.party_size', 'plan.party.youngest', 'plan.party.has_75plus', 'plan.party.has_car', 'plan.party.pets', 'plan.party.wheelchair', 'plan.party.effort'):
        value = conditions.get(name.split('.')[-1], {}).get('value')
        return value not in (None, 'none') if expected == 'set' else value == expected
    if name == 'plan.assumption_inferred':
        return any(a.get('key') == expected['key'] and a.get('inferred') == expected.get('bool', expected.get('inferred', expected.get('value'))) for a in p.get('assumptions', []))
    if name == 'plan.chips_include':
        ids = [c['id'] for key in ('chips', 'date_chips', 'time_chips') for c in p.get(key, [])]
        return all(any(i.startswith(prefix) for i in ids) for prefix in _list(expected))
    if name == 'plan.date_chips_count':
        return len(p.get('date_chips', [])) == expected
    if name in ('plan.time_chips', 'plan.date_chips'):
        return bool(p.get(name[5:])) == expected
    if name == 'plan.suggest_new':
        return bool(p.get('suggest_new_conversation')) == expected
    if name in ('plan.change_note_regex', 'plan.notes_regex'):
        value = p.get('change_note') or '' if name == 'plan.change_note_regex' else '\n'.join(p.get('notes', []))
        return re.search(expected, value) is not None
    if name in ('no_rebuild', 'rebuild'):
        has_plan = any(e.get('event') == 'plan' for e in record.get('events', [])) or record.get('action_plan', False)
        old = (record.get('prev_plan') or {}).get('snapshot_id')
        new = record.get('snapshot_id')
        no = not has_plan or (old is not None and new == old)
        return (no if name == 'no_rebuild' else not no) == expected
    if name == 'answer.lang':
        return answer_language(answer) == expected
    if name in ('answer.regex', 'answer.not_regex'):
        matched = re.search(expected, answer) is not None
        return matched if name == 'answer.regex' else not matched
    if name == 'answer.has_citation':
        done = record.get('done') or {}
        if hasattr(done, 'model_dump'):
            done = done.model_dump()
        return bool(done.get('citations')) == expected
    if name == 'answer.replace_reasons_include':
        return all(v in record.get('replace_reasons', []) for v in _list(expected))
    if name in ('tools_any', 'tools_none'):
        tools = [t.get('tool', t.get('name')) if isinstance(t, dict) else t for t in record.get('tools', [])]
        found = any(v in tools for v in _list(expected))
        return found if name == 'tools_any' else not found
    if name == 'http.status':
        return record.get('status') == expected
    if name == 'event.kind_logged':
        return all(v in record.get('logged_kinds', []) for v in _list(expected))
    # 計画39：直し（体験の出入り・夕方・種類）
    if name in ('plan.has_activity', 'plan.lacks_activity'):
        ids = {s.get('activity_id') for s in slots if s.get('activity_id')}
        return all((v in ids) == (name == 'plan.has_activity') for v in _list(expected))
    if name == 'plan.after_sunset_has':
        return any(s.get('activity_id') == expected and s.get('after_sunset') for s in slots)
    if name == 'plan.has_tag_any':
        tags = record.get('activity_tags') or {}
        return any(set(_list(expected)) & set(tags.get(s.get('activity_id'), [])) for s in slots if s.get('activity_id'))
    if name == 'plan.activities_min':
        return sum(bool(s.get('activity_id')) for s in slots) >= expected
    raise ValueError(f'unknown predicate {name}')


def evaluate(expect, record, *, today=None, prev=None):
    """全述語の結果と診断を残す。壊れた期待値も採点失敗として記録する。"""
    verdicts = []
    for name, expected in expect.items():
        try:
            ok = bool(check(name, expected, record, today=today, prev=prev))
            reason = '' if ok else f'{name}: expected={expected!r}'
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            ok, reason = False, f'{name}: {exc}'
        verdicts.append({'predicate': name, 'passed': ok, 'reason': reason})
    return verdicts
