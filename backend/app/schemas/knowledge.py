"""ナレッジ検索ツールの入出力スキーマ（docs/03_tools_and_eval.md §2）。

依存の終点。全層から参照可、この層は何も import しない（R11）。
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class SearchHit(BaseModel):
    """search_knowledge の1ヒット（03編 §2.1）。"""

    doc: str = Field(description="編のファイル名（例: 06_水環境と湧水.md）")
    heading_path: list[str] = Field(
        default_factory=list,
        description="見出しパス（例: ['4. 主要湧水地', '4.3 丸池様']）。出典表示にそのまま使う",
    )
    chunk_text: str = Field(description="ヒットしたチャンク本文（C4のパンくずは除去済み）")
    section_context: str = Field(
        default="",
        description="所属セクション（###単位）の全文。上限あり、超過時はヒットチャンク中心に切出し",
    )
    truncated: bool = Field(default=False, description="section_context を切り出した場合 true")
    score: float = Field(description="密コサイン（RRF融合前）。no_hit 判定と同じ物差し")


class SearchResult(BaseModel):
    """search_knowledge の戻り値（03編 §2.1）。"""

    hits: list[SearchHit] = Field(default_factory=list)
    no_hit: bool = Field(default=False, description="全ヒットが閾値未満なら true（hits は空）")
    suggestion: str | None = Field(
        default=None, description="no_hit 時の代替行動の提案（grep_knowledge への切替など）"
    )
    low_hits: list[SearchHit] = Field(
        default_factory=list,
        description="no_hit のときの閾値未満の上位（usecases 層が low_confidence として返す。LLM には直接見せない）",
    )
    budget_remaining: int | None = Field(
        default=None,
        description=(
            "同一ターンのツール結果の残り文字数（03編 §3）。"
            "ターン状態を持つのは usecases 層のため、catalog 層は None のまま返す"
        ),
    )


class GrepMatch(BaseModel):
    """grep_knowledge の1マッチ（03編 §2.2）。"""

    doc: str
    heading_path: list[str] = Field(default_factory=list)
    line: str = Field(description="マッチした行そのもの")
    context: str = Field(description="マッチ行の前後（同一ブロック内、上限あり）")
    match_count_in_doc: int = Field(description="その編でのマッチ行数")


class GrepResult(BaseModel):
    """grep_knowledge の戻り値（03編 §2.2）。"""

    matches: list[GrepMatch] = Field(default_factory=list)
    total_matches: int = Field(default=0, description="全編でのマッチ行数（max_matches で切る前）")
    expanded_from: dict[str, str] | None = Field(
        default=None,
        description='エイリアス展開が発火した場合 {"入力": "滝ノ小屋", "展開": "滝の小屋"}',
    )


class KnowledgeSection(BaseModel):
    path: str
    heading: str
    text: str
