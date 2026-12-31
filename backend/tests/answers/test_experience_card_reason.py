"""カードの理由は記録した内容から作り、価値・見ごろ・関心の順にする"""

from datetime import date
from types import SimpleNamespace

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanState
from app.usecases.planning.write.experience import card_reason


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_reason_priority_and_grounding(lang):
    data = get_planning_data()
    original = next(iter(data.activities.values()))
    act = SimpleNamespace(
        id=original.id,
        primary_tag="water",
        season_tags=["autumn_leaves"],
        raw={"summary": {"ja": "記録された概要です。", "en": "Recorded summary."}},
        name=lambda language: "Recorded name" if language == "en" else "記録された名前",
    )
    line = (
        "展示で保護の取り組みを知れます。続きの文です。"
        if lang == "ja"
        else "Learn about conservation through exhibits. Another sentence."
    )
    ctx = SimpleNamespace(
        day=date(2026, 10, 25),
        data=SimpleNamespace(
            experience_lines={act.id: {lang: line}},
            value_tags={act.id: {"learn": 2}},
            value_labels=data.value_labels,
            tag_labels=data.tag_labels,
        ),
    )
    state = PlanState(chosen_values=["learn"])
    content = line.split("。")[0] if lang == "ja" else line.split(". ")[0]
    reason = card_reason(act, state, ctx, lang)
    assert content in reason
    assert ("知ること" if lang == "ja" else "learning") in reason
    assert "続き" not in reason and "Another" not in reason
    assert "イヌワシ" not in reason and "eagle" not in reason
    ctx.data.value_tags[act.id]["learn"] = 1
    reason = card_reason(act, state, ctx, lang)
    assert ("見ごろ" if lang == "ja" else "Now is the season") in reason
    act.season_tags = []
    reason = card_reason(act, state, ctx, lang)
    assert ("関心のある方へ" if lang == "ja" else "For an interest in") in reason
    assert content in reason
    ctx.data.experience_lines = {}
    assert ("記録された概要です" if lang == "ja" else "Recorded summary") in card_reason(act, state, ctx, lang)
    act.raw = {"summary": {"ja": "英訳のないデータです。"}}
    if lang == "en":
        assert "英訳" not in card_reason(act, state, ctx, lang)
        assert "Recorded name" in card_reason(act, state, ctx, lang)
