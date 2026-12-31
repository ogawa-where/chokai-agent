"""「ナレッジに無い」と答えた点の裏取りに使う語・行・意味検索の組み立て（chat_turn/recheck.py が使う）。"""

from __future__ import annotations

import re
from typing import Any

from app.core.settings import Settings
from app.usecases.answers.knowledge_terms import (
    LISTING_HEADINGS,
    TERM_STOP,
    TOPIC_SYNONYMS,
    WIDE_TERMS,
    around,
    bigrams,
    corpus_sections,
    focus_terms,
)
from app.usecases.text import nfkc
from app.usecases.tools import ToolContext

# 「ナレッジに無い」と答えた点の裏取り（chat_turn がコードで1回だけ使う）
_RECHECK_STOP = TERM_STOP | {
    "ナレッジ",
    "資料",
    "手元",
    "記載",
    "記述",
    "明確",
    "規定",
    "一律",
    "対象",
    "専用",
    "公園",
    "全域",
    "一次情報",
    "問合",
    "問い合",
    "直接",
}


def recheck_topic_terms(question: str, absence: list[str], place_terms: list[str]) -> tuple[list[str], list[str]]:
    """裏取りで探す語（話題の言い換えの組。無ければ問いと「無い」と述べた文の名詞）と、grep に使う語。

    戻り値は（行の照合に使う語, grep に使う語）。場所の名前は話題の語にしない。
    """
    q = nfkc(question)
    a = nfkc("\n".join(absence))
    groups = [g for g in TOPIC_SYNONYMS if any(w in a for w in g if w not in WIDE_TERMS)]
    if not groups:
        groups = [g for g in TOPIC_SYNONYMS if any(w in q for w in g if w not in WIDE_TERMS)]
    if groups:
        terms = list(dict.fromkeys(w for g in groups for w in g))
    else:

        def nouns(text: str) -> list[str]:
            return [
                t
                for t in focus_terms(text)
                if t not in _RECHECK_STOP and not any(p in t or t in p for p in place_terms)
            ]

        qn = nouns(q)
        shared = [t for t in nouns(a) if t in qn]
        terms = (shared or qn)[:2]
    grep_terms = [t for t in terms if t not in WIDE_TERMS]
    if not place_terms:
        terms = grep_terms  # 場所が無いと「円」は広すぎる
    return terms, grep_terms


def _line_score(line: str, weights: tuple[set[str], set[str]]) -> int:
    grams = bigrams(line)
    return 2 * len(grams & weights[0]) + len(grams & weights[1])


def recheck_lines(
    settings: Settings,
    terms: list[str],
    place_terms: list[str],
    *,
    question: str,
    absence: list[str],
    already: str,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """話題の語を含む行のうち、このターンのツール結果に無いもの（場所があれば、その場所に触れた節の行だけ）。

    「無い」と述べた文の語を2倍、問いの語を1倍にして、語の重なりの多い順に limit 件。
    出典・未確認の一覧の節は使わない。
    """
    if not terms:
        return []
    weights = (bigrams("\n".join(absence)), bigrams(question))
    seen = nfkc(already)
    rows: list[tuple[int, int, dict[str, Any]]] = []
    for n, sec in enumerate(corpus_sections(settings)):
        if sec.heading_path and (
            sec.heading_path[0].strip() in LISTING_HEADINGS or any("未確認" in h for h in sec.heading_path)
        ):
            continue
        if not any(t in sec.text for t in terms):
            continue
        if place_terms and not any(p in sec.text or p in sec.doc or p in nfkc(sec.title) for p in place_terms):
            continue
        for raw in sec.lines:
            line = nfkc(raw).strip()
            if not line or line.startswith("#") or not any(t in line for t in terms):
                continue
            core = line.strip("|* ")[:60]
            if core and core in seen:
                continue  # このターンで既に返した行
            rows.append(
                (
                    -_line_score(line, weights),
                    n,
                    {"doc": sec.doc, "heading_path": list(sec.heading_path), "line": around(raw.strip(), terms)},
                )
            )
    rows.sort(key=lambda r: (r[0], r[1]))
    out: list[dict[str, Any]] = []
    for _score, _n, item in rows:
        if item not in out:
            out.append(item)
        if len(out) >= limit:
            break
    return out


def recheck_search_hits(
    ctx: ToolContext,
    question: str,
    terms: list[str],
    place_terms: list[str],
    *,
    already: str,
    limit: int = 2,
    window: int = 600,
) -> list[dict[str, Any]]:
    """問いそのままの意味検索のうち、話題の語を含み（場所があればその場所にも触れ）、まだ返していないもの。

    本文は話題の語のまわり window 字だけにする（このあとの生成の文脈を増やしすぎない）。
    """
    if not terms:
        return []
    result = ctx.get_store().search([question], top_k=ctx.settings.top_k_default)
    seen = nfkc(already)
    out: list[dict[str, Any]] = []
    for h in result.hits:
        text = nfkc(h.chunk_text)
        if not any(t in text for t in terms):
            continue
        where = text + nfkc(h.section_context or "") + h.doc + "".join(h.heading_path)
        if place_terms and not any(p in where for p in place_terms):
            continue
        core = re.sub(r"\s+", "", text)[:80]
        if core and core in re.sub(r"\s+", "", seen):
            continue
        pos = min((text.find(t) for t in terms if t in text), default=0)
        start = max(0, pos - window // 3)
        body = h.chunk_text[start : start + window]
        out.append(
            {
                "doc": h.doc,
                "heading_path": h.heading_path,
                "score": round(h.score, 4),
                "chunk_text": ("…" if start else "") + body + ("…" if start + window < len(h.chunk_text) else ""),
            }
        )
        if len(out) >= limit:
            break
    return out
