"""計画61台本の測定方針を検証する（モデル・アプリ起動不要）。

    backend/.venv/bin/python eval/dialogue/validate_explore61.py
"""
import json
from pathlib import Path

CLARIFICATIONS = {'それって何が変わるの？', 'どういう意味？', '雨が心配',
                  'What does that change?', 'What do you mean?', "I'm worried about rain"}


def validate(path=Path(__file__).with_name('explore61.jsonl')):  # noqa: B008 - 定義時に決まる定数パス
    cases = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    assert len(cases) >= 78
    assert len({c['id'] for c in cases}) == len(cases)
    turns = 0
    for case in cases:
        targets = []
        if case.get('entrance') in ('かな名指し', '別の札', 'another card'):
            # 計画61（計画58 の残り）：札を出すまでの準備のターンは既存の台本の形（values・keep_options）で書く
            turns += len(case['turns'])
            continue
        for i, turn in enumerate(case['turns']):
            context = f"{case['id']}:{i+1}"
            turns += 1
            expect = turn['expect']
            assert turn.get('hold'), context
            assert 'question.key' not in expect, context
            assert sum(k in turn for k in ('say', 'tap', 'act')) == 1, context
            if turn.get('until_key'):
                targets.append(turn['until_key'])
                assert turn['until_key'] == case['topic'], context
            if turn.get('say') in CLARIFICATIONS:
                assert 'question.not_repeat_prev' not in expect, context
                assert expect['turn.not_dead_end'] is True, context
                assert expect['answer.max_sentences'] == 3, context
                assert expect['answer.questions_max'] == 1, context
            elif i:
                assert expect.get('question.not_repeat_prev') is True, context
            if case['topic'] == 'entrance' and 'tap' in turn:
                assert 'key' not in turn['tap'], context
        if case['topic'] != 'entrance':
            assert targets == [case['topic']], case['id']
    return len(cases), turns


if __name__ == '__main__':
    cases, turns = validate()
    print(f'OK: {cases} scripts, {turns} turns')
