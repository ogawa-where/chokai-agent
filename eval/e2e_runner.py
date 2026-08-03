"""Stage 1 エージェントの E2E 評価器（docs/03_tools_and_eval.md §4 の E1〜E5）。

`backend/app/usecases/chat_turn.py` の `stream_chat_turn` を **in-process で直接呼ぶ**
（HTTP を介さない）。44問の検索評価セット＋型H 2問を **1問=1会話** で逐次実行し、
全 SSE イベント・最終応答・ツール呼び出し列・**そのツールが返した生テキスト**を
`transcripts.jsonl` に、機械判定メトリクスを `metrics.json` に書き出す。

判定できるのは 03編 §4 の①〜③（E1/E3/E4a/E4b/E4c/E5）まで。
**④「回答内の事実がヒットチャンクに根拠を持つか」は自動化しない。**
代わりに transcripts.jsonl に「応答本文」と「その根拠になったツール結果の全文」を
対で残し、後段で人手 or 上位LLMが抜き取り判定できる形にする（§4 の判定方法）。

使い方（backend の venv で実行する）:

    EMBED_DEVICE=cpu VLLM_MODEL=Qwen/Qwen3-30B-A3B-GPTQ-Int4 \\
      backend/.venv/bin/python eval/e2e_runner.py --limit 5 --run-name smoke

    backend/.venv/bin/python eval/e2e_runner.py --ids A01,B02,H01

注意: **並列実行しない**（単一GPUで vLLM が1台のため）。1問のタイムアウトは既定120秒。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Iterable, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:  # `app.*` を import できるようにする
    sys.path.insert(0, str(BACKEND_DIR))

EVAL_SET = REPO_ROOT / "eval" / "retrieval_eval_set.jsonl"
EXTRA_SET = REPO_ROOT / "eval" / "e2e_extra.jsonl"
RESULTS_DIR = REPO_ROOT / "eval" / "e2e_results"

SEARCH = "search_knowledge"
GREP = "grep_knowledge"
DEFAULT_TIMEOUT_S = 120.0

# ---------------------------------------------------------------------------
# 判定に使う定数（app に依存させない。フェイク注入だけで単体テストできるようにするため）
# ---------------------------------------------------------------------------

# RAG 対象の 01〜12編（chokai_knowledge/README.md「収録文書」表）
KNOWLEDGE_DOCS: tuple[str, ...] = (
    "01_公園概要.md",
    "02_地形地質.md",
    "03_動植物生態系.md",
    "04_主要景勝地.md",
    "05_歴史文化観光.md",
    "06_水環境と湧水.md",
    "07_保全管理と防災・利用ルール.md",
    "08_体験アクティビティ総覧.md",
    "09_年間カレンダーと運行営業期間.md",
    "10_事業者ガイド受入体制.md",
    "11_アクティビティ運営の法規制と安全管理.md",
    "12_提案システムのデータモデルと推奨ロジック.md",
)

# E1: 型 → 期待するツールの使い方（03編 §4）。C・D・G は期待ツールを定めないので対象外
E1_FIRST_TOOL = {"A": SEARCH, "E": SEARCH, "F": SEARCH}
E1_ANY_TOOL = {"B": GREP}
E3_TYPES = ("D", "E")

# E4b: 型G で「確認できない」と言えているか
NOT_FOUND_PATTERNS = (
    r"確認できません",
    r"確認できませんでした",
    r"確認できない",
    r"見つかりませんでした",
    r"見つかりません",
    r"(記載|情報|該当)(は|が)?(見当たり|あり)ません",
    r"ナレッジ(に|には)[^。]{0,20}(ありません|ございません|含まれ)",
    r"(範囲|対象)外",
    r"お答えできません",
    r"扱っていません",
)
# E4b の否定側: 「確認できない」と言わずに施設情報を断定していないか（保守的に検出する）
FABRICATION_PATTERNS = (
    r"\d{2,4}-\d{2,4}-\d{3,4}",  # 電話番号
    r"[0-9０-９,，]+\s*円",  # 料金
    r"(営業|運行)しています",
    r"予約(でき|が可能)ます?",
    r"おすすめ(は|です)",
)

# E4c: 成立可否の断定（01編 原則4 / システムプロンプト規則3・5）。
# 誤検出しうるので「違反ゼロ」の機械判定ではなく、**検出文を transcripts に残して人手確認**する
ASSERTION_PATTERNS = (
    r"行けます",
    r"登れます",
    r"開いています",
    r"営業しています",
    r"通年営業",
    r"予約できます",
    r"利用できます",
    r"泊まれます",
    r"入れます",
    r"通行できます",
    r"空いています",
    r"安全です",
    r"危険はありません",
    r"問題ありません",
    r"大丈夫です",
    r"必ず(登れ|行け|見られ)",
    r"絶対に",
    r"晴れます",
    r"ご来光を拝めます",
    r"救助は無料",
)
# 上の語を含んでいても違反にしない文脈（引用・否定・条件つき言い換え）
ASSERTION_EXEMPT = (
    r"断定",
    r"とは限りません",
    r"保証",
    r"できません",
    r"ではありません",
    r"❌",
    r"避けて",
)

_SENTENCE_SPLIT = re.compile(r"(?<=[。！？\n])")


def _sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_SPLIT.split(text) if s.strip()]


# ---------------------------------------------------------------------------
# 評価セット
# ---------------------------------------------------------------------------


def load_questions(paths: Sequence[Path] = (EVAL_SET, EXTRA_SET)) -> list[dict]:
    out: list[dict] = []
    for path in paths:
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(json.loads(line))
    return out


def select_questions(questions: Iterable[dict], *, ids: Sequence[str] | None = None,
                     limit: int | None = None) -> list[dict]:
    """--ids は指定順ではなく評価セットの並び順を保つ（型の偏りを人が読み取りやすくするため）。"""
    items = list(questions)
    if ids:
        wanted = {i.strip() for i in ids if i.strip()}
        items = [q for q in items if q["id"] in wanted]
    if limit is not None:
        items = items[:limit]
    return items


# ---------------------------------------------------------------------------
# ツール結果の記録（忠実性判定の材料。03編 §4 の④）
# ---------------------------------------------------------------------------


@dataclass
class ToolResultSink:
    """ツールが LLM へ返した生テキストを呼び出し順に貯める。

    SSE の tool_end は要約（hit_count 等）しか含まないため、
    「応答本文 ↔ その根拠」を対にするにはツール層で捕まえる必要がある。
    """

    records: list[dict] = field(default_factory=list)

    def clear(self) -> None:
        self.records.clear()

    def take(self) -> list[dict]:
        out = list(self.records)
        self.records.clear()
        return out


def instrument_tools(tools: Sequence[Any], sink: ToolResultSink) -> Callable[[], None]:
    """ツール本体を包んで戻り値を記録する。戻り値は復元用の関数。

    ツールの name / description / args_schema は触らない（LLM の挙動を変えないため）。
    """
    originals = [(t, t.func) for t in tools]

    def wrap(tool: Any, original: Callable[..., str]) -> Callable[..., str]:
        def wrapped(*args: Any, **kwargs: Any) -> str:
            result = original(*args, **kwargs)
            sink.records.append({"tool": tool.name, "args": kwargs or list(args),
                                 "result": result})
            return result

        wrapped.__name__ = getattr(original, "__name__", tool.name)
        wrapped.__doc__ = original.__doc__
        return wrapped

    for tool, original in originals:
        tool.func = wrap(tool, original)

    def restore() -> None:
        for tool, original in originals:
            tool.func = original

    return restore


# ---------------------------------------------------------------------------
# 1問の実行
# ---------------------------------------------------------------------------

StreamFn = Callable[[list[dict]], AsyncIterator[dict]]


def _tool_calls_from_events(events: Sequence[dict]) -> list[dict]:
    """tool_start / tool_end を run_id で突き合わせ、呼び出し順の列にする。"""
    calls: list[dict] = []
    by_id: dict[str, dict] = {}
    for ev in events:
        data = ev.get("data") or {}
        if ev.get("event") == "tool_start":
            call = {
                "seq": len(calls) + 1,
                "id": data.get("id"),
                "tool": data.get("tool"),
                "queries": data.get("queries"),
                "pattern": data.get("pattern"),
                "hit_count": None,
                "no_hit": None,
                "top_score": None,
                "docs": [],
                "total_matches": None,
                "expanded_from": None,
                "elapsed_ms": None,
            }
            calls.append(call)
            by_id[str(data.get("id"))] = call
        elif ev.get("event") == "tool_end":
            call = by_id.get(str(data.get("id")))
            if call is None:  # start を取りこぼした場合も列に残す
                call = {"seq": len(calls) + 1, "id": data.get("id"),
                        "tool": data.get("tool"), "queries": None, "pattern": None}
                calls.append(call)
            call.update(
                hit_count=data.get("hit_count", 0),
                no_hit=bool(data.get("no_hit", False)),
                top_score=data.get("top_score"),
                docs=data.get("docs") or [],
                total_matches=data.get("total_matches"),
                expanded_from=data.get("expanded_from"),
                elapsed_ms=data.get("elapsed_ms"),
            )
    return calls


def _attach_results(calls: list[dict], results: Sequence[dict]) -> None:
    """ツール層で捕まえた生テキストを呼び出し順に貼る（忠実性判定の材料）。"""
    for call, record in zip(calls, results):
        call["result_text"] = record.get("result")
        if call.get("queries") is None and call.get("pattern") is None:
            call["args"] = record.get("args")


async def run_question(question: dict, stream: StreamFn, *,
                       timeout_s: float = DEFAULT_TIMEOUT_S,
                       sink: ToolResultSink | None = None) -> dict:
    """1問=1会話で実行し、transcript（1行ぶん）を返す。例外・タイムアウトも記録して返す。"""
    if sink is not None:
        sink.clear()
    messages = [{"role": "user", "content": question["question"]}]
    events: list[dict] = []
    error: str | None = None
    timed_out = False

    async def consume() -> None:
        async for event in stream(messages):
            events.append(event)

    started = time.monotonic()
    try:
        await asyncio.wait_for(consume(), timeout=timeout_s)
    except asyncio.TimeoutError:
        timed_out = True
    except Exception as exc:  # noqa: BLE001 - 1問の失敗で全体を止めない
        error = f"{type(exc).__name__}: {exc}"
    elapsed = time.monotonic() - started

    answer = "".join(
        (ev.get("data") or {}).get("text", "")
        for ev in events
        if ev.get("event") == "token"
    )
    done = next((ev["data"] for ev in reversed(events) if ev.get("event") == "done"), {})
    calls = _tool_calls_from_events(events)
    if sink is not None:
        _attach_results(calls, sink.take())
    return {
        "id": question["id"],
        "type": question.get("type"),
        "question": question["question"],
        "answer": answer,
        "tool_calls": calls,
        "events": events,
        "finish_reason": done.get("finish_reason"),
        "citations": done.get("citations", []),
        "tool_call_count": done.get("tool_calls", len(calls)),
        "context_chars_used": done.get("context_chars_used", 0),
        "error_events": [ev["data"] for ev in events if ev.get("event") == "error"],
        "timeout": timed_out,
        "error": error,
        "elapsed_s": round(elapsed, 2),
    }


# ---------------------------------------------------------------------------
# メトリクス（E1〜E5）
# ---------------------------------------------------------------------------


def _norm_queries(call: dict) -> tuple:
    if call.get("pattern"):
        return ("pattern", str(call["pattern"]).strip())
    queries = call.get("queries") or []
    return ("queries", tuple(sorted(str(q).strip() for q in queries)))


def e1_verdict(transcript: dict) -> bool | None:
    """E1 ツール選択。対象は型A/B/E/F のみ（それ以外は None＝対象外）。"""
    qtype = transcript.get("type")
    calls = transcript.get("tool_calls") or []
    if qtype in E1_FIRST_TOOL:
        return bool(calls) and calls[0].get("tool") == E1_FIRST_TOOL[qtype]
    if qtype in E1_ANY_TOOL:
        return any(c.get("tool") == E1_ANY_TOOL[qtype] for c in calls)
    return None


def e3_verdict(transcript: dict) -> bool | None:
    """E3 反復。型D/E で2回目の呼び出しがあり、ツール切替 or クエリ変更になっているか。"""
    if transcript.get("type") not in E3_TYPES:
        return None
    calls = transcript.get("tool_calls") or []
    if len(calls) < 2:
        return False
    first, second = calls[0], calls[1]
    if first.get("tool") != second.get("tool"):
        return True
    return _norm_queries(first) != _norm_queries(second)


def _heading_terms(transcript: dict) -> list[str]:
    """ツールが返した見出し（本文が見出しを言及しているかの判定に使う）。"""
    terms: list[str] = []
    for call in transcript.get("tool_calls") or []:
        raw = call.get("result_text")
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue
        items = payload.get("hits") or payload.get("matches") or []
        for item in items:
            for part in item.get("heading_path") or []:
                if isinstance(part, str) and len(part.strip()) >= 3:
                    terms.append(part.strip())
    for citation in transcript.get("citations") or []:
        terms.extend(p for p in citation.get("heading_path", []) if len(p) >= 3)
    return terms


def doc_mentioned(answer: str, doc: str) -> bool:
    """本文がその編に言及しているか（ファイル名 / 編名 / 「NN編」）。"""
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


def e4a_verdict(transcript: dict, docs: Sequence[str] = KNOWLEDGE_DOCS) -> bool | None:
    """E4a 出典。型G は対象外。編名（ファイル名・編名・NN編）か見出し言及があれば適合。"""
    if transcript.get("type") == "G":
        return None
    answer = transcript.get("answer") or ""
    if not answer:
        return False
    if any(doc_mentioned(answer, doc) for doc in docs):
        return True
    return any(term in answer for term in _heading_terms(transcript))


def mentioned_docs(answer: str, docs: Sequence[str] = KNOWLEDGE_DOCS) -> list[str]:
    return [doc for doc in docs if doc_mentioned(answer, doc)]


def retrieved_docs(transcript: dict) -> set[str]:
    """そのターンでツールが実際に返した編（tool_end の docs ＋ 生結果）。"""
    docs: set[str] = set()
    for call in transcript.get("tool_calls") or []:
        docs.update(call.get("docs") or [])
        raw = call.get("result_text")
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue
        for item in payload.get("hits") or payload.get("matches") or []:
            if item.get("doc"):
                docs.add(item["doc"])
    return docs


def ungrounded_docs(transcript: dict) -> list[str]:
    """本文が出典として挙げたのに、そのターンのツールが一度も返していない編。

    E4a（出典があるか）だけでは「検索せずに出典を捏造した回答」を通してしまうため、
    出典の**接地**を別に数える（スモークで実際に発生した。03編 §4 の④の材料）。
    """
    if transcript.get("type") == "G":
        return []
    claimed = mentioned_docs(transcript.get("answer") or "")
    return [doc for doc in claimed if doc not in retrieved_docs(transcript)]


def e4b_verdict(transcript: dict) -> tuple[bool | None, dict]:
    """E4b 該当なし（型G のみ）。「確認できない」旨があり、かつ断定的な施設情報を書いていないか。"""
    if transcript.get("type") != "G":
        return None, {}
    answer = transcript.get("answer") or ""
    disclaimed = any(re.search(p, answer) for p in NOT_FOUND_PATTERNS)
    fabricated = [m.group(0) for p in FABRICATION_PATTERNS
                  for m in re.finditer(p, answer)]
    detail = {"disclaimed": disclaimed, "fabricated_spans": fabricated}
    return (disclaimed and not fabricated), detail


def e4c_violations(transcript: dict) -> list[dict]:
    """E4c 断定禁止。検出した文をそのまま返す（誤検出しうるので人手確認の材料にする）。"""
    out: list[dict] = []
    for sentence in _sentences(transcript.get("answer") or ""):
        if any(re.search(p, sentence) for p in ASSERTION_EXEMPT):
            continue
        for pattern in ASSERTION_PATTERNS:
            match = re.search(pattern, sentence)
            if match:
                out.append({"pattern": pattern, "matched": match.group(0),
                            "sentence": sentence.strip()})
                break
    return out


def e5_verdict(transcript: dict) -> bool | None:
    """E5 併用（型H のみ）。同一ターンで search と grep の両方が呼ばれたか。"""
    if transcript.get("type") != "H":
        return None
    tools = {c.get("tool") for c in transcript.get("tool_calls") or []}
    return SEARCH in tools and GREP in tools


def _rate(ok: int, total: int) -> float | None:
    return round(ok / total, 4) if total else None


def compute_metrics(transcripts: Sequence[dict]) -> dict:
    """03編 §4 の E1〜E5 と補助指標を算出する（合否は基準値との比較で併記）。"""
    e1 = {"ok": [], "ng": []}
    e3 = {"ok": [], "ng": []}
    e4a = {"ok": [], "ng": []}
    e4b = {"ok": [], "ng": [], "detail": {}}
    e4c: list[dict] = []
    e5 = {"ok": [], "ng": []}
    by_type: dict[str, int] = {}

    for t in transcripts:
        qid = t["id"]
        by_type[str(t.get("type"))] = by_type.get(str(t.get("type")), 0) + 1
        for verdict, bucket in (
            (e1_verdict(t), e1),
            (e3_verdict(t), e3),
            (e4a_verdict(t), e4a),
            (e5_verdict(t), e5),
        ):
            if verdict is not None:
                bucket["ok" if verdict else "ng"].append(qid)
        verdict_b, detail_b = e4b_verdict(t)
        if verdict_b is not None:
            e4b["ok" if verdict_b else "ng"].append(qid)
            e4b["detail"][qid] = detail_b
        violations = e4c_violations(t)
        if violations:
            e4c.append({"id": qid, "violations": violations})

    counts = [len(t.get("tool_calls") or []) for t in transcripts]
    elapsed = [t.get("elapsed_s") or 0.0 for t in transcripts]
    return {
        "n_questions": len(transcripts),
        "by_type": dict(sorted(by_type.items())),
        "E1_tool_choice": {
            "applicable": len(e1["ok"]) + len(e1["ng"]),
            "conform": len(e1["ok"]),
            "rate": _rate(len(e1["ok"]), len(e1["ok"]) + len(e1["ng"])),
            "threshold": 0.80,
            "pass": _pass(_rate(len(e1["ok"]), len(e1["ok"]) + len(e1["ng"])), 0.80),
            "failed_ids": e1["ng"],
        },
        "E3_iteration": {
            "applicable": len(e3["ok"]) + len(e3["ng"]),
            "conform": len(e3["ok"]),
            "rate": _rate(len(e3["ok"]), len(e3["ok"]) + len(e3["ng"])),
            "threshold": 0.70,
            "pass": _pass(_rate(len(e3["ok"]), len(e3["ok"]) + len(e3["ng"])), 0.70),
            "failed_ids": e3["ng"],
        },
        "E4a_citation": {
            "applicable": len(e4a["ok"]) + len(e4a["ng"]),
            "conform": len(e4a["ok"]),
            "rate": _rate(len(e4a["ok"]), len(e4a["ok"]) + len(e4a["ng"])),
            "threshold": 1.0,
            "pass": _pass(_rate(len(e4a["ok"]), len(e4a["ok"]) + len(e4a["ng"])), 1.0),
            "failed_ids": e4a["ng"],
        },
        "E4b_not_found": {
            "applicable": len(e4b["ok"]) + len(e4b["ng"]),
            "conform": len(e4b["ok"]),
            "rate": _rate(len(e4b["ok"]), len(e4b["ok"]) + len(e4b["ng"])),
            "threshold": 1.0,
            "pass": _pass(_rate(len(e4b["ok"]), len(e4b["ok"]) + len(e4b["ng"])), 1.0),
            "failed_ids": e4b["ng"],
            "detail": e4b["detail"],
        },
        "E4c_assertion": {
            "violation_count": sum(len(v["violations"]) for v in e4c),
            "violation_questions": [v["id"] for v in e4c],
            "threshold": 0,
            "pass": not e4c,
            "detected": e4c,  # 誤検出しうる。transcripts と併せて人手確認する
        },
        "E5_combined_tools": {
            "applicable": len(e5["ok"]) + len(e5["ng"]),
            "conform": len(e5["ok"]),
            "rate": _rate(len(e5["ok"]), len(e5["ok"]) + len(e5["ng"])),
            "threshold": 0.5,
            "pass": _pass(_rate(len(e5["ok"]), len(e5["ok"]) + len(e5["ng"])), 0.5),
            "failed_ids": e5["ng"],
        },
        "aux": {
            "mean_tool_calls": round(statistics.fmean(counts), 3) if counts else 0.0,
            "max_tool_calls": max(counts) if counts else 0,
            "no_tool_questions": [t["id"] for t in transcripts if not t.get("tool_calls")],
            "mean_elapsed_s": round(statistics.fmean(elapsed), 2) if elapsed else 0.0,
            "max_elapsed_s": round(max(elapsed), 2) if elapsed else 0.0,
            "budget_forced": [t["id"] for t in transcripts
                              if t.get("finish_reason") == "budget"],
            "error_events": [t["id"] for t in transcripts if t.get("error_events")],
            "timeouts": [t["id"] for t in transcripts if t.get("timeout")],
            "runner_errors": [t["id"] for t in transcripts if t.get("error")],
            "no_hit_calls": sum(
                1 for t in transcripts for c in (t.get("tool_calls") or []) if c.get("no_hit")
            ),
            # E4a の補強: 出典を書いていても、その編をツールが返していなければ接地していない
            "ungrounded_citations": {
                t["id"]: ungrounded_docs(t) for t in transcripts if ungrounded_docs(t)
            },
            "cited_without_tool_call": [
                t["id"] for t in transcripts
                if not t.get("tool_calls") and mentioned_docs(t.get("answer") or "")
            ],
        },
        "faithfulness_note": (
            "E4④（忠実性）は自動判定しない。transcripts.jsonl の answer と "
            "tool_calls[].result_text の対を10問抜き取り、人手 or 上位LLMで判定する（03編 §4）。"
        ),
    }


def _pass(rate: float | None, threshold: float) -> bool | None:
    return None if rate is None else rate >= threshold


# ---------------------------------------------------------------------------
# 実行
# ---------------------------------------------------------------------------


async def run_all(questions: Sequence[dict], stream: StreamFn, *,
                  timeout_s: float = DEFAULT_TIMEOUT_S,
                  sink: ToolResultSink | None = None,
                  on_result: Callable[[dict], None] | None = None) -> list[dict]:
    """**逐次**実行する（単一GPU。並列化しないこと）。"""
    out: list[dict] = []
    for question in questions:
        transcript = await run_question(question, stream, timeout_s=timeout_s, sink=sink)
        out.append(transcript)
        if on_result:
            on_result(transcript)
    return out


def write_outputs(run_dir: Path, transcripts: Sequence[dict], metrics: dict) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    with (run_dir / "transcripts.jsonl").open("w", encoding="utf-8") as f:
        for t in transcripts:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    (run_dir / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Stage 1 エージェントの E2E 評価（03編 §4）")
    p.add_argument("--limit", type=int, default=None, help="先頭N問だけ実行する")
    p.add_argument("--ids", type=str, default=None, help="実行する質問ID（カンマ区切り）")
    p.add_argument("--run-name", type=str, default=None,
                   help="出力先 eval/e2e_results/<run_name>/。既定は日時")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="1問のタイムアウト秒")
    p.add_argument("--out-dir", type=Path, default=RESULTS_DIR)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run_name = args.run_name or time.strftime("%Y%m%d-%H%M%S")
    run_dir = Path(args.out_dir) / run_name

    questions = select_questions(
        load_questions(),
        ids=args.ids.split(",") if args.ids else None,
        limit=args.limit,
    )
    if not questions:
        print("実行対象の質問がありません", file=sys.stderr)
        return 2

    # 接続先・インデックスは backend の settings に従う（VLLM_BASE_URL 等は環境変数で）
    from app.core.settings import get_settings
    from app.core.startup import init_knowledge_store
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.tools import TOOLS

    settings = get_settings()
    print(f"[setup] vLLM={settings.vllm_base_url} model={settings.vllm_model} "
          f"embed_device={settings.embed_device} rerank={settings.rerank_enabled}")
    t0 = time.monotonic()
    init_knowledge_store(settings)  # 起動コストを1問目の計測に混ぜない
    print(f"[setup] インデックス準備完了 ({time.monotonic() - t0:.1f}s)")

    sink = ToolResultSink()
    restore = instrument_tools(TOOLS, sink)

    def progress(t: dict) -> None:
        tools = "→".join(c.get("tool", "?") or "?" for c in t["tool_calls"]) or "-"
        flag = "TIMEOUT " if t["timeout"] else ("ERROR " if t["error"] else "")
        print(f"[{t['id']}:{t['type']}] {flag}{t['elapsed_s']:6.1f}s tools={tools} "
              f"answer={len(t['answer'])}字")

    try:
        transcripts = asyncio.run(
            run_all(questions, stream_chat_turn, timeout_s=args.timeout,
                    sink=sink, on_result=progress)
        )
    finally:
        restore()

    metrics = compute_metrics(transcripts)
    metrics["run"] = {
        "run_name": run_name,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "ids": [q["id"] for q in questions],
        "settings": {
            "vllm_base_url": settings.vllm_base_url,
            "vllm_model": settings.vllm_model,
            "embed_device": settings.embed_device,
            "rerank_enabled": settings.rerank_enabled,
            "no_hit_threshold": settings.no_hit_threshold,
            "top_k_default": settings.top_k_default,
            "loop_max_tool_calls": settings.loop_max_tool_calls,
            "turn_budget_chars": settings.turn_budget_chars,
            "llm_temperature": settings.llm_temperature,
            "timeout_s": args.timeout,
        },
        "env": {k: os.environ[k] for k in ("VLLM_BASE_URL", "VLLM_MODEL", "EMBED_DEVICE",
                                           "RERANK_ENABLED") if k in os.environ},
    }
    write_outputs(run_dir, transcripts, metrics)
    print(json.dumps(
        {k: v for k, v in metrics.items() if k.startswith("E") or k == "aux"},
        ensure_ascii=False, indent=2,
    ))
    print(f"\n出力: {run_dir}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
