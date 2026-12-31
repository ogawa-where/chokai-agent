"""検索して答えるターンは、前の返事と同じ文（事実）を落とさない。"""

import pytest

# 同じ話題の聞き直しで、前の返事と同じ事実の文を落として本文が消えない

FIRST = (
    "元滝伏流水は、秋田県にかほ市象潟町関にあります。現地には普通車21台・大型車9台の駐車場があり、"
    "そこから遊歩道約750mで滝に着きます。"
)
ABSENCE = "車での具体的な経路は、手元の資料では確認できませんでした。最新のアクセス情報は、にかほ市の公式情報でご確認ください。"


@pytest.mark.asyncio
async def test_a_repeated_question_keeps_the_facts_the_previous_reply_also_had():
    """検索して答えるターンで、前の返事と同じ文（事実）を「口癖」として落とさない（落とすと「確認できません」の 1 文だけになる）。"""
    from app.schemas.knowledge import SearchResult
    from app.usecases.planning.core.turn_args import PlanTurn
    from tests.support.chat_fakes import ScriptedChatModel, collect, only
    from tests.support.search_store_fakes import FakeStore, hit

    store = FakeStore(
        SearchResult(
            hits=[
                hit(
                    doc="04_主要景勝地.md",
                    heading=("元滝伏流水",),
                    text="元滝伏流水 駐車場 普通21台・大型9台。遊歩道約750m。",
                    context="",
                )
            ]
        )
    )
    step = {"tool_calls": [{"name": "search_knowledge", "args": {"queries": ["元滝伏流水 行き方"]}, "id": "c1"}]}
    llm = ScriptedChatModel(script=[step, {"content": FIRST + "\n\n" + ABSENCE}])
    msgs = [
        {"role": "user", "content": "元滝伏流水への行き方と駐車場は？"},
        {"role": "assistant", "content": FIRST},
        {"role": "user", "content": "元滝伏流水への行き方は？"},
    ]
    events = await collect(
        messages=msgs,
        llm=llm,
        store=store,
        plan_turn=PlanTurn(user_text="元滝伏流水への行き方は？", prev_assistant=FIRST),
    )
    text = "".join(t["text"] for t in only(events, "token"))
    for r in only(events, "answer_replace"):
        text = r["text"]
    assert "駐車場があり" in text and ABSENCE in text
