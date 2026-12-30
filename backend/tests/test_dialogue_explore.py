"""探索用の表示述語と手動ターン（モデル・I/O 不要）"""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from eval.dialogue.predicates import check, question_key
from eval.dialogue_runner import run_case, tap_option


def question(key="party", text="何人で行きますか？"):
    return {
        "status": "need_question",
        "question": {
            "key": key,
            "text": text,
            "free_text": True,
            "options": [
                {
                    "label": "ひとり",
                    "answer": "ひとりです",
                    "action": {"kind": "set_condition", "key": "party_size", "value": 1},
                },
                {"label": "大人2人", "action": {"kind": "set_condition", "key": "party_size", "value": 2}},
            ],
        },
    }


@pytest.mark.parametrize(
    "plan,alive",
    [
        (None, False),
        ({}, False),
        ({"status": "ok"}, True),
        ({"status": "no_plan"}, True),
        ({"status": "day_over"}, True),
        ({"status": "need_question"}, False),
        ({"status": "need_question", "question": {"options": [{}]}}, False),
        (question(), True),
        ({"status": "need_date", "date_chips": [{"id": "date:x"}]}, True),
        ({"status": "need_time", "time_chips": [{"id": "time:600"}]}, True),
    ],
)
def test_not_dead_end(plan, alive):
    assert check("turn.not_dead_end", True, {"plan": plan, "answer": "教えてください"}) == alive
    assert check("turn.not_dead_end", False, {"plan": plan}) != alive


@pytest.mark.parametrize(
    "status,key", [("need_date", "date"), ("need_time", "time"), ("need_experience", "experience")]
)
def test_synthetic_question_keys(status, key):
    assert question_key({"status": status, "question": {"key": "interest"}}) == key


def test_question_predicates():
    r = {"plan": question(), "prev_question_key": "values", "answer": "お二人ですね。"}
    assert check("question.key", ["party", "has_car"], r)
    assert not check("question.key", "values", r)
    assert check("question.key_not", ["values", "date"], r)
    assert not check("question.key_not", "party", r)
    assert check("question.not_repeat_prev", True, r)
    r["prev_question_key"] = "party"
    assert not check("question.not_repeat_prev", True, r)
    assert check("question.not_repeat_prev", True, {})  # 設問が無ければ繰り返していない
    assert check("question.not_repeat_prev", True, {"prev_question_key": "party", "plan": {"status": "ok"}})
    assert check("question.regex", "何人", r)
    assert check("question.not_regex", "属性", r)
    assert not check("question.not_regex", "何人", r)
    assert check("question.regex", "いつ", {"answer": "了解です。\n\nいつ行きますか？"})
    assert not check("question.regex", "了解", {"answer": "了解です。\n\nいつ行きますか？"})


@pytest.mark.parametrize(
    "answer,text,count",
    [
        ("何人ですか？", "何人ですか？", 1),
        ("いいですね。", "何人ですか？", 1),
        ("何人ですか？車ですか?", "何人ですか？", 2),
        ("Ready?! Yes.", "Who is coming?", 2),
        ("了解です。", "", 0),
    ],
)
def test_questions_count(answer, text, count):
    r = {"answer": answer, "plan": question(text=text) if text else None}
    assert check("answer.questions_max", count, r)
    if count:
        assert not check("answer.questions_max", count - 1, r)


@pytest.mark.parametrize(
    "text,promise",
    [
        ("次に伺います。", True),
        ("お聞きします", True),
        ("教えてください。", True),
        ("確認させてください。", True),
        ("Let me ask.", True),
        ("I'll ask.", True),
        ("Tell me", True),
        ("教えてください。承知しました。", False),
        ("行程を作りました。", False),
    ],
)
def test_open_promise(text, promise):
    assert check("answer.ends_open_promise", True, {"answer": text}) == promise
    assert check("answer.ends_open_promise", False, {"answer": text, "plan": question()})


@pytest.mark.parametrize(
    "plan,available",
    [
        (question(), True),
        ({"status": "need_date", "date_chips": [{}]}, True),
        ({"status": "need_time", "time_chips": [{}]}, True),
        ({"status": "need_experience", "question": {"key": "experience", "free_text": False}}, True),
        ({"status": "ok"}, True),
        (None, False),
    ],
)
def test_free_text_matches_always_available_composer(plan, available):
    assert check("question.has_free_text", True, {"plan": plan}) == available


