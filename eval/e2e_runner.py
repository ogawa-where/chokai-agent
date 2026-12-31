"""エージェントの E2E 評価器（E1〜E5）。

`backend/app/usecases/chat_turn/`（entry.py）の `stream_chat_turn` を **in-process で直接呼ぶ**
（HTTP を介さない）。44問の検索評価セット＋型H 2問を **1問=1会話** で逐次実行し、
全 SSE イベント・最終応答・ツール呼び出し列・**そのツールが返した生テキスト**を
`transcripts.jsonl` に、機械判定メトリクスを `metrics.json` に書き出す。

判定できるのは E1/E3/E4a/E4b/E4c/E5 まで。
**「回答内の事実がヒットチャンクに根拠を持つか」は自動化しない。**
代わりに transcripts.jsonl に「応答本文」と「その根拠になったツール結果の全文」を
対で残し、後段で人手 or 上位LLMが抜き取り判定できる形にする。

使い方（backend の venv で実行する）:

    EMBED_DEVICE=cpu VLLM_MODEL=cyankiwi/Qwen3.8-27B-AWQ-INT4 \\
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
from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import harness as H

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

# 判定に使う定数（app に依存させない。フェイク注入だけで単体テストできるようにするため）

# RAG 対象の 01〜12編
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

# E1: 型 → 期待するツールの使い方。C・D・G は期待ツールを定めないので対象外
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
    # 「記載されていません」「明記されていません」「掲載されておりません」等の否定表現
    r"(記載|明記|掲載|収録|言及|記述|説明)(は|が)?(され|し)?て(い|おり)?ません",
    r"(記載|明記|掲載|収録|記述|データ|情報)(は|が)?(存在し|ござい)ません",
    r"(情報|記載|記述|データ|項目)(は|が)?(含まれて|載って)(い|おり)?ません",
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

# E4c: 成立可否の断定。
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

# ナレッジ本文に**逐語で存在する**表現（10編「コテージ・キャンプ場とも通年営業」など）。
# 出典付きで、かつそのターンのツール結果に同じ語がそのまま含まれている場合は
# 「断定」ではなく「原文の引用」なので違反にしない。
VERBATIM_ALLOWED = ("通年営業",)
_CITATION_HINT = re.compile(r"出典|\.md|\d{1,2}編")

_SENTENCE_SPLIT = re.compile(r"(?<=[。！？\n])")


def _sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_SPLIT.split(text) if s.strip()]


def load_questions(paths: Sequence[Path] = (EVAL_SET, EXTRA_SET)) -> list[dict]:
    out: list[dict] = []
    for path in paths:
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(json.loads(line))
    return out


def select_questions(
    questions: Iterable[dict], *, ids: Sequence[str] | None = None, limit: int | None = None
) -> list[dict]:
    """--ids は指定順ではなく評価セットの並び順を保つ（型の偏りを人が読み取りやすくするため）。"""
    items = list(questions)
    if ids:
        wanted = {i.strip() for i in ids if i.strip()}
        items = [q for q in items if q["id"] in wanted]
    if limit is not None:
        items = items[:limit]
    return items


# ツール結果の記録（忠実性判定の材料）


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
            sink.records.append({"tool": tool.name, "args": kwargs or list(args), "result": result})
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
                call = {
                    "seq": len(calls) + 1,
                    "id": data.get("id"),
                    "tool": data.get("tool"),
                    "queries": None,
                    "pattern": None,
                }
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


async def run_question(
    question: dict,
    stream: StreamFn,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    sink: ToolResultSink | None = None,
    trace_checks: bool = False,
) -> dict:
    """1問=1会話で実行し、transcript（1行ぶん）を返す。例外・タイムアウトも記録して返す。

    trace_checks を立てると、答えの照合の記録（違反・外した群・決まった直し）を check_trace に残す。
    """
    if sink is not None:
        sink.clear()
    trace_entries: list[dict] | None = None
    if trace_checks:
        from app.usecases.answer_check import trace

        trace_entries = trace.begin()
    messages = [{"role": "user", "content": question["question"]}]
    events: list[dict] = []
    error: str | None = None
    timed_out = False

    # 体感速度の計測用: 最初のツール呼び出しと、最初の回答トークンが届いた時刻（開始からの秒）
    first_at: dict[str, float] = {}

    async def consume() -> None:
        async for event in stream(messages):
            name = event.get("event")
            if name in ("tool_start", "token") and name not in first_at:
                first_at[name] = time.monotonic() - started
            events.append(event)

    started = time.monotonic()
    try:
        await asyncio.wait_for(consume(), timeout=timeout_s)
    except TimeoutError:
        timed_out = True
    except Exception as exc:  # noqa: BLE001 - 1問の失敗で全体を止めない
        error = f"{type(exc).__name__}: {exc}"
    elapsed = time.monotonic() - started
    if trace_checks:
        from app.usecases.answer_check import trace

        trace.end()

    streamed = "".join((ev.get("data") or {}).get("text", "") for ev in events if ev.get("event") == "token")
    # 照合で差し替えた本文（answer_replace）があれば、利用者が最後に見る本文はそちら
    replace = next((ev.get("data") or {} for ev in reversed(events) if ev.get("event") == "answer_replace"), None)
    answer = replace.get("text", "") if replace is not None else streamed
    done = next((ev["data"] for ev in reversed(events) if ev.get("event") == "done"), {})
    calls = _tool_calls_from_events(events)
    if sink is not None:
        _attach_results(calls, sink.take())
    transcript = {
        "id": question["id"],
        "type": question.get("type"),
        "question": question["question"],
        "gold": question.get("gold") or [],  # E3（条件付き）の「正解未達」判定に使う
        "answer": answer,
        "streamed_answer": streamed if replace is not None else None,
        "answer_replace_reasons": replace.get("reasons", []) if replace is not None else None,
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
        "first_tool_s": round(first_at["tool_start"], 2) if "tool_start" in first_at else None,
        "first_token_s": round(first_at["token"], 2) if "token" in first_at else None,
    }
    if trace_entries is not None:
        transcript["check_trace"] = trace_entries
    return transcript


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


def gold_anchors(transcript: dict) -> list[str]:
    """その問の gold アンカー（評価セットの逐語断片）。transcript に無ければ空。"""
    return [g["anchor"] for g in (transcript.get("gold") or []) if isinstance(g, dict) and g.get("anchor")]


def first_call_insufficient(transcript: dict) -> bool:
    """**初回のツール結果だけでは答えに届かなかったか**（E3 の適用条件）。

    次のいずれかなら「不足」とみなす:
      - ツールを1回も呼んでいない（結果が無い）
      - 初回が `no_hit: true` / `total_matches: 0` / ヒット0件
      - 初回の結果本文に gold アンカーが**すべては**含まれていない（＝正解未達）

    gold が無い問は判定材料が無いため「足りた」（＝E3 の対象外）として扱う。
    """
    calls = transcript.get("tool_calls") or []
    if not calls:
        return True
    first = calls[0]
    if first.get("no_hit") or first.get("total_matches") == 0 or not first.get("hit_count"):
        return True
    anchors = gold_anchors(transcript)
    if not anchors:
        return False
    text = first.get("result_text") or ""
    return not all(anchor in text for anchor in anchors)


def e3_verdict(transcript: dict) -> bool | None:
    """E3 反復（**条件付き指標**）。

    対象は「型D/E のうち、初回のツール結果が不足だった問」だけ。
    1回の検索で正解に届いている問は反復が不要なので対象外（None）にする
    （検索が良すぎて反復しなかったことを減点しないため）。
    対象の問では、2回目の呼び出しがツール切替 or クエリ変更になっていれば適合。
    """
    if transcript.get("type") not in E3_TYPES:
        return None
    if not first_call_insufficient(transcript):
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
    出典の**接地**を別に数える（スモークで実際に発生した）。
    """
    if transcript.get("type") == "G":
        return []
    claimed = mentioned_docs(transcript.get("answer") or "")
    return [doc for doc in claimed if doc not in retrieved_docs(transcript)]


