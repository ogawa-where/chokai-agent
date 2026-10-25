"""実データと、欠測を含む公表例による信頼性計算の検証。"""
from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
import shutil

import pytest

ROOT = Path(__file__).resolve().parents[2]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


checker = module('check_experience_tags')
reliability = module('experience_tags_alpha')
rules = module('experience_tag_rules')
sheets = module('make_experience_review_sheets')


def test_real_experience_data():
    assert checker.check(ROOT) == []


# Krippendorff (2011), Computing Krippendorff's Alpha-Reliability, §C p.4,
# and §D. Values transcribed from the author's published table:
# https://www.asc.upenn.edu/sites/default/files/2021-03/Computing%20Krippendorff%27s%20Alpha-Reliability.pdf
PUBLISHED = [
    [1, 2, 3, 3, 2, 1, 4, 1, 2, None, None, None],
    [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, None, 3],
    [None, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, None],
    [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, None],
]


@pytest.mark.parametrize(('level', 'expected'), [('nominal', .743), ('ordinal', .815), ('interval', .849)])
def test_published_krippendorff_example(level, expected):
    assert round(reliability.alpha(PUBLISHED, level), 3) == expected


@pytest.mark.parametrize('level', ['nominal', 'ordinal', 'interval'])
def test_perfect_agreement(level):
    assert reliability.alpha([[0, 1, 2], [0, 1, 2]], level) == 1.0
    assert reliability.alpha([[1, 1], [1, 1]], level) == 1.0


def test_missing_values_and_unpairable_units():
    assert reliability.alpha([[None, 1], [2, None]]) is None
    assert reliability.alpha([]) is None
    assert reliability.alpha([[0, 1, 2], [0, 2, 2]]) == reliability.alpha(
        [[0, 1, 2, 99], [0, 2, 2, None]])
    assert reliability.alpha([[float('nan'), 1, 2], [None, 1, 2]]) == 1
    with pytest.raises(ValueError):
        reliability.alpha([[0, 1], [0]])


def test_review_generation_and_join(tmp_path):
    paths = sheets.generate(ROOT, tmp_path)
    for path in paths:
        assert path.read_bytes().startswith(b'\xef\xbb\xbf')
    with paths[0].open(encoding='utf-8-sig', newline='') as f:
        review = list(csv.DictReader(f))
    with paths[1].open(encoding='utf-8-sig', newline='') as f:
        blind = list(csv.DictReader(f))
    assert len(review) == len(blind) == 456
    assert all(row['coder1_value'] == row['final_value'] == '' for row in review)
    assert all(row['coder2_value'] == '' for row in blind)
    assert not any('draft' in field for field in blind[0])
    records = reliability.read_reviews(paths)
    assert len(records) == 456
    assert reliability.report(records)['groups']['overall']['coder1_vs_coder2']['alpha'] is None
    with pytest.raises(FileExistsError):
        sheets.generate(ROOT, tmp_path)
    # Join on activity/dimension, independent of CSV row ordering; 0 is not missing.
    review[0]['coder1_value'] = '0'
    blind[0]['coder2_value'] = '0'
    for path, fields, rows in zip(paths, (sheets.REVIEW_FIELDS, sheets.BLIND_FIELDS), (review, list(reversed(blind)))):
        with path.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    result = reliability.report(reliability.read_reviews(paths))['groups']['overall']
    assert result['coder1_vs_coder2'] == {'n': 1, 'alpha': 1.0, 'exact_agreement': 1.0}
    assert result['draft_vs_coder1']['n'] == result['draft_vs_coder2']['n'] == 1


def test_rules_do_not_equate_driving_with_exercise():
    base = {'id': 'TEST', 'difficulty': 'L1', 'category': 'cycling_drive',
            'subcategory': '観光山岳道路', 'season_tags': ['snow']}
    assert rules.draft(base)['values']['move'] == 0
    assert rules.draft(base)['values']['unique'] == 1
    assert rules.draft({**base, 'subcategory': 'レンタサイクル'})['values']['move'] == 1
    assert rules.draft({**base, 'difficulty': 'L3'})['values']['move'] == 2
    assert rules.draft({**base, 'elevation_gain_m': 300})['values']['move'] == 2
    # Merely belonging to a narrative is insufficient without an established node.
    assert rules.draft({**base, 'season_tags': [], 'narrative_ids': ['NAR-0001']})['values']['unique'] == 0


def test_checker_rejects_invalid_content(tmp_path):
    shutil.copytree(ROOT / 'chokai_knowledge', tmp_path / 'chokai_knowledge')
    path = tmp_path / 'chokai_knowledge/data/experience_tags.json'
    tags = json.loads(path.read_text())
    entry = tags['activities']['ACT-0106']
    entry['why']['view'] = '存在しない引用xyz'
    entry['values']['learn'] = 2  # third central value
    entry['lines']['en'] = 'Visit 元滝 in 999999999.'
    entry['lines']['ja'] = '歩きます。見ます。感じます。'
    entry['reviewed_by'] = 'pending'
    path.write_text(json.dumps(tags, ensure_ascii=False))
    problems = checker.check(tmp_path)
    for expected in ('not verbatim', 'more than two', 'Japanese in', 'unsupported numbers', 'too long', 'reviewed_by'):
        assert any(expected in problem for problem in problems), (expected, problems)


def test_normalization_and_cited_numeric_scope():
    assert checker.normalize('３０ｍ\n 水') == '30m 水'
    assert checker.numbers('１,２３４m 2,150m') == {'1234', '2150'}
    assert checker.sentence_count('Walk 3.3 km. Look around.', 'en') == 2
    markdown = {'12': (ROOT / 'chokai_knowledge/12_提案システムのデータモデルと推奨ロジック.md').read_text()}
    passage = checker.resolve_source('NAR-0001#2', {}, markdown)
    assert '約10度' in passage
    assert '約16万' not in passage
