"""チャンク分割 C1〜C5。

- C1: h2(##) 単位。oc2026 相当のベースライン
- C2: h3(###) 単位（h2 直下の前文は独立チャンク）
- C3: C2 + 長いチャンクを行境界で約800字に再分割（表ブロックは極力壊さない）
- C4: C3 + 見出しパンくずを埋め込みテキストに前置
- C5: C4 + LLM生成の文脈文を前置（Contextual Retrieval 完全版。パンくずも残す）
- C5N: C3 + LLM生成の文脈文のみを前置（パンくずを文脈文で置換した版）

C4/C5/C5N は分割が同一なのでチャンク index も一致する（文脈文は index で引く）。

すべての分割は行境界で行う。評価アンカーは改行を含まない一意な部分文字列なので、
行を跨いで切らない限りアンカーがチャンク間で分断されることはない。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "chokai_knowledge"
# RAG対象は01〜12（要件D3）。13・14・READMEは対象外
CORPUS_FILES = sorted(
    p for p in KNOWLEDGE_DIR.glob("*.md")
    if re.match(r"^(0[1-9]|1[0-2])_", p.name)
)

CONTEXT_FILE = Path(__file__).resolve().parent / "context_c5.json"  # C5用（gen_context.py が生成）

TARGET_CHARS = 800   # C3の目標チャンク長
HARD_CHARS = 1600    # これを超えるブロックは行境界で強制分割
OVERLAP_LINES = 2    # 強制分割時に重複させる行数


@dataclass
class Chunk:
    doc: str          # ファイル名
    h2: str | None
    h3: str | None
    text: str         # 原文そのまま（アンカー照合はここに対して行う）
    embed_text: str = ""  # 埋め込み対象テキスト（C4はパンくず付き、C5は+文脈文）
    idx: int = 0
    context: str = ""  # C5: LLM生成の文脈文

    @property
    def breadcrumb(self) -> str:
        title = self.doc.removesuffix(".md")
        parts = [title] + [p for p in (self.h2, self.h3) if p]
        return "【" + " > ".join(parts) + "】"


@dataclass
class _Section:
    h2: str | None
    h3: str | None
    lines: list[str] = field(default_factory=list)


def _parse_sections(path: Path, level: int) -> list[_Section]:
    """level=2: h2単位 / level=3: h3単位（h2前文・doc前文も独立セクション）"""
    sections: list[_Section] = [_Section(None, None)]
    h2 = h3 = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## ") and not line.startswith("###"):
            h2, h3 = line[3:].strip(), None
            sections.append(_Section(h2, None, [line]))
            continue
        if level == 3 and line.startswith("### "):
            h3 = line[4:].strip()
            sections.append(_Section(h2, h3, [line]))
            continue
        sections[-1].lines.append(line)
    return [s for s in sections if "".join(s.lines).strip()]


def _blocks(lines: list[str]) -> list[list[str]]:
    """行を意味ブロックに分ける。連続する表行(|始まり)は1ブロック、他は空行区切りの段落。"""
    blocks: list[list[str]] = []
    cur: list[str] = []
    cur_is_table = False
    for line in lines:
        is_table = line.lstrip().startswith("|")
        if not line.strip():
            if cur:
                blocks.append(cur)
                cur, cur_is_table = [], False
            continue
        if cur and is_table != cur_is_table:
            blocks.append(cur)
            cur = []
        cur.append(line)
        cur_is_table = is_table
    if cur:
        blocks.append(cur)
    return blocks


def _split_section(lines: list[str]) -> list[str]:
    """1セクションを約TARGET_CHARSのテキスト群に分割（行境界のみ）。"""
    out: list[str] = []
    buf: list[str] = []
    buf_chars = 0

    def flush() -> None:
        nonlocal buf, buf_chars
        if buf:
            out.append("\n".join(buf))
            buf, buf_chars = [], 0

    for block in _blocks(lines):
        block_chars = sum(len(l) + 1 for l in block)
        if block_chars > HARD_CHARS:
            # 巨大ブロック（長い表など）: 行境界で強制分割、末尾数行を重複
            flush()
            piece: list[str] = []
            n = 0
            for line in block:
                piece.append(line)
                n += len(line) + 1
                if n >= TARGET_CHARS:
                    out.append("\n".join(piece))
                    piece = piece[-OVERLAP_LINES:]
                    n = sum(len(l) + 1 for l in piece)
            if len(piece) > OVERLAP_LINES:
                out.append("\n".join(piece))
            continue
        if buf_chars + block_chars > TARGET_CHARS and buf:
            flush()
        buf.extend(block)
        buf_chars += block_chars
    flush()
    return [t for t in out if t.strip()]


def _load_contexts() -> dict[int, str]:
    if not CONTEXT_FILE.exists():
        raise FileNotFoundError(
            f"{CONTEXT_FILE} がありません。先に `python gen_context.py` を実行してください。")
    data = json.loads(CONTEXT_FILE.read_text(encoding="utf-8"))
    return {int(k): v for k, v in data["contexts"].items()}


def build_chunks(mode: str) -> list[Chunk]:
    assert mode in {"C1", "C2", "C3", "C4", "C5", "C5N"}
    level = 2 if mode == "C1" else 3
    chunks: list[Chunk] = []
    for path in CORPUS_FILES:
        for sec in _parse_sections(path, level):
            texts = (["\n".join(sec.lines)] if mode in {"C1", "C2"}
                     else _split_section(sec.lines))
            for t in texts:
                t = t.strip()
                if t:
                    chunks.append(Chunk(path.name, sec.h2, sec.h3, t))
    ctxs = _load_contexts() if mode in {"C5", "C5N"} else {}
    for i, c in enumerate(chunks):
        c.idx = i
        c.context = ctxs.get(i, "")
        if mode == "C4":
            c.embed_text = f"{c.breadcrumb}\n{c.text}"
        elif mode == "C5":
            c.embed_text = f"{c.breadcrumb}\n{c.context}\n{c.text}"
        elif mode == "C5N":
            c.embed_text = f"{c.context}\n{c.text}"
        else:
            c.embed_text = c.text
    return chunks


if __name__ == "__main__":
    modes = ["C1", "C2", "C3", "C4"] + (["C5", "C5N"] if CONTEXT_FILE.exists() else [])
    for mode in modes:
        cs = build_chunks(mode)
        lens = sorted(len(c.text) for c in cs)
        n = len(cs)
        print(f"{mode}: {n:5d} chunks | chars mean {sum(lens)//n:5d} "
              f"median {lens[n//2]:5d} p90 {lens[int(n*0.9)]:5d} max {lens[-1]:6d}")
