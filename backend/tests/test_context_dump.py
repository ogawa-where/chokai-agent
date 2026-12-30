"""外部接続なしで HTTP 記録の透過性と usage の採取を確かめる"""

import asyncio
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from eval.context_dump import TURN, capture_http, context_metrics, purpose, response_usage, write_report


def test_capture_async_stream_and_normal_json(tmp_path):
    async def run():
        calls, output, bodies = [], io.StringIO(), []

        class Chunks(httpx.AsyncByteStream):
            async def __aiter__(self):
                # usage の JSON がチャンク境界をまたいでも復元できる。
                yield b'data: {"choices":[]}\n\ndata: {"usage":{"prompt_'
                yield b'tokens":42,"completion_tokens":7}}\n\ndata: [DONE]\n\n'

        async def handler(request):
            bodies.append(json.loads(request.content))
            if request.url.path == "/v1/chat/completions":
                return httpx.Response(200, stream=Chunks())
            return httpx.Response(200, json={"ok": True})

        TURN.set(3)
        body = dict(
            stream=True,
            messages=[dict(role="system", content="現在のプラン：昼食を維持"), dict(role="user", content="増やして")],
            tools=[{"function": {"name": "plan_day"}}],
        )
        with capture_http(output, calls):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                async with client.stream("POST", "http://local/v1/chat/completions", json=body) as response:
                    raw = b"".join([chunk async for chunk in response.aiter_bytes()])
                await client.post("http://local/other", json={})
        assert raw.endswith(b"data: [DONE]\n\n")
        assert bodies[0]["stream_options"]["include_usage"] is True
        assert len(calls) == 1 and calls[0]["turn_index"] == 3
        assert calls[0]["prompt_tokens"] == 42 and calls[0]["completion_tokens"] == 7
        assert calls[0]["purpose"] == "main agent" and calls[0]["wall_ms"] >= 0
        assert len(output.getvalue().splitlines()) == 1
        metrics = context_metrics(calls[0])
        assert metrics["messages"] == 2 and metrics["history_chars"] == 4
        assert metrics["plan_context"][0]["role"] == "system"
        write_report(
            {"id": "test", "turns": [dict(input={"say": "増やして"}, answer="回答", elapsed_ms=12, plan={})]},
            calls,
            tmp_path / "report.md",
        )
        assert "ターン全体: 12 ms" in (tmp_path / "report.md").read_text()

    asyncio.run(run())


def test_capture_sync_json_and_failure():
    output, calls = io.StringIO(), []

    def handler(request):
        if json.loads(request.content).get("fail"):
            raise httpx.ConnectError("unreachable")
        return httpx.Response(200, json={"usage": {"prompt_tokens": 10, "completion_tokens": 2}})

    with capture_http(output, calls), httpx.Client(transport=httpx.MockTransport(handler)) as client:
        response = client.post("http://local/chat/completions", json={"messages": []})
        assert response.json()["usage"]["prompt_tokens"] == 10
        try:
            client.post("http://local/chat/completions", json={"messages": [], "fail": True})
        except httpx.ConnectError:
            pass
    assert len(calls) == 2 and len(output.getvalue().splitlines()) == 2
    assert calls[0]["completion_tokens"] == 2
    assert calls[1]["prompt_tokens"] is None and "ConnectError" in calls[1]["error"]
    assert response_usage(b"data: [DONE]\n")["prompt_tokens"] is None


def test_sync_stream_usage_and_hook_cleanup():
    class Chunks(httpx.SyncByteStream):
        def __iter__(self):
            yield b'data: {"usage":{"prompt_tokens":5,"completion_tokens":1}}\n\n'

    calls, output = [], io.StringIO()
    original = httpx.Client.send
    with (
        capture_http(output, calls),
        httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, stream=Chunks()))) as client,
    ):
        with client.stream("POST", "http://local/chat/completions", json={"stream": True, "messages": []}) as response:
            assert "usage" in response.read().decode()
    assert calls[0]["prompt_tokens"] == 5
    assert len(output.getvalue().splitlines()) == 1
    assert httpx.Client.send is original


def test_purpose_from_prompt_without_async_caller_stack():
    assert (
        purpose({"messages": [{"role": "system", "content": "あなたは観光案内の回答の校正係です。"}]}, "") == "rewrite"
    )
    assert (
        purpose({"messages": [{"role": "user", "content": "Choose and write the question."}]}, "") == "question writer"
    )
    assert purpose({"messages": [{"role": "system", "content": "あなたは秋田・山形県境の案内係"}]}, "") == "main agent"


