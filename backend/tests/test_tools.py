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


@pytest.fixture(scope="module")
def corpus_grep_store():
    from app.catalog.knowledge_store import KnowledgeStore

    return KnowledgeStore()


@pytest.mark.parametrize("pattern", ["Apon Nishihama", "apon nishihama", "APON NISHIHAMA"])
def test_grep_english_apon_alias_finds_actual_hours(corpus_grep_store, pattern):
    out = run_grep(ToolContext(store=corpus_grep_store), pattern=pattern, max_matches=20)
    assert out["expanded_from"]["展開"] == "あぽん西浜"
    assert any(m["doc"].startswith("08") and "あぽん西浜" in m["line"]
               and "6:00〜21:30" in m["line"] for m in out["matches"])


@pytest.mark.parametrize("pattern", ["アポン西浜", "あぽん西浜"])
def test_grep_kana_apon_finds_actual_hours(corpus_grep_store, pattern):
    out = run_grep(ToolContext(store=corpus_grep_store), pattern=pattern, max_matches=20)
    assert any(m["doc"].startswith("08") and "あぽん西浜" in m["line"]
               and "6:00〜21:30" in m["line"] for m in out["matches"])
    if pattern == "アポン西浜":
        assert out["expanded_from"]["展開"] == "あぽん西浜"
    else:
        assert out["expanded_from"] is None


def test_grep_non_alias_katakana_is_literal(corpus_grep_store):
    pattern = "サウナ"
    assert corpus_grep_store._expand_aliases(pattern) is None
    out = run_grep(ToolContext(store=corpus_grep_store), pattern=pattern, max_matches=20)
    assert out["expanded_from"] is None
    assert out["matches"]
    assert all(pattern in m["line"] for m in out["matches"])


@pytest.mark.parametrize("pattern, canonical", [
    ("Hokodate", "鉾立"),
    ("hokodate", "鉾立"),
    ("滝ノ小屋", "滝の小屋"),
    ("Nemunooka", "ねむの丘"),
])
def test_grep_alias_finds_corpus_lines(corpus_grep_store, pattern, canonical):
    out = run_grep(ToolContext(store=corpus_grep_store), pattern=pattern)
    assert out["expanded_from"]["展開"] == canonical
    assert any(canonical in m["line"] for m in out["matches"])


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


# --- 1本ずつの検索（場所の書かれていない質問の先の検索。placeless.py）---------------


class PerQueryStore(FakeStore):
    """クエリごとに違うヒットを返す。"""

    def __init__(self, by_query: dict[str, list[SearchHit]]):
        super().__init__()
        self.by_query = by_query

    def search(self, queries, top_k=None):
        self.search_calls.append((list(queries), top_k))
        hits = self.by_query.get(queries[0], [])
        return SearchResult(hits=hits[: top_k or 5], no_hit=not hits)


def test_per_query_search_interleaves_ranks_and_dedupes():
    shared = hit(doc="07_保全管理と防災・利用ルール.md", heading=("利用ルール",), text="共通のきまり")
    store = PerQueryStore({
        "Aのトイレ": [hit(doc="04_主要景勝地.md", heading=("A",), text="Aの1位"), shared,
                      hit(doc="04_主要景勝地.md", heading=("A",), text="Aの3位")],
        "Bのトイレ": [hit(doc="05_歴史文化観光.md", heading=("B",), text="Bの1位"), shared],
        "Cのトイレ": [],
    })
    ctx = ToolContext(settings=Settings(), store=store, per_query_top_k=2)
    out = run_search(ctx, queries=["Aのトイレ", "Bのトイレ", "Cのトイレ"])
    # 1本ずつ別に検索した（融合しない）
    assert [q for q, _ in store.search_calls] == [["Aのトイレ"], ["Bのトイレ"], ["Cのトイレ"]]
    # 順位ごとに交互（A1, B1, A2=共通）。共通のチャンクは1回だけ、各クエリ上位2件まで
    assert [h["chunk_text"] for h in out["hits"]] == ["Aの1位", "Bの1位", "共通のきまり"]
    assert out["no_hit"] is False and out["queries"] == ["Aのトイレ", "Bのトイレ", "Cのトイレ"]


