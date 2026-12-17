"""LLM に渡すツールの実装（usecases層 / 03編 §2）。

- `search_knowledge`: 意味検索（密＋疎ハイブリッド）
- `grep_knowledge`: 完全一致検索
- `scope_note`: 検索しないことの申告（実体なし。05編 §7.1 の tool_choice 強制の逃げ道）
- `plan_day`: 1日プランを組む（21編 §7.3。引数の照合と計画は usecases/planning/run/run_plan_day.py）

**この2つの docstring は本システムで最も重要なテキスト**である。LLM のツール選択と
引数生成はここだけを読んで行われる（03編 §2.1.1「規約の各条項の根拠」および
「ツール定義文の推敲が最も効率的な改善手段」）。文面を変える場合は 03編 §2.1.1 の
実文と同期させること。

ターン状態（既出チャンク・呼び出し回数・残り予算）は `ToolContext` を
contextvar で渡す。catalog 層（知識の検索）はターンを知らず（ステートレス）、LangGraph の
ノードがコンテキストを張る（03編 §3）。
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from langchain_core.tools import tool
from pydantic import BaseModel, Field, ValidationError

from app.catalog.knowledge_store import block_ranges, corpus_files, parse_sections
from app.core.settings import Settings, get_settings
from app.schemas.knowledge import SearchHit
from app.usecases.lang import EN, answer_language
from app.usecases.planning.core.turn_args import PLAN_DAY_SCHEMA, PlanDayArgs, PlanTurn
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.plan_summary import question_summary, summarize_payload
from app.usecases.prompts.answer import SCOPE_NOTE_INSTRUCTION
from app.usecases.text import nfkc

logger = logging.getLogger(__name__)

TOOL_ERROR_MESSAGE = "検索が一時的に失敗しました。別のツールや別の言い換えを試してください。"
# 閾値以上の一致が無く、閾値未満の上位を返すときの案内（low_confidence）
LOW_CONFIDENCE_SUGGESTION = (
    "一致の弱い候補です。質問に答えている記述だけを使い、無ければ言い換えて検索し直してください。"
)

# ---------------------------------------------------------------------------
# ツールコンテキスト（同一ターンの状態。03編 §3）
# ---------------------------------------------------------------------------


@dataclass
class ToolContext:
    """1ユーザーターンのあいだ共有される状態。

    - `seen_chunk_ids`: 既出チャンクの重複排除（本文を再送せず参照に置換）
    - `tool_call_count`: 実行中の呼び出しが同一ターンの何回目か（1始まり）。
      2回目以降は top_k 既定を縮小する（03編 §3）
    - `context_chars_used`: ツール結果として既に LLM へ渡した累積文字数
    """

    settings: Settings = field(default_factory=get_settings)
    store: Any | None = None  # KnowledgeStore（テストで差し替え可能にするため型は緩く持つ）
    seen_chunk_ids: set[str] = field(default_factory=set)
    tool_call_count: int = 0
    context_chars_used: int = 0
    errors: list[str] = field(default_factory=list)  # 例外を出したツール名（ループ側が連続失敗を見る）
    # 21編 §7.1: plan_day の入出力（受け取った状態・最新の発話・組んだプラン）。ターン全体で共有
    plan_turn: PlanTurn | None = None
    # >0 なら search_knowledge は queries を1本ずつ別に検索し、各上位この件数をまとめて返す
    # （場所の書かれていない質問でコードが先に呼ぶとき。LLM には見せない。placeless.py）
    per_query_top_k: int = 0
    season_given: bool = False  # その時期の体験の一覧（season_hint）を、このターンの検索結果に付けたか

    @property
    def budget_remaining(self) -> int:
        return max(0, self.settings.turn_budget_chars - self.context_chars_used)

    @property
    def is_retry(self) -> bool:
        """同一ターン2回目以降のツール呼び出しか（top_k 縮小の判定）。"""
        return self.tool_call_count > 1

    def get_store(self):
        if self.store is None:
            from app.core.startup import get_knowledge_store

            self.store = get_knowledge_store()
        return self.store


_context: contextvars.ContextVar[ToolContext | None] = contextvars.ContextVar(
    "chokai_tool_context", default=None
)


@contextmanager
def use_tool_context(ctx: ToolContext) -> Iterator[ToolContext]:
    """ツール実行のあいだ、ターン状態を有効にする。"""
    token = _context.set(ctx)
    try:
        yield ctx
    finally:
        _context.reset(token)


def current_context() -> ToolContext:
    """有効なコンテキストを返す。無ければ使い捨てのコンテキストを作る（単体実行・テスト用）。"""
    ctx = _context.get()
    if ctx is None:
        ctx = ToolContext()
        _context.set(ctx)
    return ctx


# ---------------------------------------------------------------------------
# 整形ヘルパ
# ---------------------------------------------------------------------------


def chunk_id(hit: SearchHit) -> str:
    """チャンクの同一性キー（既出判定用）。catalog 層は id を持たないのでここで導出する。"""
    raw = f"{hit.doc}|{'>'.join(hit.heading_path)}|{hit.chunk_text}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def source_label(doc: str, heading_path: list[str]) -> str:
    """出典表示（編 > 見出し）。"""
    return " > ".join([doc, *heading_path])


def _encode(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _fit(payload: dict, items_key: str, limit: int) -> str:
    """戻り値を上限内に収める（03編 §3「1回の戻り値は最大約6,000字」）。

    削る順序: ①末尾の項目から長い補助テキストを短縮 → ②それでも超えたら末尾の項目を落とす。
    上位ヒットの本文は最後まで残す（中間位置の劣化を避けるため、先頭を優先して守る）。
    """
    text = _encode(payload)
    if len(text) <= limit:
        return text
    items: list[dict] = payload.get(items_key) or []
    for key, keep in (("section_context", 400), ("context", 300), ("section_context", 0)):
        for item in reversed(items):
            value = item.get(key)
            if not value:
                continue
            item[key] = (value[:keep] + "…") if keep else None
            if item[key] is None:
                item.pop(key, None)
            text = _encode(payload)
            if len(text) <= limit:
                return text
    while len(items) > 1 and len(text) > limit:
        items.pop()
        payload["truncated_by_budget"] = True
        text = _encode(payload)
    # 残り1件でも超える（予算の残りが少ない）→ その本文を縮める。JSON の途中で切ると、LLM には
    # 壊れた結果、tool_end には「該当なし」、出典の材料からは編が消える（実測: 46問 H02 の3回目の検索）
    for key in ("chunk_text", "line", "context"):
        for _ in range(4):
            if len(text) <= limit or not items or not isinstance(items[0].get(key), str) \
                    or not items[0][key]:
                break
            value = items[0][key].rstrip("…")
            items[0][key] = value[: max(0, len(value) - (len(text) - limit) - 8)] + "…"
            payload["truncated_by_budget"] = True
            text = _encode(payload)
    if len(text) > limit and items:
        items.clear()
        payload["truncated_by_budget"] = True
        text = _encode(payload)
    return text if len(text) <= limit else text[:limit]


def _finalize(payload: dict, items_key: str, ctx: ToolContext) -> str:
    """上限に収めたうえで budget_remaining を実値に差し替える（03編 §3）。"""
    limit = max(600, min(ctx.settings.tool_result_max_chars, ctx.budget_remaining))
    if ctx.plan_turn and (ctx.plan_turn.lang == "en" or (ctx.plan_turn.user_text and answer_language(ctx.plan_turn.user_text) == EN)):
        from app.catalog.activity_store import get_planning_data
        data = get_planning_data(ctx.settings)
        # 引用本文を保ち、同じヒットにある名前の英訳を添える。予算内で送る。
        for item in payload.get(items_key, []):
            source = json.dumps(item, ensure_ascii=False)
            names = {a.title: a.name("en") for a in data.activities.values() if a.title in source}
            names.update({s.name: s.display_name("en") for s in data.sites.values() if s.name in source})
            if names:
                item["english_names"] = names
    payload["budget_remaining"] = 0
    text = _fit(payload, items_key, limit - 16)  # 残量の桁が増えるぶんを空けておく
    for _ in range(3):  # budget_remaining は自分自身の長さに影響するので数回で収束させる
        remaining = max(0, ctx.budget_remaining - len(text))
        if payload["budget_remaining"] == remaining:
            break
        payload["budget_remaining"] = remaining
        text = _encode(payload)
    return text


# ---------------------------------------------------------------------------
# 語の取りこぼしの補い（21編 §17。獅子ヶ鼻湿原のトイレの調査）
# ---------------------------------------------------------------------------

# 漢字の連続（「ヶ」「ノ」をはさむ地名を含む）とカタカナの連続
_TERM = re.compile(r"[一-龯々〆]+(?:[ヶヵケノ][一-龯々〆]+)*|[ァ-ヺー]{2,}")
# 問いの言い回しで、本文に無くてもよい語（これを「取りこぼし」とみなさない）
_TERM_STOP = {
    "施設", "場所", "有無", "方法", "情報", "設置", "周辺", "近く", "利用", "可能", "状況", "内容", "一覧",
    "理由", "必要", "確認", "詳細", "案内", "様子", "特徴", "時期", "季節", "子供", "子連", "家族", "最新",
}


def focus_terms(query: str) -> list[str]:
    """クエリの名詞らしい語（2字以上の漢字・カタカナの連続。言い回しの語は除く）。"""
    out: list[str] = []
    for t in _TERM.findall(nfkc(query)):
        if len(t) >= 2 and t not in _TERM_STOP and t not in out:
            out.append(t)
    return out


def _has_line_with_all(text: str, terms: list[str]) -> bool:
    return any(all(t in line for t in terms) for line in nfkc(text).splitlines())


def _known_names() -> frozenset[str]:
    """場所・施設の名前（answer_check の名前の組。aliases.json と site_geo.json の場所名）。"""
    global _NAMES
    if _NAMES is None:
        try:
            from app.catalog.activity_store import get_planning_data
            from app.usecases.answer_check import fact_name_groups

            _NAMES = frozenset(n for g in fact_name_groups(get_planning_data()) for n in g)
        except Exception:  # 名前が読めなければ繰り上げをしない
            logger.exception("場所・施設の名前を読めなかった（検索の繰り上げをしない）")
            _NAMES = frozenset()
    return _NAMES


_NAMES: frozenset[str] | None = None


def _subject(terms: list[str]) -> str | None:
    """クエリの主題＝場所・施設の名前の語（「獅子ヶ鼻湿原」「祓川山荘」）。無ければ None。"""
    names = _known_names()
    for t in terms:
        if t in names or any(len(n) >= 3 and n in t for n in names):
            return t
    return None


def _uncovered_pairs(hits: list[SearchHit], queries: list[str]) -> list[list[str]]:
    """クエリの主題（場所・施設の名前）とほかの語の組のうち、上位のどの行にもそろって現れない組。

    主題が場所・施設の名前でないクエリ（「鳥海山の噴火の回数」）は対象にしない。
    """
    out: list[list[str]] = []
    for q in queries:
        terms = focus_terms(q)
        subject = _subject(terms)
        if subject is None:
            continue
        for t in terms:
            if t == subject:
                continue
            pair = [subject, t]
            if pair not in out and not any(_has_line_with_all(h.chunk_text, pair) for h in hits):
                out.append(pair)
    return out


def needs_coverage(hits: list[SearchHit], queries: list[str]) -> bool:
    """主題とほかの語が、どのヒットの行にもそろって現れない組があるか。"""
    return bool(_uncovered_pairs(hits, queries))


def promote_covering_hit(hits: list[SearchHit], k: int, queries: list[str]) -> list[SearchHit]:
    """上位 k 件の**どの行にも**「主題＋ほかの語」がそろって現れないとき、k+1 位以下でそろう行を
    持つヒットを1件だけ k 位に入れる（k 件のまま。文脈の量は変えない）。

    実測: 「獅子ヶ鼻湿原のトイレ」の唯一の記述（11編 3.4 の1文）は言い回しによって5〜8位になり、
    5位に入らない回は 08編の表（トイレ・駐車場の列にトイレの記載が無い）だけを見て
    「確認できませんでした」と答えていた。語が2つ以上のクエリだけを対象にする。
    """
    if len(hits) <= k:
        return hits
    top, rest = hits[:k], hits[k:]
    for pair in _uncovered_pairs(top, queries):
        for h in rest:
            if _has_line_with_all(h.chunk_text, pair):
                logger.info("search_knowledge: 語のそろう行を持つヒットを繰り上げた terms=%s doc=%s", pair, h.doc)
                return [*top[:-1], h]
    return top


# 出典・未確認の一覧の節（grep の行としては根拠になりにくい。並べ替えで後ろへ）
_LISTING_HEADINGS = ("出典", "参考文献", "参考資料", "未確認・要検証事項", "変更履歴")


def _bigrams(text: str) -> set[str]:
    out: set[str] = set()
    for run in _TERM.findall(nfkc(text)):
        out |= {run[i:i + 2] for i in range(len(run) - 1)}
    return out


def rank_grep_matches(matches: list, pattern: str, question: str) -> list:
    """grep の一致行を、利用者の問いの語（pattern 以外の漢字・カタカナの2字組）を多く含む順に並べる。

    同点は元の順（編・行の順）。出典・未確認の一覧の節の行は後ろへ。問いに pattern 以外の語が
    無ければ元の順のまま（出典の節だけ後ろへ）。
    """
    terms = _bigrams(question) - _bigrams(pattern)

    def key(im):
        i, m = im
        listing = bool(m.heading_path) and m.heading_path[0].strip() in _LISTING_HEADINGS
        line = nfkc(m.line)
        return (listing, -sum(1 for t in terms if t in line), i)

    return [m for _, m in sorted(enumerate(matches), key=key)]


# ---------------------------------------------------------------------------
# 「ナレッジに無い」と答えた点の裏取り（fact_audit S005・E02。chat_turn がコードで1回だけ使う）
# ---------------------------------------------------------------------------
# 設備・きまりの話題の言い換え（どれかが問い・「無い」と述べた文にあれば、組の語すべてで探す）。
# 「円」は1字で広すぎるので、話題を見つけるのには使わず、場所の決まった問いの行の照合だけに使う
TOPIC_SYNONYMS: tuple[tuple[str, ...], ...] = (
    ("喫煙", "禁煙", "タバコ", "たばこ", "煙草"),
    ("料金", "ガイド料", "円"),
    ("トイレ", "便所"),
    ("駐車場", "駐車"),
    ("犬", "ペット"),
    ("飲み水", "飲料水", "水道"),
)
_WIDE_TERMS = {"円"}
_RECHECK_STOP = _TERM_STOP | {"ナレッジ", "資料", "手元", "記載", "記述", "明確", "規定", "一律", "対象", "専用", "公園", "全域",
                              "一次情報", "問合", "問い合", "直接"}


@dataclass(frozen=True)
class CorpusSection:
    doc: str
    heading_path: tuple[str, ...]
    title: str  # 編の題（# の行）
    lines: tuple[str, ...]
    text: str  # NFKC にした節の本文


def _corpus_sections_cached(key: tuple[tuple[str, float], ...]) -> tuple[CorpusSection, ...]:
    from pathlib import Path


    out: list[CorpusSection] = []
    for path, _mtime in key:
        p = Path(path)
        try:
            first = next((l for l in p.read_text(encoding="utf-8").splitlines() if l.startswith("# ")), "")
            sections = parse_sections(p)
        except OSError:
            continue
        for sec in sections:
            hp = tuple(x for x in (sec.h2, sec.h3) if x)
            out.append(CorpusSection(sec.doc, hp, first[2:].strip(), tuple(sec.lines),
                                     nfkc("\n".join(sec.lines))))
    return tuple(out)


_corpus_cache: dict[tuple, tuple[CorpusSection, ...]] = {}


def corpus_sections(settings: Settings) -> tuple[CorpusSection, ...]:
    """ナレッジの節（###・## 単位。検索と同じ編の範囲）。ファイルの更新時刻が変われば読み直す。"""

    key = tuple((str(p), p.stat().st_mtime) for p in corpus_files(settings))
    if key not in _corpus_cache:
        _corpus_cache.clear()
        _corpus_cache[key] = _corpus_sections_cached(key)
    return _corpus_cache[key]


