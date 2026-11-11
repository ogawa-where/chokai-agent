"""Contextual Retrieval（Anthropic 方式）の文脈文を LLM で生成する。

build_chunks("C4") の全チャンクについて
  1) 編ごとに1回だけ「文書全体の要約」を生成（同一編の全チャンクで共有）
  2) 各チャンクについて「この文書の中でこのチャンクが何を述べているか」を60〜120字で生成
し、spike/context_c5.json に {"contexts": {chunk_idx: 文脈文}, "doc_summaries": {...}} を保存する。

使い方: python gen_context.py [--limit N]
LLM は http://127.0.0.1:8000/v1 の OpenAI 互換エンドポイント（vLLM）。
"""
from __future__ import annotations

import argparse
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from chunker import CORPUS_FILES, build_chunks

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "context_c5.json"
BASE = "http://127.0.0.1:8000/v1"
MODEL = "cpatonn/Qwen3-30B-A3B-Instruct-2507-AWQ-4bit"
PARALLEL = 4

_usage = {"prompt": 0, "completion": 0, "calls": 0}
_lock = threading.Lock()


def chat(prompt: str, max_tokens: int = 300) -> str:
    for attempt in range(5):
        try:
            r = requests.post(
                f"{BASE}/chat/completions",
                json={
                    "model": MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.0,
                    "max_tokens": max_tokens,
                },
                timeout=300,
            )
            r.raise_for_status()
            d = r.json()
            u = d.get("usage", {})
            with _lock:
                _usage["prompt"] += u.get("prompt_tokens", 0)
                _usage["completion"] += u.get("completion_tokens", 0)
                _usage["calls"] += 1
            return d["choices"][0]["message"]["content"].strip()
        except Exception as e:  # noqa: BLE001
            if attempt == 4:
                raise
            time.sleep(2 * (attempt + 1))
            print(f"  retry {attempt+1}: {e}")
    return ""


def clean(s: str) -> str:
    s = s.strip()
    s = re.sub(r"^(文脈文|要約|context)\s*[:：]\s*", "", s)
    s = s.strip().strip("「」\"'")
    return " ".join(s.split())


DOC_PROMPT = """以下は「鳥海国定公園」に関するナレッジベースの1編です。

<編名>{doc}</編名>
<見出し一覧>
{outline}
</見出し一覧>
<冒頭抜粋>
{head}
</冒頭抜粋>

この編が全体として何を扱っているか（対象範囲・主要トピック・想定用途）を150〜250字の日本語で要約してください。
- 固有名詞（地名・施設名・制度名）は残すこと
- 箇条書きにせず1段落で書くこと
- 前置きや見出しを付けず、要約本文のみを出力すること"""

CHUNK_PROMPT = """<文書>
編名: {doc}
編の要約: {summary}
</文書>

この文書の中の、次の節に含まれる断片（チャンク）です。

<節>{crumb}</節>
<チャンク>
{text}
</チャンク>

このチャンクが文書全体の中でどう位置づけられ、何について述べているかを、検索でこのチャンクを見つけやすくするための文脈文として60〜120字の日本語で書いてください。
- チャンク内で省略されている主語や対象（どの山・地点・施設・制度・対象者・時期の話か）を補うこと
- チャンクに実際に書かれている内容だけを使い、推測や一般論を加えないこと
- 「このチャンクは」「本節では」などの前置きを書かず、文脈文のみを1〜2文で出力すること"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    chunks = build_chunks("C4")
    if a.limit:
        chunks = chunks[: a.limit]
    t0 = time.time()

    # 1) 編ごとの文書要約
    summaries: dict[str, str] = {}
    needed = {c.doc for c in chunks}
    for p in CORPUS_FILES:
        if p.name not in needed:
            continue
        body = p.read_text(encoding="utf-8")
        outline = "\n".join(l for l in body.splitlines()
                            if l.startswith("## ") or l.startswith("### "))
        summaries[p.name] = clean(chat(DOC_PROMPT.format(
            doc=p.name.removesuffix(".md"), outline=outline[:4000], head=body[:1500])))
        print(f"[doc] {p.name}: {summaries[p.name][:60]}…")
    t_doc = time.time() - t0

    # 2) チャンクごとの文脈文
    contexts: dict[str, str] = {}
    done = [0]

    def work(c) -> tuple[int, str]:
        out = clean(chat(CHUNK_PROMPT.format(
            doc=c.doc.removesuffix(".md"), summary=summaries[c.doc],
            crumb=c.breadcrumb, text=c.text[:3000]), max_tokens=200))
        with _lock:
            done[0] += 1
            if done[0] % 50 == 0:
                el = time.time() - t0
                print(f"  {done[0]}/{len(chunks)} chunks  {el:.0f}s "
                      f"({el/done[0]:.2f}s/chunk)")
        return c.idx, out

    with ThreadPoolExecutor(max_workers=PARALLEL) as ex:
        for idx, txt in ex.map(work, chunks):
            contexts[str(idx)] = txt

    elapsed = time.time() - t0
    lens = sorted(len(v) for v in contexts.values())
    meta = {
        "model": MODEL, "parallel": PARALLEL,
        "n_chunks": len(chunks), "elapsed_sec": round(elapsed, 1),
        "elapsed_doc_summary_sec": round(t_doc, 1),
        "llm_calls": _usage["calls"],
        "prompt_tokens": _usage["prompt"], "completion_tokens": _usage["completion"],
        "ctx_chars_mean": sum(lens) // len(lens), "ctx_chars_median": lens[len(lens) // 2],
        "ctx_chars_min": lens[0], "ctx_chars_max": lens[-1],
    }
    OUT.write_text(json.dumps(
        {"meta": meta, "doc_summaries": summaries, "contexts": contexts},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