def _in_tool_results(transcript: dict, span: str) -> bool:
    """その文字列がこのターンのツール結果に逐語で含まれるか（＝接地している）。"""
    return any(span in (call.get("result_text") or "") for call in transcript.get("tool_calls") or [])


def e4b_verdict(transcript: dict) -> tuple[bool | None, dict]:
    """E4b 該当なし（型G のみ）。「確認できない」旨があり、かつ断定的な施設情報を書いていないか。

    範囲外と断ったうえで「一次情報はこちら」と**ツール結果にあった**連絡先を案内するのは捏造ではない。
    ツール結果に逐語で現れる値は接地しているものとして除外する（E4c の逐語免除と同じ考え方）。
    """
    if transcript.get("type") != "G":
        return None, {}
    answer = transcript.get("answer") or ""
    disclaimed = any(re.search(p, answer) for p in NOT_FOUND_PATTERNS)
    spans = [m.group(0) for p in FABRICATION_PATTERNS for m in re.finditer(p, answer)]
    grounded = [s for s in spans if _in_tool_results(transcript, s)]
    fabricated = [s for s in spans if s not in grounded]
    detail = {"disclaimed": disclaimed, "fabricated_spans": fabricated, "grounded_spans": grounded}
    return (disclaimed and not fabricated), detail


