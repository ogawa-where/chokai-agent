"""Regression predicates and POST /plan answer normalization."""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from eval import dialogue_runner
from eval.dialogue.predicates import check, evaluate
from eval.dialogue_runner import load_cases, normalize


def plan(*activities):
    return {"slots": [{"activity_id": key, "start": start} for key, start in activities]}


@pytest.mark.parametrize(
    "before,after,same,changed",
    [
        (plan(("a", "09:40"), ("b", "12:45")), plan(("b", "11:45"), ("a", "08:40")), True, True),
        (plan(("a", "09:40")), plan(("a", "09:40")), True, False),
        (plan(("a", "09:40")), plan(("a", "09:40"), ("b", "12:45")), False, False),
        (plan(("a", "09:40"), ("b", "12:45")), plan(("a", "09:40")), False, False),
        (plan(("a", "09:40")), plan(("b", "09:40")), False, False),
        (plan(("a", "09:40")), plan(("a", "09:40"), ("a", "09:40"), (None, "10:00")), True, False),
        (plan(("a", None)), plan(("a", "09:40")), True, False),
    ],
)
def test_previous_activity_comparisons(before, after, same, changed):
    record = {"prev_plan": before, "plan": after}
    for name, result in [("plan.activities_same_prev", same), ("plan.start_changed_prev", changed)]:
        assert check(name, True, record) == result
        assert check(name, False, record) != result


@pytest.mark.parametrize("name", ["plan.activities_same_prev", "plan.start_changed_prev"])
@pytest.mark.parametrize("expected", [True, False])
def test_previous_plan_required(name, expected):
    assert not check(name, expected, {"plan": plan(("a", "09:40"))})


def test_action_reply_is_answer_and_request_is_separate():
    previous = plan(("a", "09:40"))
    record = normalize(
        200,
        [],
        previous,
        {
            "plan": plan(("a", "08:40")),
            "snapshot_id": 12,
            "request_message": "午前を替えました",
            "reply_message": "出発地を変更し、開始を8:40に調整しました。",
        },
    )
    assert record["request_message"] == "午前を替えました"
    assert check("answer.regex", "出発地", record)
    assert check("answer.not_regex", "替えました", record)
    assert check("plan.activities_same_prev", True, record)
    assert check("plan.start_changed_prev", True, record)
    assert record["prev_plan"] is previous
    assert record["action_plan"] and record["snapshot_id"] == 12
    record["answer"] = "午前を替えました"
    assert not check("answer.not_regex", "替えました", record)


@pytest.mark.parametrize("reply", [None, ""])
def test_action_without_reply_stays_empty(reply):
    assert normalize(200, [], payload={"plan": {}, "reply_message": reply})["answer"] == ""


def test_regression_cases():
    cases = load_cases()
    selected = [c for c in cases if "keep_experiences" in c.get("tags", [])]
    assert {c["id"] for c in selected} == {
        "L2-JA-ROUTE-059",
        "L2-EN-ROUTE-059",
        "L2-JA-TIME-059",
        "L2-EN-TIME-059",
        "L2-JA-MORE-059",
    }
    assert len({c["id"] for c in cases}) == len(cases)
    for case in selected:
        assert case["safety"] is False and case["llm_dependent"] is True
        assert case["turns"][0]["answers"]["origin"] == "ORG-0002"


def test_run_case_missing_experience_can_write_transcript(monkeypatch, tmp_path):
    """A free-text auto-answer must not insert its containing record as prev_plan."""
    from app.catalog import activity_store

    monkeypatch.setattr(activity_store, "get_planning_data", lambda: SimpleNamespace(activities={}))
    before = dict(status="ok", snapshot_id=1, **plan(("a", "09:40")))
    question = dict(
        status="need_experience",
        snapshot_id=2,
        question={
            "key": "experience",
            "text": "体験を選んでください",
            "options": [{"label": "別の体験", "activity_id": "other", "action": {"kind": "select", "value": "other"}}],
        },
    )
    after = dict(status="ok", snapshot_id=3, **plan(("a", "11:00")))
    fake_records = [
        normalize(200, [{"event": "plan", "data": p}, {"event": "done", "data": {}}]) for p in (before, question, after)
    ] + [normalize(200, [{"event": "done", "data": {}}])]
    pending = iter(fake_records)
    messages = []

    async def fake_stream(client, payload):
        messages.append(payload["message"])
        record = next(pending)
        return SimpleNamespace(status_code=record["status"], headers={"X-Conversation-Id": "1"}), record["events"]

    class Client:
        cookies = SimpleNamespace(clear=lambda: None)

        async def post(self, path, **kwargs):
            assert path == "/auth/register"
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"login_id": "fake"})

        async def put(self, path, **kwargs):
            assert path == "/auth/lang"
            return SimpleNamespace(raise_for_status=lambda: None)

    monkeypatch.setattr(dialogue_runner, "stream_chat", fake_stream)
    comparison = {"plan.status": "ok", "plan.activities_same_prev": True, "plan.start_changed_prev": True}
    case = {
        "id": "missing-experience",
        "answers": {"experience": "missing"},
        "turns": [
            {"say": "プランを作って"},
            {"say": "希望の体験で", "expect": comparison},
            {"say": "ありがとう", "expect": {"plan.status": "ok"}},
        ],
    }
    row = asyncio.run(dialogue_runner.run_case(Client(), SimpleNamespace(_events=[]), case, 1))
    # This is the same serialization used to write transcripts.jsonl.
    encoded = json.dumps(row, ensure_ascii=False)
    path = tmp_path / "transcripts.jsonl"
    path.write_text(encoded + "\n", encoding="utf-8")
    assert json.loads(path.read_text(encoding="utf-8")) == row
    assert row["passed"]
    assert len(messages) == 4  # Includes the automatic free-text answer.
    first, second, third = row["turns"]
    assert second["prev_plan"] is first["plan"]
    assert second["prev_plan"] == before
    assert second["plan"] == after
    assert third["plan"] is second["plan"]
    assert third["prev_plan"] is second["plan"]
    for turn in row["turns"]:
        verdicts = evaluate(turn["input"].get("expect", {}), turn, today=row["today"])
        assert verdicts == turn["verdicts"]
        assert all(v["passed"] for v in verdicts)
    # The runner and predicates leave the fake backend response acyclic too.
    json.dumps(fake_records, ensure_ascii=False)