def recheck_topic_terms(question: str, absence: list[str], place_terms: list[str]) -> tuple[list[str], list[str]]:
    """裏取りで探す語（話題の言い換えの組。無ければ問いと「無い」と述べた文の名詞）と、grep に使う語。

    戻り値は（行の照合に使う語, grep に使う語）。場所の名前は話題の語にしない。
    """
    q = nfkc(question)
    a = nfkc("\n".join(absence))
    groups = [g for g in TOPIC_SYNONYMS if any(w in a for w in g if w not in _WIDE_TERMS)]
    if not groups:
        groups = [g for g in TOPIC_SYNONYMS if any(w in q for w in g if w not in _WIDE_TERMS)]
    if groups:
        terms = list(dict.fromkeys(w for g in groups for w in g))
    else:
        def nouns(text: str) -> list[str]:
            return [t for t in focus_terms(text) if t not in _RECHECK_STOP
                    and not any(p in t or t in p for p in place_terms)]
        qn = nouns(q)
        shared = [t for t in nouns(a) if t in qn]
        terms = (shared or qn)[:2]
    grep_terms = [t for t in terms if t not in _WIDE_TERMS]
    if not place_terms:
        terms = grep_terms  # 場所が無いと「円」は広すぎる
    return terms, grep_terms


def _line_score(line: str, weights: tuple[set[str], set[str]]) -> int:
    grams = _bigrams(line)
    return 2 * len(grams & weights[0]) + len(grams & weights[1])


