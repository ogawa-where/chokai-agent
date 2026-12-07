"""ナレッジ検索の実体（catalog層）。読み取り専用リポジトリ。

責務（docs/03_tools_and_eval.md §5）:
  C4チャンク分割 / 密＋疎インデックス / RRF融合 / 再ランク（着脱可）/ 閾値判定 /
  親セクション逆引き / grep走査 / エイリアス展開

検索の中身は `spike/chunker.py`・`spike/run_eval.py` の実証済みロジックの移植であり、
挙動（分割位置・スコア・融合順）を変えていない（R10: LangChain 抽象は使わない）。

依存規則: この層は LLM・LangChain を一切知らない。参照するのは schemas と core.settings のみ。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from app.core.settings import Settings, get_settings
from app.schemas.knowledge import GrepMatch, GrepResult, SearchHit, SearchResult

ALIASES_PATH = Path(__file__).resolve().parent / "aliases.json"

# ---------------------------------------------------------------------------
# チャンク分割（spike/chunker.py の C4 モード相当）
# すべての分割は行境界で行う。評価アンカーは改行を含まない一意な部分文字列なので、
# 行を跨いで切らない限りアンカーがチャンク間で分断されることはない。
# ---------------------------------------------------------------------------


@dataclass
class Section:
    """`###` 単位のセクション（h2直下の前文・doc前文も独立セクション）。"""

    doc: str
    h2: str | None
    h3: str | None
    lines: list[str] = field(default_factory=list)
    idx: int = 0

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def heading_path(self) -> list[str]:
        return [p for p in (self.h2, self.h3) if p]

    def line_offset(self, i: int) -> int:
        """行 i の先頭の、セクション本文中での文字オフセット。"""
        return sum(len(line) + 1 for line in self.lines[:i])


@dataclass
class Chunk:
    doc: str
    h2: str | None
    h3: str | None
    text: str  # 原文そのまま（アンカー照合はここに対して行う）
    embed_text: str = ""  # 埋め込み対象テキスト（C4はパンくず前置）
    idx: int = 0
    section_idx: int = 0
    first_line: int = 0  # セクション内の行番号（親セクション文脈の切出しに使う）
    last_line: int = 0

    @property
    def breadcrumb(self) -> str:
        title = self.doc.removesuffix(".md")
        parts = [title] + [p for p in (self.h2, self.h3) if p]
        return "【" + " > ".join(parts) + "】"

    @property
    def heading_path(self) -> list[str]:
        return [p for p in (self.h2, self.h3) if p]


def corpus_files(settings: Settings) -> list[Path]:
    pattern = re.compile(settings.corpus_file_pattern)
    return sorted(p for p in settings.knowledge_dir.glob("*.md") if pattern.match(p.name))


def parse_sections(path: Path) -> list[Section]:
    """`###` 単位に分ける（h2 の前文・doc の前文も独立セクション）。"""
    sections: list[Section] = [Section(path.name, None, None)]
    h2: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## ") and not line.startswith("###"):
            h2 = line[3:].strip()
            sections.append(Section(path.name, h2, None, [line]))
            continue
        if line.startswith("### "):
            sections.append(Section(path.name, h2, line[4:].strip(), [line]))
            continue
        sections[-1].lines.append(line)
    return [s for s in sections if "".join(s.lines).strip()]


def block_ranges(lines: list[str]) -> list[tuple[int, int]]:
    """行を意味ブロックに分ける。連続する表行(|始まり)は1ブロック、他は空行区切りの段落。

    戻り値は lines に対する [start, end) の行範囲（空行はブロックに含まれない）。
    """
    blocks: list[tuple[int, int]] = []
    start: int | None = None
    cur_is_table = False
    for i, line in enumerate(lines):
        is_table = line.lstrip().startswith("|")
        if not line.strip():
            if start is not None:
                blocks.append((start, i))
                start, cur_is_table = None, False
            continue
        if start is not None and is_table != cur_is_table:
            blocks.append((start, i))
            start = i
        elif start is None:
            start = i
        cur_is_table = is_table
    if start is not None:
        blocks.append((start, len(lines)))
    return blocks


def split_section(lines: list[str], settings: Settings) -> list[tuple[str, int, int]]:
    """1セクションを約 target 字のテキスト群に分割（行境界のみ）。

    戻り値は (テキスト, 先頭行, 末尾行)。
    """
    target = settings.chunk_target_chars
    hard = settings.chunk_hard_chars
    overlap = settings.chunk_overlap_lines
    out: list[tuple[str, int, int]] = []
    buf: list[int] = []
    buf_chars = 0

    def emit(idxs: list[int]) -> None:
        out.append(("\n".join(lines[i] for i in idxs), idxs[0], idxs[-1]))

    def flush() -> None:
        nonlocal buf, buf_chars
        if buf:
            emit(buf)
            buf, buf_chars = [], 0

    for start, end in block_ranges(lines):
        block = list(range(start, end))
        block_chars = sum(len(lines[i]) + 1 for i in block)
        if block_chars > hard:
            # 巨大ブロック（長い表など）: 行境界で強制分割、末尾数行を重複
            flush()
            piece: list[int] = []
            n = 0
            for i in block:
                piece.append(i)
                n += len(lines[i]) + 1
                if n >= target:
                    emit(piece)
                    piece = piece[-overlap:]
                    n = sum(len(lines[j]) + 1 for j in piece)
            if len(piece) > overlap:
                emit(piece)
            continue
        if buf_chars + block_chars > target and buf:
            flush()
        buf.extend(block)
        buf_chars += block_chars
    flush()
    return [(t, a, b) for t, a, b in out if t.strip()]


def build_corpus(settings: Settings) -> tuple[list[Chunk], list[Section]]:
    """01〜12編を C4 チャンクに分割し、親セクションと合わせて返す。"""
    sections: list[Section] = []
    chunks: list[Chunk] = []
    for path in corpus_files(settings):
        for sec in parse_sections(path):
            sec.idx = len(sections)
            sections.append(sec)
            for text, first, last in split_section(sec.lines, settings):
                text = text.strip()
                if text:
                    chunks.append(
                        Chunk(sec.doc, sec.h2, sec.h3, text, section_idx=sec.idx,
                              first_line=first, last_line=last)
                    )
    for i, c in enumerate(chunks):
        c.idx = i
        c.embed_text = f"{c.breadcrumb}\n{c.text}"  # C4: パンくず前置
    return chunks, sections


# ---------------------------------------------------------------------------
# 埋め込みアダプタ（spike/models.py の構造を踏襲。差し替え検証に備える）
# ---------------------------------------------------------------------------


def _l2_normalize(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    return x / np.clip(np.linalg.norm(x, axis=1, keepdims=True), 1e-12, None)


class DenseEmbedder:
    """sentence-transformers（既定: ruri-v3-310m）。L2正規化済み ndarray を返す。"""

    def __init__(self, settings: Settings) -> None:
        from sentence_transformers import SentenceTransformer

        self.settings = settings
        self.query_prefix = settings.dense_query_prefix
        self.doc_prefix = settings.dense_doc_prefix
        self.model = SentenceTransformer(settings.dense_model, device=settings.embed_device)

    def encode_queries(self, texts: list[str]) -> np.ndarray:
        return _l2_normalize(
            self.model.encode(texts, batch_size=self.settings.embed_batch_size,
                              prompt=self.query_prefix, show_progress_bar=False)
        )

    def encode_docs(self, texts: list[str]) -> np.ndarray:
        return _l2_normalize(
            self.model.encode(texts, batch_size=self.settings.embed_batch_size,
                              prompt=self.doc_prefix, show_progress_bar=False)
        )


class SparseEmbedder:
    """bge-m3 の lexical weights（疎ベクトル）。"""

    def __init__(self, settings: Settings) -> None:
        from FlagEmbedding import BGEM3FlagModel

        self.settings = settings
        device = settings.embed_device
        self.model = BGEM3FlagModel(
            settings.sparse_model,
            use_fp16=(device != "cpu"),  # CPU では fp16 は不利
            devices=device,
        )

    def _lexical(self, texts: list[str]) -> list[dict]:
        out = self.model.encode(
            texts,
            batch_size=self.settings.embed_batch_size,
            max_length=self.settings.sparse_max_length,
            return_dense=False,
            return_sparse=True,
        )
        return [dict(w) for w in out["lexical_weights"]]

    def encode_queries_sparse(self, texts: list[str]) -> list[dict]:
        return self._lexical(texts)

    def encode_docs_sparse(self, texts: list[str]) -> list[dict]:
        return self._lexical(texts)


class Reranker:
    """ruri-v3-reranker-310m（CrossEncoder）。既定 off（03編 §1.2、R12で bge から差し替え）。"""

    def __init__(self, settings: Settings) -> None:
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(
            settings.reranker_model,
            device=settings.embed_device,
            max_length=settings.reranker_max_length,
        )

    def score(self, query: str, texts: list[str]) -> np.ndarray:
        return np.asarray(
            self.model.predict([(query, t) for t in texts], show_progress_bar=False),
            dtype=np.float32,
        )


# ---------------------------------------------------------------------------
# スコアリング補助（spike/run_eval.py と同一）
# ---------------------------------------------------------------------------


def sparse_scores(q_lex: dict, doc_lex: list[dict]) -> np.ndarray:
    scores = np.zeros(len(doc_lex), dtype=np.float32)
    q_items = list(q_lex.items())
    for j, d in enumerate(doc_lex):
        s = 0.0
        for tok, w in q_items:
            dw = d.get(tok)
            if dw:
                s += float(w) * float(dw)
        scores[j] = s
    return scores


def rrf_fuse(rank_lists: list[np.ndarray], n: int, k: int) -> np.ndarray:
    fused = np.zeros(n, dtype=np.float64)
    for ranking in rank_lists:
        for r, idx in enumerate(ranking):
            fused[idx] += 1.0 / (k + r + 1)
    return fused


def center_window(text: str, start: int, end: int, limit: int) -> tuple[str, bool]:
    """text が limit を超える場合、[start, end) を中心に前後を切り出す（行境界にスナップ）。"""
    if len(text) <= limit:
        return text, False
    center = (start + end) // 2
    s = max(0, center - limit // 2)
    e = min(len(text), s + limit)
    s = max(0, e - limit)
    if s > 0:
        nl = text.find("\n", s)
        if 0 <= nl < e:
            s = nl + 1
    if e < len(text):
        nl = text.rfind("\n", s, e)
        if nl > s:
            e = nl
    return text[s:e], True


_TERM_RE = re.compile(r"[一-龥ヶヵァ-ーｦ-ﾝA-Za-z0-9][一-龥ヶヵァ-ーｦ-ﾝA-Za-z0-9]+")


def suggest_term(queries: list[str]) -> str:
    """no_hit 時に grep へ渡す語の候補（漢字・カタカナ・英数の最長連続）。"""
    cands = _TERM_RE.findall(queries[0]) if queries else []
    return max(cands, key=len) if cands else (queries[0] if queries else "")


def load_aliases(path: Path = ALIASES_PATH) -> dict[str, list[str]]:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 本体
# ---------------------------------------------------------------------------


@dataclass
class _LineEntry:
    doc: str
    heading_path: list[str]
    text: str
    block_id: int


class KnowledgeStore:
    """01〜12編のインメモリ・インデックス（起動時に1回だけ構築）。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.chunks, self.sections = build_corpus(self.settings)
        self.aliases = load_aliases()
        self._lines: list[_LineEntry] = []
        self._blocks: list[str] = []
        self._build_line_index()
        self._dense_docs: np.ndarray | None = None
        self._lex_docs: list[dict] | None = None
        self._dense: DenseEmbedder | None = None
        self._sparse: SparseEmbedder | None = None
        self._reranker: Reranker | None = None
        self._lock = threading.Lock()
        self._model_lock = threading.Lock()

    @property
    def is_indexed(self) -> bool:
        """密ベクトルのインデックスを構築済みか（/health の表示用）。"""
        return self._dense_docs is not None

    # --- インデックス構築 -------------------------------------------------

    def _fingerprint(self) -> str:
        h = hashlib.sha256()
        for p in corpus_files(self.settings):
            h.update(p.name.encode("utf-8"))
            h.update(p.read_bytes())
        h.update(
            json.dumps(
                {
                    "target": self.settings.chunk_target_chars,
                    "hard": self.settings.chunk_hard_chars,
                    "overlap": self.settings.chunk_overlap_lines,
                    "dense": self.settings.dense_model,
                    "doc_prefix": self.settings.dense_doc_prefix,
                    "sparse": self.settings.sparse_model,
                    "n_chunks": len(self.chunks),
                },
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        )
        return h.hexdigest()[:16]

    def ensure_index(self, force_rebuild: bool = False) -> None:
        """密・疎インデックスをキャッシュからロード、無ければ構築して保存する。"""
        if self._dense_docs is not None and self._lex_docs is not None and not force_rebuild:
            return
        with self._lock:
            if self._dense_docs is not None and self._lex_docs is not None and not force_rebuild:
                return
            fp = self._fingerprint()
            cache = self.settings.cache_dir
            cache.mkdir(parents=True, exist_ok=True)
            npz = cache / f"dense_{fp}.npz"
            pkl = cache / f"sparse_{fp}.pkl"
            texts = [c.embed_text for c in self.chunks]

            if npz.exists() and not force_rebuild:
                dense = np.load(npz)["dense"]
            else:
                dense = self.dense.encode_docs(texts)
                np.savez_compressed(npz, dense=dense)

            if pkl.exists() and not force_rebuild:
                lex = pickle.loads(pkl.read_bytes())
            else:
                lex = self.sparse.encode_docs_sparse(texts)
                pkl.write_bytes(pickle.dumps(lex))

            self._dense_docs, self._lex_docs = dense, lex

    # --- モデル（遅延ロード） ---------------------------------------------

    @property
    def dense(self) -> DenseEmbedder:
        if self._dense is None:
            with self._model_lock:
                if self._dense is None:
                    self._dense = DenseEmbedder(self.settings)
        return self._dense

    @property
    def sparse(self) -> SparseEmbedder:
        if self._sparse is None:
            with self._model_lock:
                if self._sparse is None:
                    self._sparse = SparseEmbedder(self.settings)
        return self._sparse

    @property
    def reranker(self) -> Reranker:
        if self._reranker is None:
            with self._model_lock:
                if self._reranker is None:
                    self._reranker = Reranker(self.settings)
        return self._reranker

    def warmup(self) -> None:
        """クエリ側モデルを起動時に読み込み、初回リクエストの待ちを消す。"""
        self.ensure_index()
        self.dense.encode_queries(["起動確認"])
        self.sparse.encode_queries_sparse(["起動確認"])
        if self.settings.rerank_enabled:
            self.reranker.score("起動確認", ["起動確認"])

    # --- search -----------------------------------------------------------

    def search(self, queries: list[str] | str, top_k: int | None = None) -> SearchResult:
        """密＋疎ハイブリッド検索（03編 §2.1）。

        - クエリが複数のときは密・疎ともスコアを max 融合してから RRF（k=60）
        - 再ランクは RERANK_ENABLED のときのみ top-20 に適用（戻り値には露出しない）
        - no_hit は「融合前の密コサイン」が全ヒット閾値未満のとき
        """
        if isinstance(queries, str):
            queries = [queries]
        queries = [q.strip() for q in queries if q and q.strip()][: self.settings.max_queries]
        if not queries:
            return SearchResult(hits=[], no_hit=True, suggestion=None)
        k = top_k or self.settings.top_k_default
        k = max(1, min(int(k), self.settings.top_k_max))

        self.ensure_index()
        assert self._dense_docs is not None and self._lex_docs is not None

        qv = self.dense.encode_queries(queries)
        dscore = (qv @ self._dense_docs.T).max(axis=0)  # クエリ間は max 融合
        rankings = [np.argsort(-dscore)]

        q_lex = self.sparse.encode_queries_sparse(queries)
        sscore = np.max([sparse_scores(ql, self._lex_docs) for ql in q_lex], axis=0)
        rankings.append(np.argsort(-sscore))

        fused = rrf_fuse(rankings, len(self.chunks), self.settings.rrf_k)
        order = np.argsort(-fused)

        if self.settings.rerank_enabled:
            pool = order[: self.settings.rerank_pool]
            rscore = self.reranker.score(queries[0], [self.chunks[i].embed_text for i in pool])
            order = np.concatenate([pool[np.argsort(-rscore)], order[self.settings.rerank_pool:]])

        hits = [self._make_hit(int(i), float(dscore[i])) for i in order[:k]]
        if all(h.score < self.settings.no_hit_threshold for h in hits):
            term = suggest_term(queries)
            return SearchResult(
                hits=[],
                no_hit=True,
                low_hits=hits,
                suggestion=(
                    f"ナレッジ内に十分に一致する記述が見つかりませんでした。"
                    f"表記が確実な固有名詞であれば grep_knowledge で『{term}』を試してください。"
                ),
            )
        return SearchResult(hits=hits, no_hit=False, suggestion=None)

    def _make_hit(self, idx: int, score: float) -> SearchHit:
        c = self.chunks[idx]
        section = self.sections[c.section_idx]
        stext = section.text
        start = section.line_offset(c.first_line)
        end = section.line_offset(c.last_line) + len(section.lines[c.last_line])
        context, truncated = center_window(
            stext, start, end, self.settings.section_context_max_chars
        )
        return SearchHit(
            doc=c.doc,
            heading_path=c.heading_path,
            chunk_text=c.text,
            section_context=context.strip(),
            truncated=truncated,
            score=score,
        )

    # --- grep -------------------------------------------------------------

    def _build_line_index(self) -> None:
        """01〜12編の全行に「編・見出しパス・所属ブロック」を紐づける。"""
        for sec in self.sections:
            block_of: dict[int, int] = {}
            for start, end in block_ranges(sec.lines):
                bid = len(self._blocks)
                self._blocks.append("\n".join(sec.lines[start:end]))
                for i in range(start, end):
                    block_of[i] = bid
            hp = sec.heading_path
            for i, line in enumerate(sec.lines):
                if not line.strip():
                    continue
                self._lines.append(_LineEntry(sec.doc, hp, line, block_of[i]))

    def grep(self, pattern: str, max_matches: int | None = None) -> GrepResult:
        """リテラル部分一致（03編 §2.2）。別称を含むときは常に正式表記へ展開し、両方で検索する。

        R12（2026-10-08）: 旧仕様は「0件時のみ」展開だったため、別称がコーパスに1件でも
        実在すると展開されなかった（例: 「滝ノ小屋」は路線名「湯ノ台滝ノ小屋線」として実在）。
        常時展開に改め、正式表記のヒットを先に、原表記のヒットを後に並べて重複を除く。
        """
        limit = max_matches or self.settings.grep_max_matches_default
        limit = max(1, min(int(limit), self.settings.grep_max_matches_limit))
        pattern = (pattern or "").strip()
        if not pattern:
            return GrepResult(matches=[], total_matches=0, expanded_from=None)

        expanded = self._expand_aliases(pattern)
        if expanded is None:
            hits = self._hit_lines(pattern)
            return GrepResult(
                matches=self._build_matches(hits, limit), total_matches=len(hits), expanded_from=None
            )

        canon_hits = self._hit_lines(expanded)
        seen = {id(e) for e in canon_hits}
        merged = canon_hits + [e for e in self._hit_lines(pattern) if id(e) not in seen]
        return GrepResult(
            matches=self._build_matches(merged, limit),
            total_matches=len(merged),
            # 正式表記側にヒットがあったときだけ展開を報告する（空振りの展開は伝えない）
            expanded_from={"入力": pattern, "展開": expanded} if canon_hits else None,
        )

    def _expand_aliases(self, pattern: str) -> str | None:
        """別称を正式表記に置き換えた文字列を返す。置き換えが無ければ None。

        正式表記と別称をまとめて長い順に1回走査し、先に当たった表層形が勝つ（最長一致）。
        正式表記が当たった区間はそのまま残す。これで次の2つを両立する:
          - 正式名称「湯の台温泉 鳥海山荘」の内部の別称「湯の台」（→湯ノ台）を壊さない
          - 別称「湯の台温泉鳥海山荘」の内部の正式表記「鳥海山」に邪魔されず全体を置き換える
        同じ長さなら正式表記を優先する（置き換えない側に倒す）。
        """
        forms: list[tuple[str, str | None]] = [(c, None) for c in self.aliases]
        forms += [(a, c) for a, c in self._alias_pairs()]
        forms.sort(key=lambda f: (-len(f[0]), f[1] is not None))

        taken = [False] * len(pattern)
        spans: list[tuple[int, int, str]] = []
        # Lookup-only 1:1 folding preserves offsets and leaves literal grep untouched.
        lookup_fold = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
        lookup_fold.update({c: c - 0x60 for c in range(0x30A1, 0x30F7)})
        lookup_pattern = pattern.translate(lookup_fold)
        for surface, canon in forms:
            lookup_surface = surface.translate(lookup_fold)
            start = lookup_pattern.find(lookup_surface)
            while start >= 0:
                end = start + len(surface)
                if not any(taken[start:end]):
                    for i in range(start, end):
                        taken[i] = True
                    if canon is not None:
                        spans.append((start, end, canon))
                    elif pattern[start:end] != surface:
                        spans.append((start, end, surface))
                start = lookup_pattern.find(lookup_surface, start + 1)
        if not spans:
            return None

        out, pos = [], 0
        for start, end, canon in sorted(spans):
            out.append(pattern[pos:start])
            out.append(canon)
            pos = end
        out.append(pattern[pos:])
        return "".join(out)

    def _alias_pairs(self) -> list[tuple[str, str]]:
        """(別称, 正式表記) を長い別称から順に。最長一致優先。"""
        pairs = [(a, canon) for canon, aliases in self.aliases.items() for a in aliases]
        return sorted(pairs, key=lambda p: -len(p[0]))

    def _hit_lines(self, pattern: str) -> list[_LineEntry]:
        return [e for e in self._lines if pattern in e.text]

    def _build_matches(self, hit_lines: list[_LineEntry], limit: int) -> list[GrepMatch]:
        per_doc: dict[str, int] = {}
        for e in hit_lines:
            per_doc[e.doc] = per_doc.get(e.doc, 0) + 1
        matches = []
        for e in hit_lines[:limit]:
            block = self._blocks[e.block_id]
            pos = block.find(e.text)
            start = pos if pos >= 0 else 0
            context, _ = center_window(
                block, start, start + len(e.text), self.settings.grep_context_max_chars
            )
            matches.append(
                GrepMatch(
                    doc=e.doc,
                    heading_path=e.heading_path,
                    line=e.text,
                    context=context.strip(),
                    match_count_in_doc=per_doc[e.doc],
                )
            )
        return matches


# ---------------------------------------------------------------------------
# CLI（動作確認用）: python -m app.catalog.knowledge_store "丸池様はなぜ青い"
# ---------------------------------------------------------------------------


def find_section_indices(store: KnowledgeStore, path: str, heading: str) -> set[int]:
    """資料名（拡張子なし・「NN編 名前」の形も可）と見出し（末尾だけも可）に合う節の番号を返す。chunks だけを見る。"""
    found: set[int] = set()
    for chunk in store.chunks:
        title = chunk.doc.removesuffix(".md")
        label = re.sub(r"^(\d+)_(.*)$", r"\1編 \2", title)
        if path not in (chunk.doc, title, label):
            continue
        headings = chunk.heading_path
        if heading not in (" > ".join(headings), headings[-1] if headings else ""):
            continue
        found.add(chunk.section_idx)
    return found


def _main() -> None:
    ap = argparse.ArgumentParser(description="ナレッジ検索の動作確認")
    ap.add_argument("query", nargs="+", help="検索クエリ（複数指定で max 融合）")
    ap.add_argument("--top-k", type=int, default=None)
    ap.add_argument("--grep", action="store_true", help="grep_knowledge を実行する")
    ap.add_argument("--rebuild", action="store_true", help="インデックスを再構築する")
    a = ap.parse_args()

    store = KnowledgeStore()
    print(f"chunks={len(store.chunks)} sections={len(store.sections)} lines={len(store._lines)}")
    if a.grep:
        res = store.grep(a.query[0])
        print(json.dumps(res.model_dump(), ensure_ascii=False, indent=1))
        return
    if a.rebuild:
        store.ensure_index(force_rebuild=True)
    res = store.search(a.query, top_k=a.top_k)
    print(f"no_hit={res.no_hit} suggestion={res.suggestion}")
    for i, h in enumerate(res.hits, 1):
        print(f"\n--- {i}. score={h.score:.4f} {h.doc} > {' > '.join(h.heading_path)}")
        print(f"    chunk({len(h.chunk_text)}字): {h.chunk_text[:160]}...")
        print(f"    section_context({len(h.section_context)}字, truncated={h.truncated})")


if __name__ == "__main__":
    _main()
