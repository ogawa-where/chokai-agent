"""発話の地名 → 地域（plan_day.area_mention）の評価セット（eval/stage2/area_mention_set.jsonl、README §6.7）。

駅・道の駅・登山口・見どころ・かなとの混ぜ書き・並べた地名を含む。誤った地域に決めたものは0件であること。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.read.area_mentions import area_mention

SET = Path(__file__).resolve().parents[2] / "eval" / "stage2" / "area_mention_set.jsonl"
ROWS = [json.loads(x) for x in SET.read_text(encoding="utf-8").splitlines() if x.strip()] if SET.exists() else []


@pytest.mark.skipif(not ROWS, reason="eval/stage2/area_mention_set.jsonl が無い")
@pytest.mark.parametrize("row", ROWS, ids=[r["text"] for r in ROWS])
def test_area_mention_set(row):
    assert area_mention(row["text"], get_planning_data()) == row["area"]


def test_kana_pass_only_when_nothing_matched():
    """かなにしての照合は、漢字のままで地名が1つも当たらなかったときだけ（当たった発話の結果は変えない）。"""
    d = get_planning_data()
    assert area_mention("シシガ鼻湿原", d) == "kisakata_nakajimadai"
    assert area_mention("ししまい", d) is None and area_mention("はなが綺麗", d) is None
    assert area_mention("きさかたえき", d) == "kisakata_nakajimadai"  # 「さかた」の読みは入れない