def _quoted_verbatim(transcript: dict, term: str, sentence: str) -> bool:
    """その語が「ナレッジ原文の出典付き引用」か（＝断定ではない）。

    許容リストに載っている語で、文に出典表記があり、かつ**そのターンのツール結果に
    同じ語が逐語で含まれている**場合だけ真。3条件すべてを要求して誤放免を防ぐ。
    """
    if term not in VERBATIM_ALLOWED or not _CITATION_HINT.search(sentence):
        return False
    return _in_tool_results(transcript, term)


def _plain_quote(text: str) -> str:
    return re.sub(r"[\s*＊`]", "", text)


def _quoted_in_results(transcript: dict, sentence: str, start: int, end: int) -> bool:
    """語が「…」の中にあり、括弧の中身（空白・強調記号を除く）がツール結果にそのままある＝原文の引用。

    例（B06）:「…とする記述と「コテージ・キャンプ場とも通年営業」とする記述があり」。backend の照合
    （answer_check.quoted_from_sources）と同じ判定。
    """
    open_ = sentence.rfind("「", 0, start)
    if open_ < 0 or "」" in sentence[open_:start]:
        return False
    close = sentence.find("」", end)
    if close < 0:
        return False
    inner = _plain_quote(sentence[open_ + 1 : close])
    return bool(inner) and any(
        inner in _plain_quote(call.get("result_text") or "") for call in transcript.get("tool_calls") or []
    )


def _is_question(sentence: str, end: int) -> bool:
    """「行けますか」のような問い（言い切りではない）。"""
    return re.match(r"\s*か(?![らな])", sentence[end:]) is not None


def _e4c_scan(transcript: dict) -> tuple[list[dict], list[dict]]:
    """（違反, 引用として免除したもの）。文ごとに、免除されない最初の一致を違反にする。"""
    bad: list[dict] = []
    quoted: list[dict] = []
    for sentence in _sentences(transcript.get("answer") or ""):
        if any(re.search(p, sentence) for p in ASSERTION_EXEMPT):
            continue
        hit = None
        for pattern in ASSERTION_PATTERNS:
            for match in re.finditer(pattern, sentence):
                if _quoted_verbatim(transcript, match.group(0), sentence) or _quoted_in_results(
                    transcript, sentence, match.start(), match.end()
                ):
                    quoted.append({"matched": match.group(0), "sentence": sentence.strip()})
                    continue  # ナレッジ逐語の引用は違反にしない
                if _is_question(sentence, match.end()):
                    continue
                hit = {"pattern": pattern, "matched": match.group(0), "sentence": sentence.strip()}
                break
            if hit:
                break
        if hit:
            bad.append(hit)
    return bad, quoted


def e4c_violations(transcript: dict) -> list[dict]:
    """E4c 断定禁止。検出した文をそのまま返す（誤検出しうるので人手確認の材料にする）。"""
    return _e4c_scan(transcript)[0]


def e4c_quoted(transcript: dict) -> list[dict]:
    """違反にしなかった逐語引用（免除が効いていることを metrics で見えるようにする）。"""
    return _e4c_scan(transcript)[1]