def test_condition_storage_predicates():
    r = {
        "plan": {
            "plan_state": {"origin": {"ref": "ORG-X", "label": "酒田駅"}, "chosen_values": ["view"], "peak_first": True}
        }
    }
    assert check("plan.origin", {"ref": "ORG-X", "label_regex": "酒田"}, r)
    assert not check("plan.origin", {"label_regex": "象潟"}, r)
    assert not check("plan.origin", {"label_regex": ".*"}, {})
    assert check("plan.values_include", ["view"], r)
    assert not check("plan.values_include", ["move"], r)
    assert check("plan.peak_first", True, r)
    assert not check("plan.peak_first", True, {})


@pytest.mark.parametrize("option", [0, "ひとり"])
def test_tap_option(option):
    selected = tap_option({"key": "party", "option": option}, question())
    assert selected["answer"] == "ひとりです"


@pytest.mark.parametrize("key", ["date", "time"])
@pytest.mark.parametrize("selector", [0, "label", "id"])
def test_tap_chips(key, selector):
    p = {"status": "need_" + key, key + "_chips": [{"id": key + ":600", "label": "候補"}]}
    requested = {"label": "候補", "id": key + ":600"}.get(selector, selector)
    assert tap_option({"key": key, "option": requested}, p)["action"] == {"kind": "chip", "chip_id": key + ":600"}


@pytest.mark.parametrize(
    "tap",
    [
        {"key": "has_car", "option": 0},
        {"key": "party", "option": -1},
        {"key": "party", "option": 20},
        {"key": "party", "option": "missing"},
    ],
)
def test_invalid_tap(tap):
    assert tap_option(tap, question())["label"] == "大人2人"


@pytest.mark.parametrize("hold", [True, False])
def test_runner_hold_and_tap(monkeypatch, hold):
    """hold 無しの既存自動応答、hold での停止、tap の送信と key 記録。"""
    import app.catalog.activity_store as store

    monkeypatch.setattr(store, "get_planning_data", lambda: SimpleNamespace(activities={}))
    sent = []

    def handler(request):
        body = json.loads(request.content) if request.content else {}
        if request.url.path == "/auth/register":
            return httpx.Response(200, json={"login_id": "test"})
        if request.url.path == "/chat":
            events = "event: plan\ndata: " + json.dumps(question()) + "\n\nevent: done\ndata: {}\n\n"
            return httpx.Response(
                200, text=events, headers={"content-type": "text/event-stream", "X-Conversation-Id": "1"}
            )
        if request.url.path == "/plan":
            sent.append(body)
            return httpx.Response(200, json={"plan": {"status": "ok"}, "reply_message": "作りました。"})
        return httpx.Response(200, json={})

    turns = [{"say": "プラン", "hold": hold}]
    if hold:
        turns += [
            {"tap": {"key": "party", "option": 0}, "hold": True},
            {"tap": {"key": "party", "option": 0}, "hold": True},
        ]

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://test") as client:
            return await run_case(client, SimpleNamespace(_events=[]), {"id": "unit", "turns": turns}, 1)

    result = asyncio.run(run())
    first = result["turns"][0]
    assert first["question_key"] == ("party" if hold else None)
    assert first["prev_question_key"] is None
    assert len(sent) == 1
    if hold:
        assert "auto_answers" not in first
        assert sent[0]["answer"] == "ひとりです"
        assert sent[0]["action"]["value"] == 1
        assert result["turns"][1]["prev_question_key"] == "party"
        assert result["turns"][2]["skipped"]
        assert "error" not in result["turns"][2]
    else:
        assert len(first["auto_answers"]) == 1


def test_structured_text_is_still_a_question_without_options():
    r = {
        "answer": "教えてください。",
        "plan": {"status": "need_question", "question": {"text": "いつ行きますか？", "options": []}},
    }
    assert check("answer.ends_open_promise", False, r)
    assert not check("turn.not_dead_end", True, r)
    assert check("answer.questions_max", 1, r)
    assert not check("answer.questions_max", 0, r)


def test_optional_key_and_empty_tap_language():
    assert tap_option({"option": 0}, question())["label"] == "ひとり"
    assert check("answer.lang", "ja", {"answer": "", "input": {"tap": {"option": 0}}})
    assert not check("answer.lang", "ja", {"answer": "", "input": {"say": "test"}})


