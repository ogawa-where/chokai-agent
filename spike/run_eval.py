"""検索評価ランナー。

例:
  python run_eval.py --chunk C1 --model ruri
  python run_eval.py --chunk C4 --model bge --sparse
  python run_eval.py --chunk C4 --model ruri --alias
  python run_eval.py --chunk C4 --model ruri --rerank ruri_rr
"""
from __future__ import annotations

import argparse
import json
import pickle
import time
from pathlib import Path

import numpy as np

from chunker import build_chunks
from models import build_embedder, build_reranker

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
RESULTS = ROOT / "results"
EVAL_SET = ROOT.parent / "eval" / "retrieval_eval_set.jsonl"
TOPK = 10
RRF_K = 60


def load_eval():
    return [json.loads(l) for l in EVAL_SET.read_text(encoding="utf-8").splitlines() if l.strip()]


def corpus_embeddings(chunk_mode: str, model_key: str, chunks, embedder, sparse_embedder):
    """密は主モデル、疎は常にbge-m3（クロスモデルハイブリッド対応）。"""
    CACHE.mkdir(exist_ok=True)
    npz = CACHE / f"{chunk_mode}_{model_key}.npz"
    if npz.exists():
        dense = np.load(npz)["dense"]
    else:
        dense = embedder.encode_docs([c.embed_text for c in chunks])
        np.savez_compressed(npz, dense=dense)
    lex = None
    if sparse_embedder is not None:
        pkl = CACHE / f"{chunk_mode}_bge_sparse.pkl"
        if pkl.exists():
            lex = pickle.loads(pkl.read_bytes())
        else:
            _, lex = sparse_embedder.encode_docs_sparse([c.embed_text for c in chunks])
            pkl.write_bytes(pickle.dumps(lex))
    return dense, lex


def expand_aliases(question: str, aliases: dict[str, list[str]]) -> list[str]:
    """別称→正式表記の置換候補を生成。max融合用のクエリ集合を返す（先頭は原文）。"""
    variants = [question]
    # 長い別称から先にマッチ（「湯の台温泉 鳥海山荘」を「湯ノ台温泉 鳥海山荘」に壊さないため）
    pairs = sorted(
        ((a, canon) for canon, als in aliases.items() for a in als),
        key=lambda p: -len(p[0]),
    )
    for alias, canon in pairs:
        if alias in question and canon not in question:
            variants.append(question.replace(alias, canon))
    return variants[:4]


def sparse_scores(q_lex, doc_lex_list) -> np.ndarray:
    scores = np.zeros(len(doc_lex_list), dtype=np.float32)
    q_items = list(q_lex.items())
    for j, d in enumerate(doc_lex_list):
        s = 0.0
        for tok, w in q_items:
            dw = d.get(tok)
            if dw:
                s += float(w) * float(dw)
        scores[j] = s
    return scores


def rrf_fuse(rank_lists: list[np.ndarray], n: int,
             weights: list[float] | None = None) -> np.ndarray:
    fused = np.zeros(n, dtype=np.float64)
    ws = weights or [1.0] * len(rank_lists)
    for w, ranking in zip(ws, rank_lists):
        for r, idx in enumerate(ranking):
            fused[idx] += w / (RRF_K + r + 1)
    return fused


def gold_match(chunk, gold) -> bool:
    return chunk.doc == gold["doc"] and gold["anchor"] in chunk.text


