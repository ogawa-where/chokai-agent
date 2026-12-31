"""答えの照合の回帰集（LLM なし）。

data/answer_check_regression.jsonl は、開発者が書いた評価の質問への答えの記録から選んだ固定入力
（答えの本文・ツール結果・問い）と、そのときの照合・直しの出力。
期待する出力は「いまのコードの出力」を凍結したもの（回帰の検出用）で、正解ではない。
`synthetic` の行は、実在の答えの数字を 1 つ変えた number 群用の例。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.usecases.chat_turn.answer_repair import repair_turn_answer
from app.usecases.chat_turn.sources import turn_sources

DATA = Path(__file__).parent / "data" / "answer_check_regression.jsonl"
CASES = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]
OFF = Settings()
ON = Settings(answer_check_number=True)


class _NoLLM:
    async def ainvoke(self, *args, **kwargs):
        raise RuntimeError("no llm")


@pytest.fixture(scope="module")
def data():
    return get_planning_data(OFF)


async def _run(case: dict, settings: Settings, data):
    sources = turn_sources(case["tools"], case["question"], [{"role": "user", "content": case["question"]}], settings)
    out = await repair_turn_answer(case["text"], sources, data=data, rewrite_llm=_NoLLM(), settings=settings)
    return None if out is None else [out[0], out[1]]


def test_regression_set_is_small_and_covers_the_groups():
    assert 150 <= len(CASES) <= 300
    assert DATA.stat().st_size <= 1_000_000
    assert len({c["id"] for c in CASES}) == len(CASES)
    reasons = {r for c in CASES if c["expect"] for r in c["expect"][1]}
    assert {"assertion", "phone", "count", "citation", "relation", "region", "duplicate"} <= reasons
    assert sum(1 for c in CASES if c["expect"] is None) >= 50
    assert any(c["expect_number"] and "number" in c["expect_number"][1] for c in CASES)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
async def test_frozen_outputs_do_not_change(case, data):
    assert await _run(case, OFF, data) == case["expect"]
    assert await _run(case, ON, data) == case["expect_number"]
