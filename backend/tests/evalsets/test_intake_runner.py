"""対話ランナーの自動回答は公開の /plan の契約を使う"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from eval import dialogue_runner as runner


def response(body, headers=None):
    return httpx.Response(200, json=body, headers=headers, request=httpx.Request("POST", "http://test"))


def question(key, options):
    return {"status": "need_question", "question": {"key": key, "options": options}}


def option(label, key, value=None, skip=False):
    action = {"kind": "skip_question" if skip else "set_condition", "key": key}
    if not skip:
        action["value"] = value
    return {"label": label, "answer": "Answer: " + label, "action": action, "skip": skip}


@pytest.mark.parametrize("operation", ["say", "act"])
def test_auto_answers_and_combined_answer(monkeypatch, operation):
    party = [option("solo", "party", 1), option("two", "party", 2), option("children", "party", 3)]
    effort = [option("easy", "effort", "easy"), option("skip", "effort", skip=True)]
    plans = [question("party", party), question("effort", effort), {"status": "ok"}]
    posts = []

    class Client:
        cookies = SimpleNamespace(clear=lambda: None)

        async def put(self, *args, **kwargs):
            return response({})

        async def post(self, path, json):
            if path == "/auth/register":
                return response({"login_id": "test"})
            posts.append(json)
            if len(posts) == 1 and operation == "act":
                return response({"plan": {"status": "need_time"}, "snapshot_id": 1})
            plan = plans.pop(0)
            return response(
                {"plan": plan, "snapshot_id": 1, "reply_message": "Final plan." if plan["status"] == "ok" else None}
            )

    async def stream(*args, **kwargs):
        return response({}, {"X-Conversation-Id": "1"}), [
            {"event": "plan", "data": {"status": "need_time"}},
            {"event": "token", "data": {"text": "Original question."}},
            {"event": "done", "data": {}},
        ]

    monkeypatch.setattr(runner, "stream_chat", stream)
    turn = {operation: "go" if operation == "say" else {"kind": "recompute"}, "expect": {"plan.status": "ok"}}
    result = asyncio.run(runner.run_case(Client(), SimpleNamespace(_events=[]), {"id": "intake", "turns": [turn]}, 1))
    record = result["turns"][0]
    assert record["passed"] and record["plan"]["status"] == "ok"
    assert [x["key"] for x in record["auto_answers"]] == ["start_time", "party", "effort"]
    assert record["auto_answers"][1]["label"] == "two"
    assert record["auto_answers"][2]["label"] == "skip"
    assert record["answer"].endswith("\nFinal plan.")
    assert all("answer" in p for p in posts[-3:])


def test_auto_answer_keeps_requested_question(monkeypatch):
    class Client:
        cookies = SimpleNamespace(clear=lambda: None)

        async def put(self, *args, **kwargs):
            return response({})

        async def post(self, path, json):
            assert path == "/auth/register"
            return response({"login_id": "test"})

    async def stream(*args, **kwargs):
        return response({}, {"X-Conversation-Id": "1"}), [
            {"event": "plan", "data": question("party", [])},
            {"event": "done", "data": {}},
        ]

    monkeypatch.setattr(runner, "stream_chat", stream)
    turn = {"say": "go", "expect": {"plan.status": "need_question"}}
    result = asyncio.run(runner.run_case(Client(), SimpleNamespace(_events=[]), {"id": "intake", "turns": [turn]}, 1))
    assert result["passed"] and not result["turns"][0].get("auto_answers")
