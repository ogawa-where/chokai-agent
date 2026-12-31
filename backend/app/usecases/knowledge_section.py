"""出典の節（資料名と見出し）から本文を引く。routers/knowledge.py から使う。

routers は app.crud を直接 import しない決まり（tests/architecture/test_layering.py）なので、crud の節の探索をここで包んで渡す。
"""

from __future__ import annotations

from app.catalog.knowledge_store import KnowledgeStore, Section, find_section_indices


def find_section(
    store: KnowledgeStore, path: str, heading: str
) -> Section | None:  # store は KnowledgeStore（テストは chunks・sections だけの代役を渡す）
    """資料名と見出しに合う節がちょうど 1 つならそれを返す。0 件・複数なら None。"""
    indices = find_section_indices(store, path, heading)
    if len(indices) != 1:
        return None
    return store.sections[next(iter(indices))]