def _around(text: str, terms: list[str], width: int = 280) -> str:
    """長い行は、最初に出る話題の語のまわり width 字だけにする。"""
    if len(text) <= width:
        return text
    pos = min((text.find(t) for t in terms if t in text), default=0)
    start = max(0, min(pos - width // 3, len(text) - width))
    return ("…" if start else "") + text[start:start + width] + ("…" if start + width < len(text) else "")


def recheck_lines(settings: Settings, terms: list[str], place_terms: list[str], *, question: str,
                  absence: list[str], already: str, limit: int = 6) -> list[dict[str, Any]]:
    """話題の語を含む行のうち、このターンのツール結果に無いもの（場所があれば、その場所に触れた節の行だけ）。

    「無い」と述べた文の語を2倍、問いの語を1倍にして、語の重なりの多い順に limit 件。
    出典・未確認の一覧の節は使わない。
    """
    if not terms:
        return []
    weights = (_bigrams("\n".join(absence)), _bigrams(question))
    seen = nfkc(already)
    rows: list[tuple[int, int, dict[str, Any]]] = []
    for n, sec in enumerate(corpus_sections(settings)):
        if sec.heading_path and (sec.heading_path[0].strip() in _LISTING_HEADINGS
                                 or any("未確認" in h for h in sec.heading_path)):
            continue
        if not any(t in sec.text for t in terms):
            continue
        if place_terms and not any(p in sec.text or p in sec.doc or p in nfkc(sec.title)
                                   for p in place_terms):
            continue
        for raw in sec.lines:
            line = nfkc(raw).strip()
            if not line or line.startswith("#") or not any(t in line for t in terms):
                continue
            core = line.strip("|* ")[:60]
            if core and core in seen:
                continue  # このターンで既に返した行
            rows.append((-_line_score(line, weights), n, {
                "doc": sec.doc, "heading_path": list(sec.heading_path), "line": _around(raw.strip(), terms)}))
    rows.sort(key=lambda r: (r[0], r[1]))
    out: list[dict[str, Any]] = []
    for _score, _n, item in rows:
        if item not in out:
            out.append(item)
        if len(out) >= limit:
            break
    return out


def recheck_search_hits(ctx: ToolContext, question: str, terms: list[str], place_terms: list[str], *,
                        already: str, limit: int = 2, window: int = 600) -> list[dict[str, Any]]:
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
        body = h.chunk_text[start:start + window]
        out.append({"doc": h.doc, "heading_path": h.heading_path, "score": round(h.score, 4),
                    "chunk_text": ("…" if start else "") + body + ("…" if start + window < len(h.chunk_text) else "")})
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# 引数スキーマ
# ---------------------------------------------------------------------------


class SearchKnowledgeArgs(BaseModel):
    queries: list[str] = Field(
        description=(
            "検索クエリ。1〜3本。通常は1本。直前の検索が外れたときだけ、"
            "語彙を変えた言い換えを2〜3本入れる（配列内は融合されるので同じ論点の言い換えのみ）"
        )
    )
    top_k: int | None = Field(
        default=None, description="返すヒット数。既定5、最大10。**省略する**（既定より小さい値は無視される）"
    )


class GrepKnowledgeArgs(BaseModel):
    pattern: str = Field(
        description="ナレッジ本文にそのまま現れるはずの文字列（固有名詞・法令名・番号など）。正規表現は不可"
    )
    max_matches: int | None = Field(
        default=None,
        description="返すマッチ行数。既定8、最大20。**省略する**（既定より小さい値は無視される）",
    )


class ScopeNoteArgs(BaseModel):
    reason: str = Field(
        description="検索しない理由を一言で（例:「挨拶」「鳥海国定公園と無関係な話題」）"
    )


def _retrieve(ctx: ToolContext, queries: list[str], top_k: int):
    """ストアの検索＋語の取りこぼしの補い（promote_covering_hit）。SearchResult を返す。"""
    settings = ctx.settings
    result = ctx.get_store().search(list(queries), top_k=top_k)
    pool = settings.search_promote_pool
    if not result.no_hit and pool > top_k and needs_coverage(result.hits, list(queries)):
        deeper = ctx.get_store().search(list(queries), top_k=pool)
        picked = promote_covering_hit(list(deeper.hits), top_k, list(queries))
        if picked and picked[-1] not in result.hits:
            result = result.model_copy(update={"hits": [*result.hits[: top_k - 1], picked[-1]]})
    return result


# ---------------------------------------------------------------------------
# 珍しい語の取りこぼしの補い（eval/stage2/fail64_analysis.md 3章 a）
# ---------------------------------------------------------------------------
# 15編 8.1 の表の1行（「喫煙｜森の中は禁煙」）のような短い記述は意味ベクトルが弱く、問いに語があっても
# 上位に出ない（S005 は「喫煙」で2回検索して15編0件）。問い・クエリの内容語のうち、ナレッジの
# 少数の編（search_rare_term_max_docs 以下）にしか出ない語は、その語を含む節を1件、結果に入れる。

_KANJI_OR_KATA = re.compile(r"[一-龯々〆ァ-ヺ]")
_KANJI_RUN = re.compile(r"[一-龯々〆]")
_KATA_RUN = re.compile(r"[ァ-ヺー]")
_HIRA_CHAR = re.compile(r"[ぁ-ゖ]")
_RARE_EDGE = set("のはがをにへとでもやかよねさ")
_RARE_FOLLOW = set("のはがをにへとでもや")
_VERB_END = re.compile(r"[一-龯々〆][ぁ-ゖ]*[るうくすつむぶぬいた]$")  # 動詞・形容詞（「訪れる」「近い」）
_RARE_INNER = re.compile(r"[のはがをにでへ]")  # 語の中の助詞（「森の中」は句で、語ではない）
# 数＋助数詞（「一人」「2名」）は料金・定員の表に散らばる言い回しで、問いの主題ではない
_COUNTER = re.compile(r"^[一二三四五六七八九十〇0-9]+[人名回日時分歳泊台枚本]?$|^[一二三四五六七八九十]+[人名]$")
_RARE_STOP = _TERM_STOP | {"ナレッジ", "検索", "質問", "注意", "教え", "大丈夫", "禁止", "可能", "以外", "気温",
                           "今年", "来年", "去年", "昨年", "今回", "今日", "明日", "今度", "利用時間", "注意事項"}
# 問いの言い回しの語（「注意点」「安全上」「〜的」）。ナレッジに少ないが主題ではない（ライブで観測）
_RARE_PHRASING = re.compile(r"(?:点|上|的|性|面|方|際|頃|ごろ|以上|以下|以内|程度|全般|関係|関連)$")
RARE_MAX_TERMS = 2
RARE_WINDOW = 600


def _same_script(a: str, b: str) -> bool:
    return bool((_KANJI_RUN.match(a) and _KANJI_RUN.match(b)) or (_KATA_RUN.match(a) and _KATA_RUN.match(b)))


def _word_cut(t: str, i: int, j: int) -> bool:
    """t[i:j] が語の切れ目で切れているか（漢字・カタカナの続きの途中で切らない。助詞で始まり・終わらない）。"""
    term = t[i:j]
    if term[0] in _RARE_EDGE or term[-1] in _RARE_EDGE:
        return False
    if i > 0 and _same_script(t[i - 1], t[i]):
        return False
    if j < len(t) and _same_script(t[j - 1], t[j]):
        return False
    if _HIRA_CHAR.match(term[-1]) and j < len(t) and _HIRA_CHAR.match(t[j]) and t[j] not in _RARE_FOLLOW:
        return False  # 活用の途中（「吸って」の「吸っ」）
    if _HIRA_CHAR.match(term[0]) and i > 0 and (_KANJI_RUN.match(t[i - 1]) or (
            _HIRA_CHAR.match(t[i - 1]) and t[i - 1] not in _RARE_FOLLOW)):
        return False  # 送り仮名・活用の途中から始まる（「訪れる場合」の「れる場合」）
    if _KANJI_RUN.match(term[-1]) and j < len(t) and _HIRA_CHAR.match(t[j]) and t[j] not in _RARE_FOLLOW:
        return False  # 送り仮名の前で切れている（「訪れる」の「訪」）
    return True


_doc_text_cache: dict[int, dict[str, str]] = {}


def _doc_texts(settings: Settings) -> dict[str, str]:
    """編ごとの本文（NFKC。検索と同じ編の範囲）。corpus_sections のキャッシュに合わせて作り直す。"""
    secs = corpus_sections(settings)
    hit = _doc_text_cache.get(id(secs))
    if hit is None:
        docs: dict[str, list[str]] = {}
        for sec in secs:
            docs.setdefault(sec.doc, []).append(sec.text)
        hit = {d: "\n".join(ts) for d, ts in docs.items()}
        _doc_text_cache.clear()
        _doc_text_cache[id(secs)] = hit
    return hit


def doc_frequency(term: str, settings: Settings) -> int:
    """term を含む編の数。"""
    t = nfkc(term)
    return sum(1 for text in _doc_texts(settings).values() if t in text)


def rare_terms(texts: list[str], settings: Settings, max_docs: int | None = None,
               limit: int = RARE_MAX_TERMS) -> list[str]:
    """問い・クエリの内容語のうち、ナレッジの 1〜max_docs 編にしか出ない語（長い語を先に。重ならない）。

    語の候補は2〜10字の部分文字列（漢字かカタカナを含み、語の切れ目で切れているもの）。
    ナレッジに無い語（「タバコ」）は、言い換えの組（TOPIC_SYNONYMS）の別の語で見る（「喫煙」）。
    """
    max_docs = settings.search_rare_term_max_docs if max_docs is None else max_docs
    if max_docs <= 0:
        return []
    out: list[str] = []
    for raw in texts:
        t = nfkc(raw)
        taken = [False] * len(t)
        for length in range(min(10, len(t)), 1, -1):
            for i in range(len(t) - length + 1):
                if any(taken[i:i + length]):
                    continue
                term = t[i:i + length]
                if not _KANJI_OR_KATA.search(term) or not re.fullmatch(r"[一-龯々〆ァ-ヺーぁ-ゖ]+", term) \
                        or _RARE_INNER.search(term[1:-1]) or _VERB_END.search(term) \
                        or term in _RARE_STOP or _COUNTER.match(term) or _RARE_PHRASING.search(term) \
                        or not _word_cut(t, i, i + length):
                    continue
                df = doc_frequency(term, settings)
                cands = [term] if df else [w for g in TOPIC_SYNONYMS if term in g for w in g
                                            if w != term and w not in _WIDE_TERMS]
                found = False
                for c in cands:
                    n = df if c == term else doc_frequency(c, settings)
                    if 1 <= n <= max_docs:
                        if c not in out:
                            out.append(c)
                        found = True
                        break
                if df or found:
                    # 語として本文にある（珍しくなくても）→ その中の短い語は見ない
                    for k in range(i, i + length):
                        taken[k] = True
                if len(out) >= limit:
                    return out
    return out


def _place_terms_of(texts: list[str]) -> list[str]:
    names = _known_names()
    joined = nfkc("\n".join(texts))
    return sorted({n for n in names if len(n) >= 3 and n in joined}, key=len, reverse=True)


def rare_term_hit(term: str, settings: Settings, place_terms: list[str]) -> SearchHit | None:
    """term を含む節の、その語のまわり（表なら見出し行＋その行）を1件。問いの場所に触れた節を優先する。"""

    best: tuple[tuple[int, int, int], SearchHit] | None = None
    for n, sec in enumerate(corpus_sections(settings)):
        if term not in sec.text:
            continue
        listing = bool(sec.heading_path) and (sec.heading_path[0].strip() in _LISTING_HEADINGS
                                              or any("未確認" in h for h in sec.heading_path))
        head = sec.doc + nfkc(sec.title) + nfkc("".join(sec.heading_path))
        # 場所の順位: 0＝編の題・見出しがその場所（15編）、1＝節の本文が場所に触れる、2＝触れない
        place = 0 if not place_terms or any(p in head for p in place_terms) else (
            1 if any(p in sec.text for p in place_terms) else 2)
        lines = list(sec.lines)
        norm = [nfkc(l) for l in lines]
        idx = next((k for k, l in enumerate(norm) if term in l and not l.startswith("#")), None)
        if idx is None:
            continue
        start, end = next(((s, e) for s, e in block_ranges(lines) if s <= idx < e), (idx, idx + 1))
        if lines[start].lstrip().startswith("|"):
            head = lines[start:min(start + 2, idx)]
            body = [*head, lines[idx]]
        elif re.match(r"\s*(?:[-*・]|\d+[.)])\s", lines[idx]):
            body = [lines[idx]]  # 箇条書きはその項目だけ
        else:
            body = lines[start:end]
        text = "\n".join(body).strip()
        if len(text) > RARE_WINDOW:
            text = _around(text, [term], RARE_WINDOW)
        key = (place, 1 if listing else 0, n)
        hit = SearchHit(doc=sec.doc, heading_path=list(sec.heading_path), chunk_text=text,
                        section_context="", truncated=False, score=0.0)
        if best is None or key < best[0]:
            best = (key, hit)
    return best[1] if best else None


def add_rare_term_hits(hits: list[SearchHit], k: int, queries: list[str], question: str,
                       settings: Settings, seen_ids: set[str] | frozenset[str] = frozenset()
                       ) -> tuple[list[SearchHit], list[str]]:
    """上位 k 件のどれにも珍しい語が無いとき、その語を含む節を末尾に入れる（k 件を超えない）。

    戻り値は（ヒット, 足した語）。足したヒットの score は差し替えた末尾のヒットの値（無ければ 0）。
    """
    texts = [q for q in [question, *queries] if q]
    try:
        terms = rare_terms(texts, settings)
    except Exception:  # ナレッジが読めなければ補わない
        logger.exception("search_knowledge: 珍しい語を調べられなかった")
        return hits, []
    if not terms:
        return hits, []
    places = _place_terms_of(texts)
    out = list(hits)
    added: list[str] = []
    for term in terms:
        if any(term in nfkc(h.chunk_text) or term in nfkc(h.section_context or "") for h in out):
            continue
        extra = rare_term_hit(term, settings, places)
        if extra is None or chunk_id(extra) in seen_ids:  # このターンですでに返した節は足さない
            continue
        if len(out) >= k:
            # 末尾から差し替える（前に足した珍しい語のヒットは末尾に並んでいるので残す）
            pos = len(out) - 1 - len(added)
            if pos < 1:  # 1位は差し替えない
                break
            extra = extra.model_copy(update={"score": out[pos].score})
            out.pop(pos)
            out.append(extra)
        else:
            extra = extra.model_copy(update={"score": out[-1].score if out else 0.0})
            out.append(extra)
        added.append(term)
        logger.info("search_knowledge: 珍しい語の節を足した term=%s doc=%s %s", term, extra.doc,
                    " > ".join(extra.heading_path))
    return out, added


def _hit_item(hit: SearchHit, ctx: ToolContext) -> dict[str, Any]:
    """ヒット1件の戻り値（既出のチャンクは本文を再送しない）。"""
    cid = chunk_id(hit)
    if cid in ctx.seen_chunk_ids:
        return {
            "doc": hit.doc,
            "heading_path": hit.heading_path,
            "score": round(hit.score, 4),
            "chunk_text": f"(既出: {source_label(hit.doc, hit.heading_path)})",
        }
    ctx.seen_chunk_ids.add(cid)
    item: dict[str, Any] = {
        "doc": hit.doc,
        "heading_path": hit.heading_path,
        "score": round(hit.score, 4),
        "chunk_text": hit.chunk_text,
    }
    if hit.section_context:
        item["section_context"] = hit.section_context
        item["truncated"] = hit.truncated
    return item


def _search_each(ctx: ToolContext, queries: list[str], k: int) -> str:
    """クエリを**1本ずつ別に**検索し、1つの結果にまとめる（場所の書かれていない質問。placeless.py）。

    通常の search_knowledge は配列内のクエリを融合する（同じ論点の言い換え用）。場所ごとの問い
    （「獅子ヶ鼻湿原のトイレ」「鉾立のトイレ」…）は論点が別なので、融合すると両方薄まる。
    各クエリの上位 k 件を順位ごとに交互に並べる（上限で末尾が削られても、場所ごとの1位は残る）。
    同じチャンクは1回だけ。
    """
    ranked: list[list[SearchHit]] = []
    failed = 0
    for q in queries:
        try:
            ranked.append(list(_retrieve(ctx, [q], k).hits)[:k])
        except Exception:  # 1本の失敗で全体を止めない
            logger.exception("search_knowledge(per query) が失敗した: %s", q)
            failed += 1
            ranked.append([])
    if failed == len(queries):
        ctx.errors.append("search_knowledge")
        return _finalize({"queries": queries, "hits": [], "no_hit": True, "error": TOOL_ERROR_MESSAGE},
                         "hits", ctx)
    hits: list[dict] = []
    seen: set[str] = set()
    for rank in range(k):
        for row in ranked:
            if rank < len(row) and (cid := chunk_id(row[rank])) not in seen:
                seen.add(cid)
                hits.append(_hit_item(row[rank], ctx))
    payload: dict[str, Any] = {"queries": queries, "hits": hits, "no_hit": not hits}
    return _finalize(payload, "hits", ctx)


# ---------------------------------------------------------------------------
# ツール本体
# ---------------------------------------------------------------------------


@tool("search_knowledge", args_schema=SearchKnowledgeArgs)
def search_knowledge(queries: list[str], top_k: int | None = None) -> str:
    """鳥海国定公園ナレッジ（01〜12・15編）を意味検索する。概念・理由・説明・言い換えを含む問いに使う。

    自然文の意味で探すため、ナレッジと表現が違っていても引ける。逆に、電話番号・正式名称・
    法令名など「その表記どおりに書かれているはず」のものは grep_knowledge の方が確実。

    **queries の書き方:**

    1. **自立させる。** 会話の代名詞・省略を解決し、この文だけで検索が成立する形にする
       （「そこの営業時間は？」→「元滝伏流水の営業時間・見学可能時間」）。
    2. **1回目は1本だけ、自立した簡潔な自然文で書く。キーワードの羅列にしない。**
       「〜を教えてください」等の依頼表現・挨拶は含めない。
    3. **固有名詞はユーザーの表記のまま残す。** 勝手に修正・正規化しない。
    4. **論点が複数ある質問は、1論点1クエリで別々のツール呼び出しに分ける。**
       queries 配列に複数入れてよいのは「同じ論点の言い換え」だけ
       （配列内は融合されるため、別論点を混ぜると両方薄まる）。
    5. **直前の検索が外れたときだけ**、語彙を変えた言い換えを2〜3本まとめて渡す。
       失敗したクエリの再送は禁止。言い換えは (a) 同義語・別表現（山小屋↔ヒュッテ↔宿泊施設）、
       (b) 上位概念化（丸池様→青く澄んだ湧水の池）、(c) 具体化・関連語の追加、の異なる方向で作る。
       このときも各言い換えは自然文を基本とし、キーワード列は3本のうち1本まで。

    例:
    - ユーザー「子どもと8月に行くんだけど、あそこの湿原って歩ける？」（文脈: 獅子ヶ鼻湿原の話題中）
      → 1回目: ["獅子ヶ鼻湿原は夏に子ども連れで散策できるか"]
      → 外れたら: ["中島台レクリエーションの森の遊歩道は家族向けか",
                   "獅子ヶ鼻湿原の木道と所要時間", "獅子ヶ鼻湿原 夏 子ども 散策"]

    引数:
      queries: 上記の規約に従った検索クエリ 1〜3本。
      top_k: 返すヒット数（既定5・最大10）。通常は省略する。

    戻り値（JSON文字列）:
      hits[]: doc（編のファイル名）、heading_path（見出しパス。**出典表示にそのまま使う**）、
              chunk_text（ヒット本文）、section_context（所属セクション全文。表の続きや前提条件が
              ここに入っていることが多い）、truncated、score（密コサイン。1.0に近いほど確か）。
      no_hit: true なら一致なし（hits は空）。low_confidence: true なら一致の弱い候補だけ。
              suggestion に従い、答えが無ければ「手元の資料では確認できない」と回答。推測で補わない。
      season: 「10月の見どころ」のように月・時期を聞かれたときだけ付く、その時期に実施できる体験と資料の期間。
              見どころはここから選び、ここに無い体験は季節外として挙げない。
      budget_remaining: このターンで残り何文字ぶん検索できるか。0 に近づいたら検索をやめて回答する。

    同一ターンで既に返したチャンクは本文を再送せず「(既出: 編 > 見出し)」に置換される。
    それは失敗ではなく、既に手元にある情報なので、前の結果を読み直すこと。
    """
    ctx = current_context()
    settings = ctx.settings
    default_k = settings.top_k_retry if ctx.is_retry else settings.top_k_default
    # 既定より小さい値は無視する（モデルが top_k=1 のような値を入れて必要なヒットを
    # 落とすことがある。上限側は catalog 層が丸める）
    top_k = max(top_k, default_k) if top_k else default_k
    if ctx.per_query_top_k:
        return _search_each(ctx, list(queries), ctx.per_query_top_k)
    try:
        result = _retrieve(ctx, list(queries), top_k)
    except Exception:  # 04編 §5: LLM には失敗として返し、ループは継続する
        logger.exception("search_knowledge が失敗した")
        ctx.errors.append("search_knowledge")
        return _finalize(
            {"queries": list(queries), "hits": [], "no_hit": True, "error": TOOL_ERROR_MESSAGE},
            "hits",
            ctx,
        )

    question = getattr(ctx.plan_turn, "user_text", "") or ""
    low = False
    found = list(result.hits)
    if result.no_hit and result.low_hits:
        # 閾値以上の一致が無い: 何も返さないと、すぐに「確認できない」・scope_note に進んでしまう
        # （64問 S044 は2回とも no_hit）。閾値未満の上位を low_confidence として返す
        found = list(result.low_hits)[: settings.top_k_retry]
        low = True
    found, rare = add_rare_term_hits(found, max(top_k, len(found)), list(queries), question, settings,
                                     seen_ids=ctx.seen_chunk_ids)
    hits = [_hit_item(hit, ctx) for hit in found]
    for item, h in zip(hits[len(hits) - len(rare):], found[len(found) - len(rare):]):
        item["matched_term"] = next((t for t in rare if t in nfkc(h.chunk_text)), rare[0])
    payload: dict[str, Any] = {
        "queries": list(queries),
        "hits": hits,
        "no_hit": not hits,
        "suggestion": result.suggestion,
    }
    if low:
        payload["low_confidence"] = True
        payload["suggestion"] = LOW_CONFIDENCE_SUGGESTION + (result.suggestion or "")
    if not ctx.season_given and question:
        hint = _season_hint_for(ctx, question)
        if hint is not None:
            payload["season"] = hint
            ctx.season_given = True
    return _finalize(payload, "hits", ctx)


def _season_hint_for(ctx: ToolContext, question: str) -> dict | None:
    """「10月の見どころは？」のとき、その時期に実施できる体験の一覧（資料の期間つき）。月が読めなければ None。"""
    from datetime import datetime

    from app.catalog.activity_store import get_planning_data
    from app.usecases.answer_cards import season_hint
    from app.usecases.planning.core.dates import JST
    now = getattr(ctx.plan_turn, "now", None) or datetime.now(JST)
    lang = "en" if answer_language(question) == EN else "ja"
    return season_hint(question, now.astimezone(JST).date(), get_planning_data(ctx.settings), lang)


@tool("grep_knowledge", args_schema=GrepKnowledgeArgs)
def grep_knowledge(pattern: str, max_matches: int | None = None) -> str:
    """鳥海国定公園ナレッジ（01〜12・15編）を**文字列の完全一致**で走査し、一致した行とその前後を返す。

    表記どおりに書かれているはずのものに使う: 固有名詞（祓川ヒュッテ、丸池様）、施設名、
    電話番号、法令名（自然公園法）、ID（GATE-VOL-2、BIZ-07）、年号や数値、統制語彙。
    表の1行を丸ごと取りたいときにも有効。

    **pattern の書き方:**

    - **リテラル文字列を1つだけ**渡す。正規表現・ワイルドカード・複数語のOR は使えない。
    - **短く、確実に本文に現れる形にする。**「祓川ヒュッテの予約」ではなく「祓川ヒュッテ」。
      文や助詞を含めると0件になる。
    - 表記ゆれ（滝ノ小屋↔滝の小屋 など）は内部のエイリアス辞書で常に正式表記へ展開され、
      正式表記と入力どおりの表記の両方で探す。展開した場合は expanded_from に出る。
    - 0件だったら、同じ語で粘らずに search_knowledge へ切り替える（意味で探せば当たることが多い）。

    引数:
      pattern: 探すリテラル文字列。
      max_matches: 返すマッチ行数（既定8・最大20）。通常は省略する。

    戻り値（JSON文字列）:
      matches[]: doc、heading_path（**出典表示にそのまま使う**）、line（マッチした行そのもの。
                 表の行ならセル区切りのまま）、context（同一ブロック内の前後。表なら見出し行を含む）、
                 match_count_in_doc。
      total_matches: 全編での一致行数（max_matches で切る前）。0 なら該当なし。
      expanded_from: エイリアス展開が発火した場合、入力と展開後の表記。**回答では正式表記を使う。**
      budget_remaining: このターンで残り何文字ぶん検索できるか。

    concept 的な問い（「なぜ」「どんな」「おすすめ」）にこのツールを使ってはいけない。
    """
    ctx = current_context()
    # 既定より小さい値は無視する。実測で max_matches=1 を渡して 187件中1件しか読まず、
    # 「記載がありません」と誤答した例があった（05編 §7 のプロンプト反復で観測）
    default_matches = ctx.settings.grep_max_matches_default
    max_matches = max(max_matches, default_matches) if max_matches else default_matches
    question = getattr(ctx.plan_turn, "user_text", "") or ""
    try:
        if question:
            # 問いに沿う行を先に（46問 H02: 「鉾立山荘」の38行のうち編の順に先頭8行を返し、料金の行
            # （05編・10編）に届かず「料金は確認できませんでした」と答えた）。多めに取って並べ替えて切る
            pool = max(max_matches, ctx.settings.grep_max_matches_limit)
            result = ctx.get_store().grep(pattern, max_matches=pool)
            result = result.model_copy(update={
                "matches": rank_grep_matches(list(result.matches), pattern, question)[:max_matches]})
        else:
            result = ctx.get_store().grep(pattern, max_matches=max_matches)
    except Exception:  # 04編 §5: LLM には失敗として返し、ループは継続する
        logger.exception("grep_knowledge が失敗した")
        ctx.errors.append("grep_knowledge")
        return _finalize(
            {"pattern": pattern, "matches": [], "total_matches": 0, "error": TOOL_ERROR_MESSAGE},
            "matches",
            ctx,
        )
    matches = [
        {
            "doc": m.doc,
            "heading_path": m.heading_path,
            "line": m.line,
            "context": m.context,
            "match_count_in_doc": m.match_count_in_doc,
        }
        for m in result.matches
    ]
    payload: dict[str, Any] = {
        "pattern": pattern,
        "matches": matches,
        "total_matches": result.total_matches,
        "expanded_from": result.expanded_from,
    }
    return _finalize(payload, "matches", ctx)




@tool("scope_note", args_schema=ScopeNoteArgs)
def scope_note(reason: str) -> str:
    """**検索が要らない**と判断したときの申告。ナレッジは一切参照しない。

    短く自然に応じる場面だけ: 挨拶・お礼・雑談／鳥海国定公園と**明らかに**無関係な話題。
    公園の地名・施設・体験・交通・自然に少しでも関わる質問には**使ってはいけない**。
    鳥海山・飛島・遊佐町・酒田市・にかほ市・由利本荘市の周辺に関わりうる名前は、
    聞いたことがなくても `search_knowledge` でナレッジに無いことを確かめてから答える。

    引数:
      reason: 検索しない理由を一言で。
    """
    return _encode({"searched": False, "reason": reason,
                    "instruction": SCOPE_NOTE_INSTRUCTION})


PLAN_ERROR_MESSAGE = "プランを組めませんでした。もう一度お試しいただくよう短く伝えてください。"


def validate_plan_args(raw: dict) -> PlanDayArgs:
    """計画54：LLM の引数の一部が範囲外（party_size=0 など）でも、その項目だけ捨てて組む
    （発話の読み取りが先。「プランの作成でエラーが出ました」で会話を止めない）。"""
    try:
        return PlanDayArgs.model_validate(raw)
    except ValidationError as exc:
        bad = {str(e["loc"][0]) for e in exc.errors() if e.get("loc")}
        logger.info("plan_day: 範囲外の引数を捨てた %s", sorted(bad))
        return PlanDayArgs.model_validate({k: v for k, v in raw.items() if k not in bad})


@tool("plan_day", args_schema=PLAN_DAY_SCHEMA)
async def plan_day(
    date_text: str | None = None,
    start_text: str | None = None,
    end_text: str | None = None,
    party_size: Any = None,
    youngest: Any = None,
    has_75plus: Any = None,
    has_car: Any = None,
    pets: Any = None,
    wheelchair: Any = None,
    effort: Any = None,
    interest_changes: Any = None,
    avoid: Any = None,
    weather_mode: Any = None,
    area_hint: Any = None,
    values: Any = None,
    edit: Any = None,
) -> str:
    """鳥海国定公園の1日を計画・再計画。企画・計画・旅行・観光の依頼（条件が無くても）、表示中のプランの自由文修正に使う。体験・時間はコードが決めて表示。
    引数は最新発話の内容だけ（無い項目は省略）。evidence は発話の逐語引用。
    youngest: none=大人のみ preschool=未就学 elementary_low=小1〜3 elementary_high=小4〜6 junior_high_plus=中学生以上。effort: easy=木道1〜2時間 normal=山道3〜5時間 hard=6時間以上の登山。
    tag: mountain=山歩き・登山 wetland_forest=湿原・森・花 water=滝・湧水・海 faith_history=歴史・信仰・祭り food=食・酒・牧場 onsen=温泉 snow=雪あそび drive_cycle=ドライブ・自転車。"""
    ctx = current_context()
    turn = ensure_plan_turn(ctx)
    raw = {
        "date_text": date_text, "start_text": start_text, "end_text": end_text, "party_size": party_size, "youngest": youngest,
        "has_75plus": has_75plus, "has_car": has_car, "pets": pets, "wheelchair": wheelchair,
        "effort": effort, "interest_changes": interest_changes or [], "avoid": avoid or [],
        "weather_mode": weather_mode, "area_hint": area_hint, "values": values or [],
    }
    raw = {k: _plain(v) for k, v in raw.items()}
    # 計画39：直しの引数は補助（発話の読み取りが先）。形が崩れていても plan_day 全体は落とさない
    try:
        from app.usecases.planning.core.turn_args import EditArg
        raw["edit"] = EditArg.model_validate(_plain(edit)).model_dump() if edit else None
    except Exception:  # noqa: BLE001
        logger.info("plan_day: 形の崩れた edit を捨てた %r", edit)
        raw["edit"] = None
    try:
        args = validate_plan_args(raw)
        started = time.monotonic()
        text_ops = []
        if turn.plan_payload is not None and turn.plan_payload.status == 'ok':
            try:
                from app.usecases.plan_edit_tool import engine
                text_ops = engine().ops_from_text(turn.user_text, turn)
            except ModuleNotFoundError:
                pass
        payload = await run_plan_day(args, turn, ctx.settings)
        if payload.edit_result:
            from app.usecases.plan_edit_tool import record_edit
            record_edit(payload, text_ops, source='text', started=started)
    except Exception:  # 04編 §5: LLM には失敗として返し、ループは継続する
        logger.exception("plan_day が失敗した")
        ctx.errors.append("plan_day")
        return _encode({"status": "error", "error": PLAN_ERROR_MESSAGE})
    # 表示中のプランへの質問（組み直していない。§5.3）は、今のプランの要約と検索して答える指示を返す
    if turn.plan_payload:
        payload.other_proposals = turn.plan_payload.other_proposals
    text = question_summary(turn.plan_payload or payload, lang=turn.lang, user_text=turn.user_text) if turn.question else summarize_payload(payload, lang=turn.lang, previous=next((p for p in reversed(turn.payloads) if p is not payload), turn.plan_payload))
    turn.summaries.append(text)
    return text


def ensure_plan_turn(ctx: ToolContext) -> PlanTurn:
    """プラン系ツールの共通のターン状態。"""
    if ctx.plan_turn is None:
        ctx.plan_turn = PlanTurn()
    return ctx.plan_turn


def _plain(v: Any) -> Any:
    if isinstance(v, BaseModel):
        return v.model_dump()
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    return v


@tool
async def get_forecast(when: str, area: str | None = None) -> str:
    """天気・降水確率・気温を気象庁で確認。when は日付の語句のまま、area は地名（省略で沿岸・庄内の両方）。結果だけで1〜3文で答え、発表時刻を添える。"""
    from app.usecases.forecast import forecast_result
    ctx = current_context()
    return _encode(await forecast_result(when, area, ensure_plan_turn(ctx), ctx.settings))


TOOLS = [search_knowledge, grep_knowledge, scope_note, plan_day, get_forecast]
TOOLS_BY_NAME = {t.name: t for t in TOOLS}
# 検索を伴うツール（ループ側が「まだ一度も検索していない」を判定するのに使う）
SEARCH_TOOL_NAMES = frozenset({"search_knowledge", "grep_knowledge"})
