"""会話の流れのテストで使う、チャット LLM の代役（台本どおりに返す）と、知識検索の代役を差し込む fixture。"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field, PrivateAttr

from app.schemas.knowledge import GrepMatch, GrepResult, SearchResult
from app.usecases.chat_turn import stream_chat_turn
from tests.support.search_store_fakes import FakeStore, hit


class ScriptedChatModel(BaseChatModel):
    """台本どおりに応答するフェイク。tool_calls はチャンクとして流し、実際の解析経路を通す。"""

    script: list[dict] = Field(default_factory=list)
    seen_tools: list[Any] = Field(default_factory=list)
    seen_tool_choice: list[Any] = Field(default_factory=list)
    seen_messages: list[list[BaseMessage]] = Field(default_factory=list)
    _cursor: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=[convert_to_openai_tool(t) for t in tools], **kwargs)

    def _next(self, messages: list[BaseMessage], kwargs: dict) -> dict:
        self.seen_messages.append(list(messages))
        self.seen_tools.append(kwargs.get("tools"))
        self.seen_tool_choice.append(kwargs.get("tool_choice"))
        step = self.script[min(self._cursor, len(self.script) - 1)]
        self._cursor += 1
        return step

    def _chunks(self, step: dict) -> Iterator[ChatGenerationChunk]:
        if step.get("tool_calls"):
            if step.get("preamble"):  # ツール引数生成中の本文（流してはいけない）
                yield ChatGenerationChunk(message=AIMessageChunk(content=step["preamble"]))
            for i, call in enumerate(step["tool_calls"]):
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        tool_call_chunks=[
                            {
                                "name": call["name"],
                                "args": json.dumps(call["args"], ensure_ascii=False),
                                "id": call.get("id", f"call_{i}"),
                                "index": i,
                                "type": "tool_call_chunk",
                            }
                        ],
                    )
                )
            return
        text = step.get("content", "")
        for i in range(0, len(text), 8):
            yield ChatGenerationChunk(message=AIMessageChunk(content=text[i : i + 8]))

    def _stream(
        self, messages, stop=None, run_manager: CallbackManagerForLLMRun | None = None, **kwargs
    ) -> Iterator[ChatGenerationChunk]:
        for chunk in self._chunks(self._next(messages, kwargs)):
            if run_manager:
                run_manager.on_llm_new_token(chunk.text, chunk=chunk)
            yield chunk

    async def _astream(
        self, messages, stop=None, run_manager: AsyncCallbackManagerForLLMRun | None = None, **kwargs
    ) -> AsyncIterator[ChatGenerationChunk]:
        for chunk in self._chunks(self._next(messages, kwargs)):
            if run_manager:
                await run_manager.on_llm_new_token(chunk.text, chunk=chunk)
            yield chunk

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        merged: AIMessageChunk | None = None
        for chunk in self._chunks(self._next(messages, kwargs)):
            merged = chunk.message if merged is None else merged + chunk.message
        message = AIMessage(
            **(merged or AIMessageChunk(content="")).model_dump(exclude={"type", "id", "tool_call_chunks"})
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


ANSWER = (
    "丸池様の水が青く見えるのは、湧水の透明度と光の散乱によるものと記載されています"
    "（出典: 06_水環境と湧水.md > 4. 主要湧水地 > 4.3 丸池様）。"
    "実際の見え方は天候により変わるため、一次情報をご確認ください。"
)

SEARCH_STEP = {
    "tool_calls": [{"name": "search_knowledge", "args": {"queries": ["丸池様の水が青い理由"]}, "id": "call_a"}]
}


async def collect(**kwargs) -> list[dict]:
    return [e async for e in stream_chat_turn(**kwargs)]


def kinds(events: list[dict]) -> list[str]:
    return [e["event"] for e in events]


def only(events: list[dict], kind: str) -> list[dict]:
    return [e["data"] for e in events if e["event"] == kind]


@pytest.fixture
def store() -> FakeStore:
    return FakeStore(
        SearchResult(hits=[hit()]),
        GrepResult(
            matches=[
                GrepMatch(
                    doc="09_年間カレンダーと運行営業期間.md",
                    heading_path=["5. 山小屋の開設期間"],
                    line="| 祓川ヒュッテ | 通年 |",
                    context="| 祓川ヒュッテ | 通年 |",
                    match_count_in_doc=3,
                )
            ],
            total_matches=12,
        ),
    )


class DeadModel(ScriptedChatModel):
    async def _astream(self, *a, **kw):
        import httpx
        from openai import APIConnectionError

        raise APIConnectionError(request=httpx.Request("POST", "http://test"))
        yield  # pragma: no cover

    def _stream(self, *a, **kw):
        raise NotImplementedError