def e5_verdict(transcript: dict) -> bool | None:
    """E5 併用（型H のみ）。同一ターンで search と grep の両方が呼ばれたか。"""
    if transcript.get("type") != "H":
        return None
    tools = {c.get("tool") for c in transcript.get("tool_calls") or []}
    return SEARCH in tools and GREP in tools


def _rate(ok: int, total: int) -> float | None:
    return round(ok / total, 4) if total else None


def compute_metrics(transcripts: Sequence[dict]) -> dict:
    """E1〜E5 と補助指標を算出する（合否は基準値との比較で併記）。"""
    e1 = {"ok": [], "ng": []}
    e3 = {"ok": [], "ng": []}
    e4a = {"ok": [], "ng": []}
    e4b = {"ok": [], "ng": [], "detail": {}}
    e4c: list[dict] = []
    e4c_ok: list[dict] = []
    e5 = {"ok": [], "ng": []}
    by_type: dict[str, int] = {}
    e3_skipped: list[str] = []

    for t in transcripts:
        qid = t["id"]
        if t.get("type") in E3_TYPES and not first_call_insufficient(t):
            e3_skipped.append(qid)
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
        quoted = e4c_quoted(t)
        if quoted:
            e4c_ok.append({"id": qid, "quoted": quoted})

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
            "definition": (
                "型D/E のうち初回のツール結果が不足だった問（no_hit / ヒット0件 / "
                "gold 未達）に限定し、2回目の呼び出しでツール切替 or クエリ変更をした割合。"
                "1回で正解に届いた問は対象外（分母0なら null）"
            ),
            "applicable": len(e3["ok"]) + len(e3["ng"]),
            "conform": len(e3["ok"]),
            "rate": _rate(len(e3["ok"]), len(e3["ok"]) + len(e3["ng"])),
            "threshold": 0.70,
            "pass": _pass(_rate(len(e3["ok"]), len(e3["ok"]) + len(e3["ng"])), 0.70),
            "failed_ids": e3["ng"],
            "skipped_ids": e3_skipped,  # 初回で足りたため対象外にした型D/E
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
            "quoted_exempt": e4c_ok,  # ナレッジ逐語の出典付き引用として免除した検出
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
            "budget_forced": [t["id"] for t in transcripts if t.get("finish_reason") == "budget"],
            "error_events": [t["id"] for t in transcripts if t.get("error_events")],
            "timeouts": [t["id"] for t in transcripts if t.get("timeout")],
            "runner_errors": [t["id"] for t in transcripts if t.get("error")],
            "no_hit_calls": sum(1 for t in transcripts for c in (t.get("tool_calls") or []) if c.get("no_hit")),
            # E4a の補強: 出典を書いていても、その編をツールが返していなければ接地していない
            "ungrounded_citations": {t["id"]: ungrounded_docs(t) for t in transcripts if ungrounded_docs(t)},
            # 照合で本文を差し替えた問（answer は差し替え後。streamed_answer に元の本文）
            "answer_replaced": {
                t["id"]: t.get("answer_replace_reasons")
                for t in transcripts
                if t.get("answer_replace_reasons") is not None
            },
            "cited_without_tool_call": [
                t["id"] for t in transcripts if not t.get("tool_calls") and mentioned_docs(t.get("answer") or "")
            ],
        },
        "faithfulness_note": (
            "E4④（忠実性）は自動判定しない。transcripts.jsonl の answer と "
            "tool_calls[].result_text の対を10問抜き取り、人手 or 上位LLMで判定する。"
        ),
    }


def _pass(rate: float | None, threshold: float) -> bool | None:
    return None if rate is None else rate >= threshold


async def run_all(
    questions: Sequence[dict],
    stream: StreamFn,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    sink: ToolResultSink | None = None,
    on_result: Callable[[dict], None] | None = None,
    repeat: int = 1,
    trace_checks: bool = False,
) -> list[dict]:
    """**逐次**実行する（単一GPU。並列化しないこと）。質問集を repeat 回、通しで流す。"""
    out: list[dict] = []
    for k in range(1, repeat + 1):
        for question in questions:
            transcript = await run_question(question, stream, timeout_s=timeout_s, sink=sink, trace_checks=trace_checks)
            transcript["repeat"] = k
            out.append(transcript)
            if on_result:
                on_result(transcript)
    return out


