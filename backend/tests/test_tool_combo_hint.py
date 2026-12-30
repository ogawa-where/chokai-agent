"""Pure deterministic coverage for the first-result tool combination hint."""

import json
from pathlib import Path

import pytest

from app.usecases.chat_turn.prompt_blocks import tool_combo_hint

JA_SEARCH = "※ 雰囲気・景色などの説明は search_knowledge で補えます。"
JA_GREP = "※ 予約・料金・電話などの諸元は grep_knowledge で確かめられます。"
QUESTIONS = {
    row["id"]: row["question"]
    for line in (Path(__file__).resolve().parents[2] / "eval/e2e_extra.jsonl").read_text().splitlines()
    if (row := json.loads(line))["id"] in {"H01", "H02"}
}


@pytest.mark.parametrize("question", QUESTIONS.values())
def test_h_questions_after_grep(question):
    assert tool_combo_hint(question, ["grep_knowledge"], "ja") == JA_SEARCH


@pytest.mark.parametrize(
    "text,history",
    [
        ("元滝の駐車場は？", ["grep_knowledge"]),
        ("丸池様はどんな所？", ["search_knowledge"]),
        (QUESTIONS["H01"], ["grep_knowledge", "search_knowledge"]),
        (QUESTIONS["H02"], ["search_knowledge", "grep_knowledge"]),
        (QUESTIONS["H01"], ["plan_day"]),
        (QUESTIONS["H01"], ["plan_day", "grep_knowledge"]),
        (QUESTIONS["H01"], ["grep_knowledge", "plan_day"]),
        (QUESTIONS["H01"], ["grep_knowledge", "grep_knowledge"]),
        (QUESTIONS["H01"], ["scope_note", "grep_knowledge"]),
        ("知らない施設の料金は？", ["search_knowledge"]),
        (QUESTIONS["H01"], []),
    ],
)
def test_no_hint(text, history):
    assert tool_combo_hint(text, history, "ja") is None


@pytest.mark.parametrize("name", ["祓川ヒュッテ", "祓川山荘"])
def test_search_first_facility_details(name):
    assert tool_combo_hint(f"{name}の予約は？", ["search_knowledge"], "ja") == JA_GREP


def test_english_hints():
    assert tool_combo_hint("What's it like?", ["grep_knowledge"], "en") == (
        "Note: use search_knowledge for the descriptive part (atmosphere, scenery)."
    )
    assert tool_combo_hint("Haraikawa Hut reservation and atmosphere?", ["search_knowledge"], "en") == (
        "Note: use grep_knowledge for the facility details (reservation, price, phone)."
    )
