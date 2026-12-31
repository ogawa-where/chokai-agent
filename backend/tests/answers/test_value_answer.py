import json
from types import SimpleNamespace

import pytest

from app.usecases.answers.value_answer import classify_values_answer


class FakeLLM:
    def __init__(self, content):
        self.content = content
        self.calls = 0

    def bind(self, **kwargs):
        assert kwargs == {"temperature": 0}
        return self

    async def ainvoke(self, messages):
        self.calls += 1
        return SimpleNamespace(content=self.content)


@pytest.mark.asyncio
async def test_validation():
    entries = [
        dict(value=v, evidence=e)
        for v, e in [
            ("bad", "休息"),
            ("learn", "absent"),
            ("rest", "休息"),
            ("view", "風景"),
            ("local", "文化"),
            ("unique", "珍しい"),
        ]
    ]
    llm = FakeLLM(json.dumps(dict(like=entries, dislike=[dict(value="unique", evidence="珍しい")])))
    assert await classify_values_answer(llm, "休息と風景と文化、珍しいのは嫌", "ja") == (["rest", "view"], [])
    assert llm.calls == 1


@pytest.mark.asyncio
async def test_parse_error_and_normalized_evidence():
    assert await classify_values_answer(FakeLLM("not json"), "rest", "en") is None
    llm = FakeLLM('{"like":[{"value":"rest","evidence":"ABC"}],"dislike":[]}')
    assert await classify_values_answer(llm, "ＡＢＣ", "en") == (["rest"], [])


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["hit", "none", "date"])
async def test_chat_fallback(monkeypatch, mode):
    from app.usecases import chat_turn
    from app.usecases.answers import value_answer
    from app.usecases.chat_turn import agent_graph
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from tests.planning.intake.test_values_flow import DAY, NOW
    from tests.support.planning_fakes import fair

    class ReachedGraph(Exception):
        pass

    def graph(*args, **kwargs):
        raise ReachedGraph

    monkeypatch.setattr(agent_graph, "build_graph", graph)
    calls = []

    async def classify(llm, text, lang):
        calls.append(text)
        return (["rest"], ["move"]) if mode == "hit" else None

    monkeypatch.setattr(value_answer, "classify_values_answer", classify)
    shown = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(user_text="鳥海山に行きたい", now=NOW, weather=fair(DAY), intake_questions=True, offer_options=True),
    )
    turn = PlanTurn(
        plan_payload=shown,
        user_text="とにかく休みたい" + ("、明日" if mode == "date" else ""),
        now=NOW,
        weather=fair(DAY),
    )
    if mode == "hit":
        events = [e async for e in chat_turn.stream_chat_turn([], plan_turn=turn, llm=object())]
        assert [e["event"] for e in events] == ["plan", "token", "done"]
        payload = events[0]["data"]
        assert payload["status"] == "need_experience"
        assert payload["plan_state"]["chosen_values"] == ["rest"]
        assert payload["plan_state"]["values"]["move"]["mean"] < 0
    else:
        with pytest.raises(ReachedGraph):
            async for _ in chat_turn.stream_chat_turn([], plan_turn=turn, llm=object()):
                pass
    assert len(calls) == (0 if mode == "date" else 1)