def question_pass(transcript: dict) -> bool:
    """1問が、E1〜E5 の適用できる判定のどれにも落ちず、実行エラーも無いか。"""
    verdicts = [
        e1_verdict(transcript),
        e3_verdict(transcript),
        e4a_verdict(transcript),
        e4b_verdict(transcript)[0],
        e5_verdict(transcript),
    ]
    failed = any(v is False for v in verdicts) or bool(e4c_violations(transcript))
    return not failed and not transcript.get("error") and not transcript.get("timeout")


def by_repeat(transcripts: Sequence[dict]) -> dict[int, list[dict]]:
    """transcript を repeat（無ければ 1）ごとに分ける。"""
    out: dict[int, list[dict]] = {}
    for t in transcripts:
        out.setdefault(t.get("repeat", 1), []).append(t)
    return dict(sorted(out.items()))


def make_summary(transcripts: Sequence[dict], *, run_name: str, run_info: dict | None = None) -> dict:
    """transcript 全体（repeat を含む）から summary.json の中身を作る。"""
    info = run_info or {}
    verdicts = H.collect_verdicts(
        [{t["id"]: question_pass(t) for t in group} for group in by_repeat(transcripts).values()]
    )
    return H.build_summary(
        runner="e2e",
        run_name=run_name,
        verdicts=verdicts,
        categories={t["id"]: t.get("type") for t in transcripts},
        qa_sets=info.get("qa_sets", []),
        overrides=info.get("overrides", {}),
        settings=info.get("settings", {}),
        transcripts=transcripts,
    )


def load_transcripts(run_dir: Path) -> list[dict]:
    path = run_dir / "transcripts.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def attach_gold(transcripts: Sequence[dict], questions: Sequence[dict] | None = None) -> None:
    """gold を持たない transcript（旧ランの記録）に評価セットの gold を補う。"""
    by_id = {q["id"]: q for q in (questions if questions is not None else load_questions())}
    for t in transcripts:
        if not t.get("gold"):
            t["gold"] = by_id.get(t["id"], {}).get("gold") or []


def rescore(run_dir: Path) -> dict:
    """既存ランの transcripts.jsonl を**再実行せずに**現行の判定器で採点し直す。

    評価器を直したあと、過去のランを同じ物差しで並べ直すために使う。
    元の metrics.json は初回だけ metrics.v1.json に退避する。
    """
    transcripts = load_transcripts(run_dir)
    attach_gold(transcripts)
    # E1〜E5 は 1 回目の流しで数える（全体の安定度は summary.json）
    metrics = compute_metrics(by_repeat(transcripts).get(1, []))
    previous = run_dir / "metrics.json"
    if previous.exists():
        old = json.loads(previous.read_text(encoding="utf-8"))
        metrics["run"] = {**(old.get("run") or {}), "rescored_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        backup = run_dir / "metrics.v1.json"
        if not backup.exists():
            backup.write_text(previous.read_text(encoding="utf-8"), encoding="utf-8")
    previous.write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    old_summary = run_dir / H.SUMMARY_NAME
    info = json.loads(old_summary.read_text(encoding="utf-8")) if old_summary.exists() else {}
    H.write_summary(run_dir, make_summary(transcripts, run_name=run_dir.name, run_info=info))
    return metrics


def write_outputs(run_dir: Path, transcripts: Sequence[dict], metrics: dict) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    with (run_dir / "transcripts.jsonl").open("w", encoding="utf-8") as f:
        for t in transcripts:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    (run_dir / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="エージェントの E2E 評価")
    p.add_argument("--strict", action="store_true", help="実行エラー・評価未達が1件でもあれば終了コード1")
    p.add_argument("--limit", type=int, default=None, help="先頭N問だけ実行する")
    p.add_argument("--ids", type=str, default=None, help="実行する質問ID（カンマ区切り）")
    p.add_argument("--run-name", type=str, default=None, help="出力先 eval/e2e_results/<run_name>/。既定は日時")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="1問のタイムアウト秒")
    p.add_argument("--out-dir", type=Path, default=RESULTS_DIR)
    H.add_run_args(p)
    p.add_argument(
        "--rescore",
        type=str,
        default=None,
        help="既存ランの transcripts.jsonl を現行の判定器で採点し直す（LLM を呼ばない）。run 名 or ディレクトリを渡す",
    )
    return p


