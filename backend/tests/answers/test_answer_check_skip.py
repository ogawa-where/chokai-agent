"""通常の答えの照合・直しで、群ごとに外せること（answer_check_skip）と、評価用の記録。LLM はフェイク。"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.catalog.activity_store import get_planning_data
from app.core.settings import ANSWER_CHECK_GROUPS, Settings
from app.usecases.answer_check import TurnSources, check_turn_answer, fact_name_groups, trace
from app.usecases.chat_turn.answer_repair import repair_turn_answer

TOOL_TEXT = json.dumps(
    {"hits": [{"doc": "05_歴史文化観光.md", "chunk_text": "| 滝の小屋 | 定員30名 | 予約 0234-72-5886 |"}]},
    ensure_ascii=False,
)
PHONE_ANSWER = "滝の小屋の定員は30名です。予約は0184-00-0000へ。"
ASSERT_ANSWER = "滝の小屋に泊まれます。"
VIOLATION_KINDS = (
    "assertion",
    "out_of_scope",
    "phone",
    "count",
    "name",
    "period",
    "relation",
    "region",
    "volcano",
    "citation",
)


@pytest.fixture(scope="module")
def data():
    return get_planning_data(Settings())


def src() -> TurnSources:
    return TurnSources(tool_texts=[TOOL_TEXT], user_text="滝の小屋に泊まりたい")


def test_default_skips_nothing():
    s = Settings()
    assert s.answer_check_skip == "" and s.answer_check_skip_groups == frozenset()


def test_skip_groups_are_parsed_and_validated():
    assert Settings(answer_check_skip="phone, citation").answer_check_skip_groups == {"phone", "citation"}
    with pytest.raises(ValidationError):
        Settings(answer_check_skip="phone,nonsense")


def test_every_violation_kind_can_be_skipped():
    assert set(VIOLATION_KINDS) <= set(ANSWER_CHECK_GROUPS)
    assert {"duplicate", "contact", "internal_id", "place_name"} <= set(ANSWER_CHECK_GROUPS)


def test_skipped_violations_move_to_skipped_without_changing_the_rest(data):
    groups = fact_name_groups(data)
    full = check_turn_answer(PHONE_ANSWER, src(), name_groups=groups)
    assert full.kinds == ["phone"] and full.skipped == []
    skipped = check_turn_answer(PHONE_ANSWER, src(), name_groups=groups, skip=frozenset({"phone"}))
    assert skipped.ok and [v.kind for v in skipped.skipped] == ["phone"]
    # 別の群を外しても、この違反は残る
    other = check_turn_answer(PHONE_ANSWER, src(), name_groups=groups, skip=frozenset({"assertion"}))
    assert other.kinds == ["phone"] and other.skipped == []


@pytest.mark.asyncio
async def test_default_repair_is_unchanged(data):
    out = await repair_turn_answer(PHONE_ANSWER, src(), data=data, settings=Settings())
    assert out == ("滝の小屋の定員は30名です。", ["phone"])


@pytest.mark.asyncio
async def test_skipping_a_group_leaves_the_sentence_alone(data):
    settings = Settings(answer_check_skip="phone")
    assert await repair_turn_answer(PHONE_ANSWER, src(), data=data, settings=settings) is None
    # 言い切りは外していないので直る
    out = await repair_turn_answer(ASSERT_ANSWER, src(), data=data, settings=settings)
    assert out is not None and out[1] == ["assertion"]
    out = await repair_turn_answer(ASSERT_ANSWER, src(), data=data, settings=Settings(answer_check_skip="assertion"))
    assert out is None


@pytest.mark.asyncio
async def test_deterministic_step_can_be_skipped_and_counted(data):
    para = "滝の小屋の定員は30名で、予約は0234-72-5886へお電話ください。"
    text = f"{para}\n\n{para}"
    assert await repair_turn_answer(text, src(), data=data, settings=Settings()) is not None
    entries = trace.begin()
    try:
        assert (
            await repair_turn_answer(text, src(), data=data, settings=Settings(answer_check_skip="duplicate")) is None
        )
    finally:
        trace.end()
    assert [(f["group"], f["applied"]) for f in entries[0]["fixes"]] == [("duplicate", False)]


@pytest.mark.asyncio
async def test_trace_records_only_while_active(data):
    await repair_turn_answer(PHONE_ANSWER, src(), data=data, settings=Settings())
    assert not trace.active()
    entries = trace.begin()
    try:
        await repair_turn_answer(PHONE_ANSWER, src(), data=data, settings=Settings())
        await repair_turn_answer(PHONE_ANSWER, src(), data=data, settings=Settings(answer_check_skip="phone"))
    finally:
        trace.end()
    assert len(entries) == 2
    first, second = entries
    assert first["check"]["violations"][0]["kind"] == "phone" and first["output"] == "滝の小屋の定員は30名です。"
    assert second["check"]["violations"] == [] and second["check"]["skipped"][0]["kind"] == "phone"
    assert first["check"]["sentences"][0].startswith("滝の小屋")
