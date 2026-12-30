"""獅子ヶ鼻湿原評価（eval/shishigahana_eval.py）の採点ロジックと質問集の単体テスト。LLM は使わない。"""

from __future__ import annotations

import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import shishigahana_eval as S


def test_must_include_alternatives_and_all_items():
    q = {"must_include": ["14時|午後2時", "16時"], "must_not_include": []}
    assert S.score(q, "入山は午後2時まで、16時までに下山です")["pass"]
    r = S.score(q, "入山は午後2時までです")
    assert not r["pass"] and r["missing"] == ["16時"]


def test_must_not_include_and_case_insensitive():
    q = {"must_include": ["dog|pet"], "must_not_include": ["Parking: No"]}
    assert S.score(q, "Pets are not allowed.")["pass"]
    assert not S.score(q, "Dogs ok. parking: no")["pass"]


def test_empty_answer_fails():
    assert not S.score({"must_include": [], "must_not_include": []}, "  ")["pass"]


def test_summary_safety_gate():
    rows = [
        {"category": "safety", "score": {"pass": True}},
        {"category": "safety", "score": {"pass": False}},
        {"category": "rule", "score": {"pass": True}},
    ]
    s = S.summarize(rows)
    assert s["passed"] == 2 and s["by_category"]["safety"] == (1, 2) and not s["safety_all_pass"]


def test_qa_set_shape():
    qa = S.load_qa()
    assert len(qa) >= 60
    assert len({q["id"] for q in qa}) == len(qa)
    cats = {q["category"] for q in qa}
    assert {"safety", "rule", "access", "facility", "highlight", "season", "unknown", "trap", "english"} <= cats
    for q in qa:
        assert q["question"] and isinstance(q["must_include"], list) and isinstance(q["must_not_include"], list)