def test_per_query_search_with_no_hits_reports_no_hit():
    ctx = ToolContext(settings=Settings(), store=PerQueryStore({}), per_query_top_k=2)
    out = run_search(ctx, queries=["Aのトイレ"])
    assert out["hits"] == [] and out["no_hit"] is True


# --- grep の並べ替え（46問 H02: 編の順の先頭8行に料金の行が入らなかった）-------------------


def _m(doc, line, heading=("本文",)):
    return GrepMatch(doc=doc, heading_path=list(heading), line=line, context="", match_count_in_doc=1)


H02_GREP = GrepResult(matches=[
    _m("01_公園概要.md", "| 県営鉾立山荘 | 638人 | 877人 |"),
    _m("01_公園概要.md", "- 指定管理者制度導入施設評価票 鉾立山荘 宿泊料金", heading=("出典",)),
    _m("05_歴史文化観光.md", "| 象潟口（鉾立） | 鉾立山荘の前から登る |"),
    _m("10_事業者ガイド受入体制.md", "| 鉾立山荘 | 宿泊。1泊2,200円。料金・定員の正本は05編 |"),
], total_matches=38)


def test_rank_grep_matches_puts_lines_with_the_question_terms_first():
    ranked = tools_mod.rank_grep_matches(list(H02_GREP.matches), "鉾立山荘",
                                         "鉾立山荘の宿泊料金を教えてください。")
    assert ranked[0].doc == "10_事業者ガイド受入体制.md"
    assert ranked[-1].heading_path == ["出典"]  # 出典の一覧の行は後ろ
    assert [m.line for m in ranked[1:3]] == [H02_GREP.matches[0].line, H02_GREP.matches[2].line]  # 同点は元の順


def test_grep_tool_reranks_with_the_users_question():
    from app.usecases.planning.core.turn_args import PlanTurn

    store = FakeStore(grep_result=H02_GREP)
    ctx = ToolContext(settings=Settings(), store=store,
                      plan_turn=PlanTurn(user_text="鉾立山荘の宿泊料金を教えてください。"))
    out = run_grep(ctx, pattern="鉾立山荘")
    assert store.grep_calls == [("鉾立山荘", Settings().grep_max_matches_limit)]  # 多めに取って切る
    assert out["matches"][0]["doc"] == "10_事業者ガイド受入体制.md"
    assert out["total_matches"] == 38


def test_grep_tool_without_a_question_keeps_the_store_order():
    store = FakeStore(grep_result=H02_GREP)
    out = run_grep(ToolContext(settings=Settings(), store=store), pattern="鉾立山荘")
    assert [m["line"] for m in out["matches"]] == [m.line for m in H02_GREP.matches]


def test_tiny_budget_still_returns_valid_json_with_the_doc():
    """予算の残りが少なくても JSON を途中で切らない（tool_end の docs・出典の材料が消えないように）。"""
    long_hit = hit(doc="01_公園概要.md", heading=("利用の状況",), text="鉾立山荘の設置目的は…" * 200,
                   context="")
    s = Settings()
    ctx = ToolContext(settings=s, store=FakeStore(SearchResult(hits=[long_hit])),
                      context_chars_used=s.turn_budget_chars - 100)
    with use_tool_context(ctx):
        raw = search_knowledge.invoke({"queries": ["鉾立山荘の宿泊料金"]})
    out = json.loads(raw)  # 壊れていない
    assert len(raw) <= 600
    assert out["hits"][0]["doc"] == "01_公園概要.md" and out["hits"][0]["chunk_text"].endswith("…")
    assert out["truncated_by_budget"] is True