def test_both_http_modules_and_local_usage(monkeypatch):
    import types

    import eval.context_dump as dump

    # SDK の別実装を独立したクラスとして再現する。
    class AsyncClient(httpx.AsyncClient):
        send = httpx.AsyncClient.send

    class Client(httpx.Client):
        send = httpx.Client.send

    fake = types.SimpleNamespace(
        AsyncClient=AsyncClient,
        Client=Client,
        AsyncByteStream=httpx.AsyncByteStream,
        SyncByteStream=httpx.SyncByteStream,
        ByteStream=httpx.ByteStream,
    )
    monkeypatch.setitem(sys.modules, "httpx2", fake)
    monkeypatch.setattr(dump, "local_prompt_tokens", lambda body: 123)
    originals = (httpx.Client.send, Client.send, httpx.AsyncClient.send, AsyncClient.send)
    calls, output = [], io.StringIO()
    with capture_http(output, calls):
        assert httpx.AsyncClient.send is not originals[2]
        assert AsyncClient.send is not originals[3]
        for cls in (httpx.Client, Client):
            with cls(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": []}))) as client:
                client.post("http://local/chat/completions", json={"messages": []})
    assert len(calls) == 2
    assert all(c["prompt_tokens"] == 123 and c["usage_source"] == "local" for c in calls)
    assert (httpx.Client.send, Client.send, httpx.AsyncClient.send, AsyncClient.send) == originals


def test_report_rows_and_dynamic_tail(tmp_path):
    from app.usecases.prompts.system import SYSTEM_PROMPT

    tail = "現在のプラン：" + "旅" * 1600
    calls = [
        dict(
            turn_index=1,
            call_index=1,
            purpose="main agent",
            prompt_tokens=123,
            completion_tokens=None,
            usage_source="local",
            tools=[],
            messages=[dict(role="system", content=SYSTEM_PROMPT + "\n\n" + tail)],
        )
    ]
    path = tmp_path / "report.md"
    write_report({"id": "test", "turns": [dict(input={}, answer="")]}, calls, path)
    report = path.read_text()
    assert "|main agent|local|123|None|" in report
    assert f"plan block in context: yes ({len(tail)} chars)" in report
    assert tail[:1500] in report and tail[:1501] not in report
    assert SYSTEM_PROMPT not in report


def test_requested_experience_and_values():
    from eval.dialogue_runner import experience_option, values_option

    options = [
        dict(label="おまかせ", action=dict(chip_id="omakase")),
        dict(label="森子", activity_id="ACT-0802", action=dict(key="focus", value="ACT-0802")),
    ]
    assert experience_option(options, "ACT-0802") is options[1]
    assert experience_option(options[:1], "ACT-0802") is None
    assert experience_option(options) is options[0]
    values = [
        dict(label=label, value_id=value, action=dict(value=value))
        for value, label in [("view", "景色"), ("local", "土地の暮らし・信仰"), ("omakase", "おまかせ")]
    ]
    assert values_option(values, {"answers": {"values": ["view", "local"]}})["action"]["value"] == "view,local"


def test_static_prompt_is_not_a_plan_block(tmp_path):
    from app.usecases.prompts.system import SYSTEM_PROMPT

    path = tmp_path / "report.md"
    write_report(
        {"id": "test", "turns": [dict(input={}, answer="")]},
        [
            dict(
                turn_index=1,
                purpose="other",
                prompt_tokens=1,
                completion_tokens=1,
                tools=[],
                messages=[dict(role="system", content=SYSTEM_PROMPT)],
            )
        ],
        path,
    )
    assert "plan block in context: no (0 chars)" in path.read_text()


def test_circular_record_outputs_and_failed_predicates(tmp_path, capsys):
    from eval.context_dump import write_outputs

    cycle = {}
    cycle["self"] = cycle
    row = {
        "id": "test",
        "turns": [
            dict(
                input=cycle,
                answer="",
                passed=False,
                verdicts=[dict(predicate="plan.has_activity", passed=False, reason="missing ACT-0802")],
            )
        ],
        "runtime": object(),
    }
    transcript, report = tmp_path / "transcripts.jsonl", tmp_path / "report.md"
    write_outputs(row, [], transcript, report)
    saved = json.loads(transcript.read_text())
    assert saved["turns"][0]["input"]["self"] == "<circular reference>"
    assert saved["runtime"] == "<object>"
    assert "FAIL: plan.has_activity: missing ACT-0802" in report.read_text()
    assert "FAIL: plan.has_activity: missing ACT-0802" in capsys.readouterr().out


def test_report_written_when_transcript_write_fails(tmp_path):
    import pytest
    from eval.context_dump import write_outputs

    report = tmp_path / "report.md"
    with pytest.raises(OSError):
        write_outputs({"id": "test", "turns": []}, [], tmp_path / "missing" / "transcripts.jsonl", report)
    assert report.exists()


def test_english_experience_card_uses_requested_id(monkeypatch):
    from types import SimpleNamespace

    import eval.dialogue_runner as runner

    import app.catalog.activity_store as store

    monkeypatch.setattr(store, "get_planning_data", lambda: SimpleNamespace(activities={}))
    action = dict(kind="set_condition", key="focus", value="ACT-0802")
    offered = dict(
        status="need_experience",
        question=dict(
            key="experience",
            options=[
                dict(
                    label="The Moriko Omonoimi Shrine / Takizawa pilgrimage footpath",
                    answer="The Moriko Omonoimi Shrine / Takizawa pilgrimage footpath looks good",
                    activity_id="ACT-0802",
                    action=action,
                )
            ],
        ),
    )

    async def stream_chat(client, payload):
        return httpx.Response(200, headers={"X-Conversation-Id": "1"}), [
            dict(event="plan", data=offered),
            dict(event="done", data={}),
        ]

    monkeypatch.setattr(runner, "stream_chat", stream_chat)
    tapped = []

    async def handler(request):
        if request.url.path == "/auth/register":
            return httpx.Response(200, json={"login_id": "test"})
        if request.url.path == "/plan":
            tapped.append(json.loads(request.content))
            return httpx.Response(200, json={"plan": {"status": "ok"}, "reply_message": "Ready."})
        return httpx.Response(200, json={})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://local") as client:
            return await runner.run_case(
                client,
                SimpleNamespace(_events=[]),
                dict(
                    id="en-card",
                    lang="en",
                    answers={"experience": "ACT-0802"},
                    turns=[dict(say="Please make a plan.", expect={"plan.status": "ok"})],
                ),
                1,
            )

    row = asyncio.run(run())
    assert row["passed"]
    assert tapped == [dict(conversation_id=1, action=action, answer="ACT-0802")]
