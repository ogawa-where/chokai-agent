"""知識検索ツールのテスト用の代役（呼ばれた引数を記録する検索ストアと、検索結果の見本）。"""

from __future__ import annotations

import json

from app.schemas.knowledge import GrepResult, SearchHit, SearchResult
from app.usecases.tools import ToolContext, search_knowledge, use_tool_context


class FakeStore:
    """crud 層の KnowledgeStore の代役（呼ばれた引数を記録するだけ）。"""

    def __init__(self, search_result: SearchResult | None = None, grep_result: GrepResult | None = None):
        self.search_result = search_result or SearchResult()
        self.grep_result = grep_result or GrepResult()
        self.search_calls: list[tuple[list[str], int | None]] = []
        self.grep_calls: list[tuple[str, int | None]] = []

    def search(self, queries, top_k=None):
        self.search_calls.append((list(queries), top_k))
        return self.search_result

    def grep(self, pattern, max_matches=None):
        self.grep_calls.append((pattern, max_matches))
        return self.grep_result


def hit(
    doc="06_水環境と湧水.md",
    heading=("4. 主要湧水地", "4.3 丸池様"),
    text="丸池様は…",
    context="### 4.3 丸池様\n丸池様は…",
    score=0.91,
) -> SearchHit:
    return SearchHit(
        doc=doc,
        heading_path=list(heading),
        chunk_text=text,
        section_context=context,
        truncated=False,
        score=score,
    )


def run_search(ctx: ToolContext, **kwargs) -> dict:
    with use_tool_context(ctx):
        return json.loads(search_knowledge.invoke(kwargs))
