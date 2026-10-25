"""計画32 の被覆率の評価（eval/stage2/value_coverage.py）が動き続けることの確認（1日×2つの価値）。"""
import importlib.util
from datetime import date
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "eval" / "stage2" / "value_coverage.py"


def _load():
    spec = importlib.util.spec_from_file_location("value_coverage", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_value_coverage_small_grid():
    vc = _load()
    m = vc.run(dates=[date(2027, 5, 15)], visitors=[("view",), ("rest",), ("view", "rest")], progress=False)
    assert m["blocked_placed"] == 0
    assert set(m["overall"]) == {"view", "rest"} and set(m["pairs"]) == {"view,rest"}
    for r in m["overall"].values():
        assert r["n"] == 2
        for k in ("A", "B", "C"):
            assert r[k] is None or 0 <= r[k] <= r[f"{k}_ge1"] <= 1
            assert r[k] is None or r[k] <= r["ceiling"]
    pr = m["pairs"]["view,rest"]
    assert pr["A_all"] <= pr["A_any"] and pr["ceiling_all"] <= pr["ceiling_any"]
    assert "| view |" in vc.report(m)
