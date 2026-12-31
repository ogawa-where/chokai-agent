"""データ辞書と書き出しの集計対象を照合する（DBは使わない）。"""

import ast
import re
from pathlib import Path


def test_export_event_kinds_match_data_dictionary():
    root = Path(__file__).resolve().parents[2]
    # 書き出し処理の import で不要な初期化をせず、定数だけを読む
    source = (root / "backend/app/usecases/records/experiment_export.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    kinds = next(
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "EVENT_KINDS" for target in node.targets)
    )
    document = (root / "docs/data-dictionary.md").read_text(encoding="utf-8")
    table = document.split("<!-- export-event-kinds:start -->")[1].split("<!-- export-event-kinds:end -->")[0]
    documented = re.findall(r"^\| `([^`]+)` \|", table, re.MULTILINE)
    assert len(documented) == len(set(documented))
    assert set(documented) == set(kinds)