def evaluate(run_name: str, chunk_mode: str, model_key: str,
             use_alias: bool, use_sparse: bool, rerank_key: str | None,
             mq_file: str | None = None, pool: int = 20,
             ensemble_key: str | None = None, dense_weight: float = 1.0):
    paraphrases = (json.loads(Path(mq_file).read_text(encoding="utf-8"))
                   if mq_file else {})
    chunks = build_chunks(chunk_mode)
    embedder = build_embedder(model_key)
    sparse_embedder = None
    if use_sparse:
        sparse_embedder = embedder if model_key == "bge" else build_embedder("bge")
    dense_docs, lex_docs = corpus_embeddings(chunk_mode, model_key, chunks, embedder, sparse_embedder)
    lex_list = list(lex_docs) if lex_docs is not None else None
    aliases = json.loads((ROOT / "aliases.json").read_text(encoding="utf-8")) if use_alias else None
    reranker = build_reranker(rerank_key) if rerank_key else None
    # 密アンサンブル: 第2の密モデル（キャッシュ必須）のランキングをRRFに追加
    ens_embedder = build_embedder(ensemble_key) if ensemble_key else None
    ens_docs = (np.load(CACHE / f"{chunk_mode}_{ensemble_key}.npz")["dense"]
                if ensemble_key else None)
    questions = load_eval()

    per_q = []
    t0 = time.time()
    for q in questions:
        variants = expand_aliases(q["question"], aliases) if aliases else [q["question"]]
        # Multi-Query: 言い換えをクエリ集合に追加（スコアはmax融合）
        variants = variants + paraphrases.get(q["id"], [])
        qv = embedder.encode_queries(variants)
        dscore = (qv @ dense_docs.T).max(axis=0)  # variant間はmax融合

        rankings = [np.argsort(-dscore)]
        if ens_embedder is not None:
            ev = ens_embedder.encode_queries(variants)
            escore = (ev @ ens_docs.T).max(axis=0)
            rankings.append(np.argsort(-escore))
        if use_sparse:
            _, q_lex = sparse_embedder.encode_queries_sparse(variants)
            sscore = np.max([sparse_scores(ql, lex_list) for ql in q_lex], axis=0)
            rankings.append(np.argsort(-sscore))
        if len(rankings) > 1:
            # 先頭（密）に dense_weight、それ以外は1.0
            ws = [dense_weight] + [1.0] * (len(rankings) - 1)
            fused = rrf_fuse(rankings, len(chunks), ws)
            order = np.argsort(-fused)
        else:
            order = rankings[0]

        if reranker:
            cand = order[:pool]
            rscore = reranker.score(q["question"], [chunks[i].embed_text for i in cand])
            order = np.concatenate([cand[np.argsort(-rscore)], order[pool:]])

        top = order[:TOPK]
        golds = q["gold"]
        first_rank = None
        matched_golds: set[int] = set()
        cover_at = {}
        for pos, ci in enumerate(top, start=1):
            for gi, g in enumerate(golds):
                if gold_match(chunks[ci], g):
                    first_rank = first_rank or pos
                    matched_golds.add(gi)
            for k in (5, 10):
                if pos == k:
                    cover_at[k] = len(matched_golds)

        # 文字数正規化: 上位から読み進めて正解到達までに要した累積文字数
        # （粒度の異なるチャンカーを公平に比べるための主指標）
        first_hit_chars = None
        cum = 0
        for ci in order[:200]:
            cum += len(chunks[ci].text)
            if any(gold_match(chunks[ci], g) for g in golds):
                first_hit_chars = cum
                break
            if cum > 24000:
                break
        per_q.append({
            "id": q["id"], "type": q["type"], "first_rank": first_rank,
            "first_hit_chars": first_hit_chars,
            "n_gold": len(golds), "covered_at5": cover_at.get(5, len(matched_golds)),
            "covered_at10": cover_at.get(10, len(matched_golds)),
            "top1_score": float(dscore[order[0]]),
            "top5": [
                {"doc": chunks[i].doc, "crumb": chunks[i].breadcrumb,
                 "score": float(dscore[i]), "snippet": chunks[i].text[:80].replace("\n", " ")}
                for i in top[:5]
            ],
        })
    elapsed = time.time() - t0

    scored = [p for p in per_q if p["type"] != "G"]
    metrics = {}
    for k in (1, 3, 5, 10):
        metrics[f"recall@{k}"] = round(
            sum(1 for p in scored if p["first_rank"] and p["first_rank"] <= k) / len(scored), 3)
    metrics["mrr@10"] = round(
        sum(1 / p["first_rank"] for p in scored if p["first_rank"]) / len(scored), 3)
    for budget in (2000, 4000, 8000):
        metrics[f"recall@{budget//1000}k字"] = round(
            sum(1 for p in scored
                if p["first_hit_chars"] and p["first_hit_chars"] <= budget) / len(scored), 3)
    hits_chars = [p["first_hit_chars"] for p in scored if p["first_hit_chars"]]
    metrics["median_hit_chars"] = int(np.median(hits_chars)) if hits_chars else None

    by_type = {}
    for t in sorted({p["type"] for p in per_q}):
        ps = [p for p in per_q if p["type"] == t]
        if t == "G":
            by_type[t] = {"n": len(ps), "mean_top1": round(float(np.mean([p["top1_score"] for p in ps])), 3)}
        else:
            by_type[t] = {
                "n": len(ps),
                "recall@5": round(sum(1 for p in ps if p["first_rank"] and p["first_rank"] <= 5) / len(ps), 3),
                "recall@10": round(sum(1 for p in ps if p["first_rank"] and p["first_rank"] <= 10) / len(ps), 3),
                "recall@4k字": round(sum(1 for p in ps if p["first_hit_chars"] and p["first_hit_chars"] <= 4000) / len(ps), 3),
            }
            if t == "E":
                by_type[t]["full_cover@10"] = round(
                    sum(1 for p in ps if p["covered_at10"] == p["n_gold"]) / len(ps), 3)

    # 型G分離度: Gのtop1スコアが非Gの正解時top1より低いほど良い（AUROC）
    g_scores = [p["top1_score"] for p in per_q if p["type"] == "G"]
    ng_scores = [p["top1_score"] for p in scored if p["first_rank"]]
    if g_scores and ng_scores:
        wins = sum(1 for g in g_scores for n in ng_scores if n > g)
        ties = sum(1 for g in g_scores for n in ng_scores if n == g)
        metrics["g_separation_auroc"] = round((wins + 0.5 * ties) / (len(g_scores) * len(ng_scores)), 3)
    metrics["mean_top1_nonG"] = round(float(np.mean(ng_scores)), 3) if ng_scores else None
    metrics["mean_top1_G"] = round(float(np.mean(g_scores)), 3) if g_scores else None

    result = {
        "run": run_name, "chunk": chunk_mode, "model": model_key,
        "alias": use_alias, "sparse": use_sparse, "rerank": rerank_key,
        "pool": pool, "ensemble": ensemble_key,
        "n_chunks": len(chunks), "n_questions": len(per_q),
        "sec_per_query": round(elapsed / len(per_q), 3),
        "metrics": metrics, "by_type": by_type,
        "failures": [
            {k: p[k] for k in ("id", "type", "first_rank", "top5")}
            for p in per_q if p["type"] != "G" and (p["first_rank"] is None or p["first_rank"] > 5)
        ],
        "per_q": [{k: p[k] for k in ("id", "type", "first_rank", "covered_at5", "covered_at10", "top1_score")}
                  for p in per_q],
    }
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"{run_name}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"\n=== {run_name} | chunks={len(chunks)} | {elapsed:.1f}s ===")
    print(" ".join(f"{k}={v}" for k, v in metrics.items()))
    for t, m in by_type.items():
        print(f"  型{t}: {m}")
    print(f"  失敗(>5位 or 圏外): {[f['id'] for f in result['failures']]}")
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunk", required=True, choices=["C1", "C2", "C3", "C4", "C5", "C5N"])
    ap.add_argument("--model", required=True,
                    choices=["ruri", "bge", "qwen06", "qwen4", "qwen8", "plamo",
                             "e5inst", "arctic", "glucose"])
    ap.add_argument("--alias", action="store_true")
    ap.add_argument("--sparse", action="store_true")
    ap.add_argument("--rerank", choices=["ruri_rr", "bge_rr", "qwen_rr06", "qwen_rr4", "qwen_rr8"])
    ap.add_argument("--pool", type=int, default=20, help="再ランク対象の候補数")
    ap.add_argument("--ensemble", choices=["qwen8", "plamo", "bge"],
                    help="第2の密モデルをRRFに追加（キャッシュ必須）")
    ap.add_argument("--mq", help="言い換えJSON（Multi-Query評価用）")
    ap.add_argument("--dw", type=float, default=1.0, help="RRFにおける密ランキングの重み")
    ap.add_argument("--name")
    a = ap.parse_args()
    name = a.name or "_".join(
        filter(None, [a.chunk, a.model, "alias" if a.alias else "", "sparse" if a.sparse else "",
                      f"ens-{a.ensemble}" if a.ensemble else "",
                      a.rerank or "", f"p{a.pool}" if a.rerank and a.pool != 20 else "",
                      f"dw{a.dw}" if a.dw != 1.0 else "", "mq" if a.mq else ""]))
    evaluate(name, a.chunk, a.model, a.alias, a.sparse, a.rerank, a.mq, a.pool, a.ensemble, a.dw)
