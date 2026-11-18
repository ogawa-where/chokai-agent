import csv

import pytest

from app.cli.export_experiment import write_csv


@pytest.mark.parametrize('value', ['=1', '+1', '-1', '@x', '\tx', '\nx', '\rx'])
def test_formula_strings_are_escaped(tmp_path, value):
    path = tmp_path / 'export.csv'
    write_csv(path, ['text', 'number'], [{'text': value, 'number': -2}])
    with path.open(encoding='utf-8-sig', newline='') as stream:
        assert list(csv.DictReader(stream)) == [{'text': "'" + value, 'number': '-2'}]