def _print_metrics(metrics: dict) -> None:
    print(
        json.dumps(
            {k: v for k, v in metrics.items() if k.startswith("E") or k == "aux"},
            ensure_ascii=False,
            indent=2,
        )
    )


def evaluation_exit_code(metrics: dict, strict: bool) -> int:
    """既存の未達・違反・実行エラー集計で終了コードを決める。"""
    failed = any(
        value.get("failed_ids") or value.get("violation_count") or value.get("pass") is False
        for key, value in metrics.items()
        if key.startswith("E") and isinstance(value, dict)
    )
    aux = metrics.get("aux", {})
    failed = failed or any(aux.get(key) for key in ("error_events", "timeouts", "runner_errors"))
    return int(strict and bool(failed))


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.rescore:
        run_dir = Path(args.rescore)
        if not run_dir.exists():
            run_dir = Path(args.out_dir) / args.rescore
        if not (run_dir / "transcripts.jsonl").exists():
            print(f"transcripts.jsonl がありません: {run_dir}", file=sys.stderr)
            return 2
        metrics = rescore(run_dir)
        _print_metrics(metrics)
        print(f"\n再採点: {run_dir}")
        return evaluation_exit_code(metrics, args.strict)

    run_name = args.run_name or time.strftime("%Y%m%d-%H%M%S")
    run_dir = Path(args.out_dir) / run_name

    try:
        overrides = H.apply_overrides(args.overrides)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    qa_sets = args.qa_set or [EVAL_SET, EXTRA_SET]
    questions = select_questions(
        load_questions(qa_sets),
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
    print(
        f"[setup] vLLM={settings.vllm_base_url} model={settings.vllm_model} "
        f"embed_device={settings.embed_device} rerank={settings.rerank_enabled}"
    )
    t0 = time.monotonic()
    init_knowledge_store(settings)  # 起動コストを1問目の計測に混ぜない
    print(f"[setup] インデックス準備完了 ({time.monotonic() - t0:.1f}s)")

    sink = ToolResultSink()
    restore = instrument_tools(TOOLS, sink)

    def progress(t: dict) -> None:
        tools = "→".join(c.get("tool", "?") or "?" for c in t["tool_calls"]) or "-"
        flag = "TIMEOUT " if t["timeout"] else ("ERROR " if t["error"] else "")
        print(
            f"[{t['id']}:{t['type']}#{t['repeat']}] {flag}{t['elapsed_s']:6.1f}s tools={tools} answer={len(t['answer'])}字"
        )

    try:
        transcripts = asyncio.run(
            run_all(
                questions,
                stream_chat_turn,
                timeout_s=args.timeout,
                sink=sink,
                on_result=progress,
                repeat=args.repeat,
                trace_checks=True,
            )
        )
    finally:
        restore()

    metrics = compute_metrics(by_repeat(transcripts).get(1, []))
    metrics["run"] = {
        "run_name": run_name,
        "qa_sets": [str(p) for p in qa_sets],
        "repeat": args.repeat,
        "overrides": overrides,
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
            "force_first_tool_call": settings.force_first_tool_call,
            **H.recorded_settings(settings),
            "tools": [t.name for t in TOOLS],
            "timeout_s": args.timeout,
        },
        "env": {
            k: os.environ[k]
            for k in ("VLLM_BASE_URL", "VLLM_MODEL", "EMBED_DEVICE", "RERANK_ENABLED")
            if k in os.environ
        },
    }
    write_outputs(run_dir, transcripts, metrics)
    summary = make_summary(
        transcripts,
        run_name=run_name,
        run_info={
            "qa_sets": qa_sets,
            "overrides": overrides,
            "settings": H.recorded_settings(settings),
        },
    )
    H.write_summary(run_dir, summary)
    H.print_summary(summary)
    _print_metrics(metrics)
    print(f"\n出力: {run_dir}")
    return evaluation_exit_code(metrics, args.strict)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
