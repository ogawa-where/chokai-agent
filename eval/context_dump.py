"""対話 runner と同じ経路を通し、LLM の HTTP コンテキストを保存する。

python eval/context_dump.py --ids L2-JA-EDIT-CTX-001 --run-name before
ストリームの usage を得るため stream_options.include_usage だけを補う。
認証ヘッダーは保存しない。calls.jsonl は利用者の発話を含むため取り扱いに注意。
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import inspect
import json
import re
import sys
import time
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from datetime import datetime

from eval.dialogue_runner import JST, load_cases, run_case

TURN = ContextVar("context_dump_turn", default=0)


def plain_data(value, active=None):
    """循環と実行時オブジェクトを除き、保存可能な素の値だけにする。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    active = set() if active is None else active
    if id(value) in active:
        return "<circular reference>"
    active.add(id(value))
    try:
        if isinstance(value, dict):
            return {str(k): plain_data(v, active) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [plain_data(v, active) for v in value]
        return f"<{type(value).__name__}>"
    finally:
        active.remove(id(value))


def safe_json(value):
    return json.dumps(plain_data(value), ensure_ascii=False)


def write_outputs(row, calls, transcript_path, report_path):
    """片方の保存失敗でも、もう片方の出力を試みる。"""
    try:
        transcript_path.write_text(safe_json(row) + "\n", encoding="utf-8")
    finally:
        write_report(plain_data(row), plain_data(calls), report_path)


def purpose(body, stack):
    """プロンプトと送信時の呼出元から用途を推定する（確定情報ではない）。"""
    text = "\n".join(str(m.get("content", "")) for m in body.get("messages", []) if m.get("role") == "system")
    if "Choose and write the question." in str(body) or "question_writer.py" in stack:
        return "question writer"
    if "_llm_rewrite" in stack or "REWRITE" in text or "校正係" in text or "書き直し" in text:
        return "rewrite"
    if body.get("tools") or "agent_graph.py:agent" in stack or "あなたは秋田・山形県境" in text:
        return "main agent"
    if "writer" in stack:
        return "writer"
    return "other"


def response_usage(raw):
    """通常 JSON と SSE の最終 usage の両方を読む。無い値は null のまま残す。"""
    usage = {}
    for line in raw.decode("utf-8", errors="replace").splitlines():
        value = line[5:].strip() if line.startswith("data:") else line
        try:
            obj = json.loads(value)
        except (ValueError, TypeError):
            continue
        if isinstance(obj, dict) and obj.get("usage"):
            usage = obj["usage"]
    return {key: usage.get(key) for key in ("prompt_tokens", "completion_tokens")}


@lru_cache(maxsize=1)
def local_tokenizer():
    """予算テストと同じモデルをローカルキャッシュだけから読む。"""
    from transformers import AutoTokenizer

    from app.core.settings import get_settings

    return AutoTokenizer.from_pretrained(get_settings().vllm_model, local_files_only=True)


def local_prompt_tokens(body):
    tok = local_tokenizer()
    text = tok.apply_chat_template(
        body.get("messages", []), tools=body.get("tools") or None, tokenize=False, add_generation_prompt=True
    )
    return len(tok(text, add_special_tokens=False)["input_ids"])


@contextmanager
def capture_http(stream, calls):
    """SDK が利用する両 HTTP 実装を同じラッパーで捕捉する。"""
    with ExitStack() as stack:
        patched = set()
        for name in ("httpx", "httpx2"):
            try:
                module = importlib.import_module(name)
            except ImportError:
                continue
            # 別名で同じクライアントを公開する場合は二重に包まない。
            if module.AsyncClient in patched:
                continue
            patched.add(module.AsyncClient)
            stack.enter_context(_capture_module(module, stream, calls))
        yield


@contextmanager
def _capture_module(httpx, stream, calls):
    """全 ChatOpenAI クライアントを捕捉。応答の読み方・再試行は元クライアントに任せる。"""
    original_async, original_sync = httpx.AsyncClient.send, httpx.Client.send

    def begin(request):
        if not request.url.path.rstrip("/").endswith("/chat/completions"):
            return None
        body = json.loads(request.content)
        if body.get("stream"):
            body.setdefault("stream_options", {})["include_usage"] = True
            encoded = json.dumps(body, ensure_ascii=False).encode()
            request._content = encoded
            request.stream = httpx.ByteStream(encoded)
            request.headers["content-length"] = str(len(encoded))
        stack = "\n".join(f"{Path(f.filename).name}:{f.function}" for f in inspect.stack())
        row = dict(
            call_index=len(calls) + 1,
            turn_index=TURN.get(),
            purpose=purpose(body, stack),
            messages=body.get("messages", []),
            tools=body.get("tools", []),
            request=body,
            caller_stack=stack,
            prompt_tokens=None,
            completion_tokens=None,
        )
        calls.append(row)
        return row, time.perf_counter()

    def finish(info, chunks, status=None, error=None):
        row, started = info
        if "wall_ms" in row:
            return
        row.update(response_usage(b"".join(chunks)))
        row["usage_source"] = "server" if row["prompt_tokens"] is not None else None
        if row["prompt_tokens"] is None and not error:
            try:
                row["prompt_tokens"] = local_prompt_tokens(row["request"])
                row["usage_source"] = "local"
            except (ImportError, OSError, ValueError, TypeError) as exc:
                row["usage_error"] = f"{type(exc).__name__}: {exc}"
        row.update(wall_ms=round((time.perf_counter() - started) * 1000, 1), http_status=status)
        if error:
            row["error"] = error
        stream.write(safe_json(row) + "\n")
        stream.flush()

    class AsyncTee(httpx.AsyncByteStream):
        def __init__(self, inner, info, status):
            self.inner, self.info, self.status, self.chunks = inner, info, status, []

        async def __aiter__(self):
            try:
                async for chunk in self.inner:
                    self.chunks.append(chunk)
                    yield chunk
            finally:
                finish(self.info, self.chunks, self.status)

        async def aclose(self):
            try:
                await self.inner.aclose()
            finally:
                finish(self.info, self.chunks, self.status)

    class SyncTee(httpx.SyncByteStream):
        def __init__(self, inner, info, status):
            self.inner, self.info, self.status, self.chunks = inner, info, status, []

        def __iter__(self):
            try:
                for chunk in self.inner:
                    self.chunks.append(chunk)
                    yield chunk
            finally:
                finish(self.info, self.chunks, self.status)

        def close(self):
            try:
                self.inner.close()
            finally:
                finish(self.info, self.chunks, self.status)

    async def send_async(client, request, **kwargs):
        info = begin(request)
        if info is None:
            return await original_async(client, request, **kwargs)
        try:
            # stream=True で包んでから、元の呼出側が要求した場合だけ全文を読む。
            response = await original_async(client, request, **{**kwargs, "stream": True})
            if response.is_stream_consumed:
                finish(info, [response.content], response.status_code)
                return response
            response.stream = AsyncTee(response.stream, info, response.status_code)
            if not kwargs.get("stream", False):
                await response.aread()
            return response
        except BaseException as exc:
            finish(info, [], error=f"{type(exc).__name__}: {exc}")
            raise

    def send_sync(client, request, **kwargs):
        info = begin(request)
        if info is None:
            return original_sync(client, request, **kwargs)
        try:
            response = original_sync(client, request, **{**kwargs, "stream": True})
            if response.is_stream_consumed:
                finish(info, [response.content], response.status_code)
                return response
            response.stream = SyncTee(response.stream, info, response.status_code)
            if not kwargs.get("stream", False):
                response.read()
            return response
        except BaseException as exc:
            finish(info, [], error=f"{type(exc).__name__}: {exc}")
            raise

    with patch.object(httpx.AsyncClient, "send", send_async), patch.object(httpx.Client, "send", send_sync):
        yield


def context_metrics(call):
    messages = call["messages"]
    systems = [str(m.get("content", "")) for m in messages if m.get("role") == "system"]
    excerpts = []
    for m in messages:
        content = str(m.get("content", ""))
        if m.get("role") not in ("system", "tool"):
            continue
        match = re.search(r'現在のプラン|Current plan|current_plan|"slots"|"rows"|"status"', content)
        if match:
            excerpts.append(dict(role=m["role"], excerpt=content[max(0, match.start() - 3) : match.start() + 597]))
    return dict(
        messages=len(messages),
        system_chars=sum(map(len, systems)),
        tool_schema_chars=len(json.dumps(call["tools"], ensure_ascii=False)) if call["tools"] else 0,
        history_chars=sum(len(str(m.get("content", ""))) for m in messages if m.get("role") != "system"),
        plan_context=excerpts,
    )


def write_report(row, calls, path):
    lines = [
        "# コンテキスト記録 " + row["id"],
        "",
        "usage_source=local はローカル chat template による prompt 推計。usage が null の場合は取得不能。history_chars は system 以外の全 content（今回の発話・ツール結果を含む）。",
        "",
    ]
    for i, turn in enumerate(row["turns"], 1):
        p = turn.get("plan") or {}
        c = (p.get("plan_state") or {}).get("conditions", {})
        summary = dict(
            status=p.get("status"),
            start=c.get("start_time"),
            end=c.get("end_time"),
            return_leg=p.get("return_leg"),
            slots=[
                {k: s.get(k) for k in ("kind", "title", "start", "end", "activity_id", "lunch")}
                for s in p.get("slots", [])
            ],
        )
        lines += [
            f"## turn {i}",
            "",
            "入力: " + json.dumps(turn["input"], ensure_ascii=False),
            "",
            "回答: " + turn.get("answer", ""),
            "",
            f"ターン全体: {turn.get('elapsed_ms')} ms",
            "",
            "プラン: " + json.dumps(summary, ensure_ascii=False),
            "",
            "自動回答: " + json.dumps(turn.get("auto_answers", []), ensure_ascii=False),
            "",
            "|用途（推定）|usage source|prompt tokens|completion tokens|ms|messages|system chars|tools chars|history chars|",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for call in calls:
            if call["turn_index"] != i:
                continue
            m = context_metrics(call)
            lines.append(
                "|"
                + "|".join(
                    str(v)
                    for v in (
                        call["purpose"],
                        call.get("usage_source"),
                        call["prompt_tokens"],
                        call["completion_tokens"],
                        call.get("wall_ms"),
                        m["messages"],
                        m["system_chars"],
                        m["tool_schema_chars"],
                        m["history_chars"],
                    )
                )
                + "|"
            )
        turn_calls = [call for call in calls if call["turn_index"] == i]
        systems = [
            str(msg.get("content", ""))
            for call in turn_calls
            for msg in call["messages"]
            if msg.get("role") == "system"
        ]
        from app.usecases.prompts.system import SYSTEM_PROMPT

        tails = [text[len(SYSTEM_PROMPT) :].strip() for text in systems if text.startswith(SYSTEM_PROMPT)]
        # 同一ターンで更新された場合は最新の動的部分を一度だけ表示する。
        tail = next((text for text in reversed(tails) if text), "")
        blocks = [
            text[match.start() :]
            for text in tails
            if (match := re.search(r"現在のプラン|Current plan|current_plan", text))
        ]
        plan_chars = max(map(len, blocks), default=0)
        lines += [
            "",
            f"plan block in context: {'yes' if blocks else 'no'} ({plan_chars} chars)",
            "",
            "system prompt dynamic tail:",
            "```text",
            tail[:1500],
            "```",
            "",
        ]
        for verdict in turn.get("verdicts", []):
            if not verdict["passed"]:
                failure = f"FAIL: {verdict['predicate']}: {verdict['reason']}"
                lines += [failure, ""]
                print(f"[{row['id']}:{i}] {failure}", flush=True)
        if turn.get("error"):
            lines += ["エラー: " + turn["error"], ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def main_async(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids")
    parser.add_argument("--case-file", type=Path)
    parser.add_argument("--run-name", default=datetime.now(JST).strftime("%Y%m%d-%H%M%S"))
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args(argv)
    cases = load_cases(args.case_file)
    cases = [c for c in cases if not args.ids or c["id"] in args.ids.split(",")]
    if len(cases) != 1:
        parser.error("1ケースを --ids または --case-file で指定してください")
    if Path(args.run_name).name != args.run_name or args.timeout <= 0:
        parser.error("run-name はファイル名、timeout は正数")
    import httpx

    from app.core.settings import get_settings
    from app.core.startup import init_knowledge_store, init_planning_data, set_repos
    from app.crud.repos_memory import MemoryRepos
    from app.main import create_app

    directory = ROOT / "eval/e2e_results" / ("ctx-" + args.run_name)
    directory.mkdir(parents=True, exist_ok=False)
    calls, repos = [], MemoryRepos()
    try:
        with (directory / "calls.jsonl").open("w", encoding="utf-8") as stream, capture_http(stream, calls):
            settings = get_settings()
            init_knowledge_store(settings)
            init_planning_data(settings)
            set_repos(repos)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=create_app()), base_url="https://testserver"
            ) as client:
                row = await run_case(
                    client, repos, cases[0], 1, args.timeout, turn_observer=lambda index, turn: TURN.set(index)
                )
        write_outputs(
            row, calls, directory / "transcripts.jsonl", ROOT / "eval/results" / ("ctx-" + args.run_name + ".md")
        )
    finally:
        set_repos(None)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main_async()))
