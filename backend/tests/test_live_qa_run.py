import importlib.util
from pathlib import Path

import httpx

spec = importlib.util.spec_from_file_location("live_qa_run", Path(__file__).parents[2] / "eval/live_qa/run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


def pending():
    return {
        "status": "need_date",
        "question": {
            "text": "いつ？",
            "options": [{"label": "明日", "action": {"kind": "chip", "chip_id": "tomorrow"}}],
        },
    }


def test_automatic_choices_record_actions_and_stop_at_ok():
    import json

    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "plan": {**pending(), "question": {**pending()["question"], "text": "次の日？"}}
                if len(requests) == 1
                else {"status": "ok"}
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        turns = []
        result = run.advance_plan(client, 42, pending(), turns)
    assert result["status"] == "ok"
    assert len(turns) == 2
    assert requests[0] == {"conversation_id": 42, "action": {"kind": "chip", "chip_id": "tomorrow"}, "answer": "明日"}
    assert turns[0]["auto_choice"] and turns[0]["user"] == "明日"


def test_automatic_choices_are_bounded_and_handle_no_options():
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"plan": pending()}))
    ) as client:
        turns = []
        run.advance_plan(client, 42, pending(), turns)
        assert len(turns) == 1
        assert turns[-1]["stuck"]
        run.advance_plan(client, 42, {"status": "need_date"}, turns)
        assert len(turns) == 1
        assert turns[-1]["stuck"]


def test_skip_current_location_and_date_chip_fallback():
    import json

    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"plan": {"status": "ok"}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        origin = {
            "status": "need_question",
            "question": {
                "key": "origin",
                "options": [
                    {"label": "現在地", "action": {"kind": "chip", "chip_id": "origin:here"}},
                    {"label": "道の駅", "action": {"kind": "chip", "chip_id": "origin:ORG-0001"}},
                ],
            },
        }
        run.advance_plan(client, 42, origin, [])
        run.advance_plan(
            client,
            42,
            {"status": "need_date", "date_chips": [{"label": "明日", "id": "tomorrow", "date": "2026-11-09"}]},
            [],
        )
    assert requests[0]["action"]["chip_id"] == "origin:ORG-0001"
    assert requests[1]["action"] == {"kind": "set_condition", "key": "visit_date", "value": "2026-11-09"}


def test_main_registers_each_case_in_its_language(tmp_path, monkeypatch):
    import json

    registrations = []

    def handler(request):
        registrations.append(request.headers["Accept-Language"])
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(run.httpx, "Client", lambda: client)
    monkeypatch.setattr(run, "chat", lambda *args: (42, {"plan": None}))
    source = tmp_path / "cases.jsonl"
    source.write_text(
        "\n".join(
            json.dumps({"id": str(i), "turns": [text]})
            for i, text in enumerate(["日帰りの案を", "Plan a day trip for tomorrow by car"])
        )
    )
    run.main(source, tmp_path / "out.jsonl")
    assert registrations == ["ja", "en"]
