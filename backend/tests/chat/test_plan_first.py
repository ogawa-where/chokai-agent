"""初回ルーティングの純粋テスト。"""

import pytest
from langchain_openai import ChatOpenAI

from app.usecases.chat_turn.model_choice import bind_plan_first
from app.usecases.planning.read.request_kind import wants_plan_first
from app.usecases.tools import TOOLS


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Can we go on the 25th?", True),
        ("I want to go tomorrow", True),
        ("明日行きたい", True),
        ("明日の天気は？", False),
        ("Is the onsen open tomorrow?", False),
        ("What time does Apon Nishihama close tomorrow?", False),
        ("元滝の駐車場は？", False),
        ("明日", False),
        ("Can we go?", False),
        ("We plan to go tomorrow; what is the parking fee?", False),
        ("Can we go tomorrow in the rain?", False),
        ("明後日行こう", True),
        ("土曜の予定を組んで", True),
        ("Let's visit at 10:30", True),
        ("We are going tomorrow", True),
    ],
)
def test_wants_plan_first(text, expected):
    assert wants_plan_first(text) is expected


def test_openai_compatible_binding_accepts_named_function():
    llm = ChatOpenAI(api_key="unused", base_url="http://unused.invalid/v1")
    bound = bind_plan_first(llm, TOOLS)
    assert bound.kwargs["tool_choice"] == {
        "type": "function",
        "function": {"name": "plan_day"},
    }


@pytest.mark.parametrize("error", [ValueError, TypeError, NotImplementedError])
def test_specific_binding_falls_back_to_required(error):
    class UnsupportedModel:
        def __init__(self):
            self.choices = []

        def bind_tools(self, tools, *, tool_choice):
            self.choices.append(tool_choice)
            if isinstance(tool_choice, dict):
                raise error("named choice unsupported")
            return tool_choice

    llm = UnsupportedModel()
    assert bind_plan_first(llm, TOOLS) == "required"
    assert len(llm.choices) == 2