@pytest.mark.parametrize(
    "plan,expected",
    [
        (question(), "何人で行きますか？"),
        ({"status": "need_date", "date_question": "いつ？"}, "いつ？"),
        ({"status": "need_time", "notes": ["開始時刻は？"]}, "開始時刻は？"),
        ({"status": "ok"}, ""),
    ],
)
def test_tap_answer_fallback(plan, expected):
    from eval.dialogue_runner import tap_answer

    record = {"plan": plan, "answer": ""}
    tap_answer(record)
    assert record["answer"] == expected
    record["answer"] = "返事"
    tap_answer(record)
    assert record["answer"] == "返事"


@pytest.mark.parametrize("available", [True, False])
def test_until_key_and_mismatch_runner(monkeypatch, available):
    import app.catalog.activity_store as store

    monkeypatch.setattr(store, "get_planning_data", lambda: SimpleNamespace(activities={}))
    calls = []

    def handler(request):
        body = json.loads(request.content) if request.content else {}
        if request.url.path == "/auth/register":
            return httpx.Response(200, json={"login_id": "test"})
        if request.url.path == "/chat":
            calls.append(body["message"])
            plan = question("origin") if len(calls) > 1 else question()
            return httpx.Response(
                200,
                text="event: plan\ndata: " + json.dumps(plan) + "\n\nevent: done\ndata: {}\n\n",
                headers={"content-type": "text/event-stream"},
            )
        if request.url.path == "/plan":
            calls.append(body["action"])
            return httpx.Response(200, json={"plan": question("origin") if available else {"status": "ok"}})
        return httpx.Response(200, json={})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://test") as client:
            return await run_case(
                client,
                SimpleNamespace(_events=[]),
                {
                    "id": "seek",
                    "turns": [
                        {"say": "プラン", "hold": True},
                        {"say": "酒田駅から", "until_key": "origin", "hold": True},
                    ],
                },
                1,
            )

    row = asyncio.run(run())
    if available:
        assert calls[-1] == "酒田駅から"
        assert row["turns"][1]["prev_question_key"] == "origin"
        assert row["turns"][1]["seek_answers"][0]["key"] == "party"
    else:
        assert "酒田駅から" not in calls
        assert row["turns"][1]["skipped"]


def test_rescore_does_not_invent_missing_tap_response():
    from eval.dialogue_runner import rescore_turn

    record = {
        "input": {"tap": {"key": "origin", "option": 0}},
        "plan": question(),
        "prev_plan": question(),
        "answer": "",
        "events": [],
        "status": 0,
        "error": "ValueError: tap key origin != displayed party",
    }
    rescore_turn(record, {"expect": {"answer.lang": "ja"}}, "2026-10-30")
    assert record["skipped"]
    assert record["tap_mismatch"]["displayed"] == "party"
    assert not record["verdicts"]
    record = {"input": {"say": "test"}, "answer": "", "events": [], "error": "TimeoutError"}
    rescore_turn(record, {}, "2026-10-30")
    assert not record["passed"]


@pytest.mark.parametrize("tap", [{"key": "wrong", "option": 0}, {"option": "missing"}])
def test_runner_mismatch_continues_with_displayed_answer(monkeypatch, tap):
    import app.catalog.activity_store as store

    monkeypatch.setattr(store, "get_planning_data", lambda: SimpleNamespace(activities={}))
    sent = []

    def handler(request):
        if request.url.path == "/auth/register":
            return httpx.Response(200, json={"login_id": "test"})
        if request.url.path == "/chat":
            return httpx.Response(
                200,
                text="event: plan\ndata: " + json.dumps(question()) + "\n\nevent: done\ndata: {}\n\n",
                headers={"content-type": "text/event-stream"},
            )
        if request.url.path == "/plan":
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"plan": question("has_car", "車で行きますか？"), "reply_message": ""})
        return httpx.Response(200, json={})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://test") as client:
            return await run_case(
                client,
                SimpleNamespace(_events=[]),
                {
                    "id": "mismatch",
                    "turns": [
                        {"say": "プラン", "hold": True},
                        {"tap": {"option": 0}, "before_key": "party", "hold": True},
                        {"tap": tap, "hold": True, "expect": {"answer.lang": "ja", "question.not_repeat_prev": True}},
                    ],
                },
                1,
            )

    row = asyncio.run(run())
    assert row["turns"][1]["skipped"]
    record = row["turns"][2]
    assert len(sent) == 1
    assert sent[0]["action"]["value"] == 2
    assert record["passed"]
    assert record["answer"] == "車で行きますか？"
    assert record["tap_mismatch"]["displayed"] == "party"
