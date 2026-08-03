"""ツール（usecases層）の整形・既出置換・予算計算（03編 §2・§3）。LLM もモデルも使わない。"""
from __future__ import annotations

import json

import pytest

from app.core.settings import Settings
from app.schemas.knowledge import GrepMatch, GrepResult, SearchHit, SearchResult
from app.usecases import tools as tools_mod
from app.usecases.tools import (
    ToolContext,
    grep_knowledge,
    search_knowledge,
    use_tool_context,
)


class FakeStore:
    """crud 層の KnowledgeStore の代役（呼ばれた引数を記録するだけ）。"""

    def __init__(self, search_result: SearchResult | None = None,
                 grep_result: GrepResult | None = None):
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


def hit(doc="06_水環境と湧水.md", heading=("4. 主要湧水地", "4.3 丸池様"),
        text="丸池様は…", context="### 4.3 丸池様\n丸池様は…", score=0.91) -> SearchHit:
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


def run_grep(ctx: ToolContext, **kwargs) -> dict:
    with use_tool_context(ctx):
        return json.loads(grep_knowledge.invoke(kwargs))


# --- docstring（LLM が読む最重要テキスト）------------------------------------


def test_search_description_carries_the_query_rules():
    """03編 §2.1.1 の規約がツール定義文に入っていること。"""
    d = search_knowledge.description
    assert "1回目は1本だけ" in d
    assert "キーワードの羅列にしない" in d
    assert "固有名詞はユーザーの表記のまま残す" in d
    assert "1論点1クエリ" in d
    assert "直前の検索が外れたときだけ" in d
    assert "budget_remaining" in d


def test_grep_description_carries_the_spec():
    d = grep_knowledge.description
    assert "完全一致" in d
    assert "正規表現" in d
    assert "expanded_from" in d


def test_search_args_schema():
    schema = search_knowledge.args
    assert set(schema) == {"queries", "top_k"}
    assert set(grep_knowledge.args) == {"pattern", "max_matches"}


# --- 整形 --------------------------------------------------------------------


def test_search_returns_source_score_and_context():
    store = FakeStore(SearchResult(hits=[hit()]))
    out = run_search(ToolContext(store=store), queries=["丸池様の水が青い理由"])
    assert store.search_calls == [(["丸池様の水が青い理由"], 5)]
    (h,) = out["hits"]
    assert h["doc"] == "06_水環境と湧水.md"
    assert h["heading_path"] == ["4. 主要湧水地", "4.3 丸池様"]  # 出典表示にそのまま使う
    assert h["score"] == 0.91
    assert h["section_context"].startswith("### 4.3 丸池様")
    assert out["no_hit"] is False
    assert out["budget_remaining"] > 0


def test_search_no_hit_passes_suggestion_through():
    store = FakeStore(SearchResult(hits=[], no_hit=True, suggestion="grep_knowledge で『丸池様』を"))
    out = run_search(ToolContext(store=store), queries=["ありえない話題"])
    assert out["no_hit"] is True and out["hits"] == []
    assert "grep_knowledge" in out["suggestion"]


def test_grep_returns_line_context_and_expansion():
    store = FakeStore(grep_result=GrepResult(
        matches=[GrepMatch(doc="09_年間カレンダーと運行営業期間.md",
                           heading_path=["5. 山小屋の開設期間"],
                           line="| 祓川ヒュッテ | 通年（無人開放）|",
                           context="| 施設 | 期間 |\n| 祓川ヒュッテ | 通年（無人開放）|",
                           match_count_in_doc=3)],
        total_matches=12,
        expanded_from={"入力": "滝ノ小屋", "展開": "滝の小屋"},
    ))
    out = run_grep(ToolContext(store=store), pattern="滝ノ小屋")
    assert store.grep_calls == [("滝ノ小屋", 8)]  # 省略時は既定8で呼ぶ
    assert out["total_matches"] == 12
    assert out["expanded_from"]["展開"] == "滝の小屋"
    assert out["matches"][0]["match_count_in_doc"] == 3


# --- 既出チャンクの置換（03編 §3）--------------------------------------------


