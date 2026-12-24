"""言語の一貫（実 LLM 確認 2026-12-14）：英語の発話のターンでツール結果の定型文が日本語だと、英語の答えの末尾に日本語を写す。"""
import asyncio

from langchain_core.messages import AIMessage

from app.usecases.chat_turn.agent_graph import force_answer_node


def _forced(lang):
    last = AIMessage(content="", tool_calls=[{"name": "search_knowledge", "args": {}, "id": "c1"}])
    out = asyncio.run(force_answer_node({"messages": [last]}, {"configurable": {"lang": lang}}))
    return out["messages"][0].content


def test_budget_tool_message_follows_the_answer_language():
    assert '検索の上限' in _forced('ja')
    english = _forced('en')
    assert 'search limit' in english and not any('぀' <= c <= 'ヿ' or '一' <= c <= '鿿' for c in english)
