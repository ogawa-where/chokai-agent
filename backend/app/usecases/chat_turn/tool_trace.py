"""ツール結果から tool_end イベントの要約と citations を作る。照合の根拠にする文字列の整形もここ。"""
from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import (
    ToolMessage,
)

from app.schemas.chat import (
    Citation,
    ToolEndEvent,
)

logger = logging.getLogger(__name__)


# ツール結果のうち、LLM 自身が書いた引数の写し（検索語など）。照合の根拠にしない
_ECHO_KEYS = ("queries", "pattern", "suggestion", "expanded_from", "reason", "instruction")


def grounding_text(text: str) -> str:
    """照合の根拠にするツール結果の文字列（クエリ・パターンの写しを除く）。

    search の結果は `queries` を写して返すため、「岩木山の登山」で検索すると、本文に無い
    「岩木山」がツール結果にあることになってしまう。
    """
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text
    if not isinstance(payload, dict):
        return text
    return json.dumps({k: v for k, v in payload.items() if k not in _ECHO_KEYS}, ensure_ascii=False)


# ツール結果 → tool_end / citations
# ---------------------------------------------------------------------------


def tool_output_text(output: Any) -> str:
    if isinstance(output, ToolMessage):
        return str(output.content)
    if isinstance(output, str):
        return output
    return ""


@dataclass
class ToolTrace:
    """ターン内でツールが返した出典（citations の材料）。"""

    pairs: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)

    def add(self, doc: str, heading_path: Sequence[str]) -> None:
        key = (doc, tuple(heading_path))
        if key not in self.pairs:
            self.pairs.append(key)


def summarize_tool_output(tool: str, run_id: str, output: Any, elapsed_ms: int,
                          trace: ToolTrace | None = None) -> ToolEndEvent:
    """ツール戻り値（JSON文字列）から tool_end のフィールドを作る（04編 §4.5-3）。"""
    event = ToolEndEvent(id=run_id, tool=tool, elapsed_ms=elapsed_ms)
    try:
        payload = json.loads(tool_output_text(output))
    except (json.JSONDecodeError, TypeError):
        event.no_hit = True
        return event
    if not isinstance(payload, dict):
        event.no_hit = True
        return event

    items = payload.get("hits")
    if items is None:
        items = payload.get("matches") or []
        event.total_matches = payload.get("total_matches", 0)
        event.expanded_from = payload.get("expanded_from")
        event.no_hit = not items
    else:
        event.no_hit = bool(payload.get("no_hit")) or not items
        scores = [h["score"] for h in items if isinstance(h.get("score"), (int, float))]
        event.top_score = max(scores) if scores else None
    event.hit_count = len(items)
    docs: list[str] = []
    for item in items:
        doc = item.get("doc")
        if not doc:
            continue
        if doc not in docs:
            docs.append(doc)
        if trace is not None:
            trace.add(doc, item.get("heading_path") or [])
    event.docs = docs
    return event


def _doc_mentioned(answer: str, doc: str) -> bool:
    """応答本文がその編に言及しているか（ファイル名・編名・「NN編」のいずれか）。"""
    if doc in answer:
        return True
    stem = doc.removesuffix(".md")
    number, _, title = stem.partition("_")
    if title and title in answer:
        return True
    if number.isdigit():
        forms = {f"{number}編", f"第{number}編", f"{int(number)}編", f"第{int(number)}編"}
        return any(f in answer for f in forms)
    return False


def extract_citations(answer: str, trace: ToolTrace, per_doc_limit: int = 5) -> list[Citation]:
    """「ツール結果の doc 集合 ∩ 本文中の編名マッチ」の機械抽出（04編 §4.5-4）。

    見出しまで本文に現れていればそれを、編名だけなら**その編の最上位ヒット**を出典にする
    （全ヒットを並べると「未確認・要検証事項」のような無関係な見出しが混ざるため）。
    """
    by_doc: dict[str, list[tuple[str, ...]]] = {}
    for doc, heading in trace.pairs:  # ヒット順（スコア降順）を保つ
        by_doc.setdefault(doc, []).append(heading)
    out: list[Citation] = []
    for doc, headings in by_doc.items():
        if not _doc_mentioned(answer, doc):
            continue
        named = [h for h in headings if h and any(part and part in answer for part in h)]
        for heading in (named[:per_doc_limit] or headings[:1]):
            out.append(Citation(doc=doc, heading_path=list(heading)))
    return out