def test_seen_chunk_is_replaced_by_a_reference():
    store = FakeStore(SearchResult(hits=[hit()]))
    ctx = ToolContext(store=store)
    first = run_search(ctx, queries=["丸池様"])
    assert first["hits"][0]["chunk_text"] == "丸池様は…"
    assert len(ctx.seen_chunk_ids) == 1

    second = run_search(ctx, queries=["丸池様 青い"])
    assert second["hits"][0]["chunk_text"] == "(既出: 06_水環境と湧水.md > 4. 主要湧水地 > 4.3 丸池様)"
    assert "section_context" not in second["hits"][0]
    assert second["hits"][0]["score"] == 0.91  # 出典とスコアは残す


def test_different_chunks_of_the_same_section_are_not_deduped():
    store = FakeStore(SearchResult(hits=[hit(text="A"), hit(text="B")]))
    out = run_search(ToolContext(store=store), queries=["丸池様"])
    assert [h["chunk_text"] for h in out["hits"]] == ["A", "B"]


# --- 予算（03編 §3）----------------------------------------------------------


def test_retry_shrinks_top_k():
    store = FakeStore(SearchResult(hits=[hit()]))
    ctx = ToolContext(store=store, tool_call_count=1)  # 1回目
    run_search(ctx, queries=["丸池様"])
    ctx.tool_call_count = 2  # 同一ターンの2回目 → TOP_K_RETRY
    run_search(ctx, queries=["青い池"])
    assert [c[1] for c in store.search_calls] == [5, 3]


def test_explicit_top_k_wins():
    store = FakeStore(SearchResult(hits=[hit()]))
    run_search(ToolContext(store=store, tool_call_count=2), queries=["丸池様"], top_k=8)
    assert store.search_calls[0][1] == 8


def test_too_small_top_k_and_max_matches_are_ignored():
    """モデルが top_k=1 / max_matches=1 を渡して必要なヒットを落とす事故を防ぐ。"""
    store = FakeStore(SearchResult(hits=[hit()]), GrepResult(matches=[], total_matches=187))
    run_search(ToolContext(store=store), queries=["丸池様"], top_k=1)
    run_grep(ToolContext(store=store), pattern="遊佐鳥海観光協会", max_matches=1)
    assert store.search_calls[0][1] == 5  # 既定より小さい値は無視する
    assert store.grep_calls[0][1] == 8


def test_budget_remaining_decreases_and_bounds_the_result():
    settings = Settings(turn_context_budget_chars=12000)
    long_hit = hit(text="あ" * 4000, context="い" * 4000)
    store = FakeStore(SearchResult(hits=[long_hit]))
    ctx = ToolContext(settings=settings, store=store)
    text = None
    with use_tool_context(ctx):
        text = search_knowledge.invoke({"queries": ["長い"]})
    out = json.loads(text)
    assert len(text) <= settings.tool_result_max_chars  # 1回の戻り値の上限
    assert out["budget_remaining"] == 12000 - len(text)

    ctx.context_chars_used = 11800  # 残り200字
    tight_text = _invoke(ctx, ["再検索"])
    tight = json.loads(tight_text)
    assert tight["budget_remaining"] == max(0, 200 - len(tight_text))


def _invoke(ctx: ToolContext, queries: list[str]) -> str:
    with use_tool_context(ctx):
        return search_knowledge.invoke({"queries": queries})


def test_result_is_capped_even_with_many_hits():
    settings = Settings()
    hits = [hit(text="あ" * 900, context="い" * 900, score=0.9 - i / 100) for i in range(10)]
    store = FakeStore(SearchResult(hits=hits))
    with use_tool_context(ToolContext(settings=settings, store=store)):
        text = search_knowledge.invoke({"queries": ["多い"], "top_k": 10})
    assert len(text) <= settings.tool_result_max_chars
    out = json.loads(text)
    assert out["hits"][0]["chunk_text"].startswith("あ")  # 上位ヒットの本文は守る


def test_context_is_isolated_per_turn():
    store = FakeStore(SearchResult(hits=[hit()]))
    ctx = ToolContext(store=store)
    with use_tool_context(ctx):
        assert tools_mod.current_context() is ctx
    assert tools_mod._context.get() is None


@pytest.mark.parametrize("payload", [{"queries": []}, {"queries": ["  "]}])
def test_empty_queries_reach_the_store_untouched(payload):
    """空クエリの扱いは crud 層の責務（検索精度の実測済みロジック）に委ねる。"""
    store = FakeStore(SearchResult(hits=[], no_hit=True))
    out = run_search(ToolContext(store=store), **payload)
    assert out["no_hit"] is True
    assert store.search_calls
