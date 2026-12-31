"""SSE の done・tool_start の実際の項目が、OpenAPI のモデル（DoneEvent・ToolStartEvent）に書かれていることを固定する。

routers/chat.py が done に足す cards と、planning の進行が流す tool_start の planKey は、モデルに無いと
スキーマと実応答がずれる。実際に流す dict をモデルに通して、項目が落ちないことを見る。
"""

from __future__ import annotations

import asyncio

from app.schemas.chat import DoneEvent, ToolStartEvent
from app.usecases.answers.answer_cards import weather_card
from app.usecases.planning.core.progress import stage, with_progress


def test_done_keeps_cards():
    card = weather_card("2026-12-10", "遊佐", {"weather_text": "晴れ", "pop": 10}, None, [])
    assert card is not None
    data = {"finish_reason": "stop", "citations": [], "tool_calls": 0, "context_chars_used": 0, "cards": [card]}
    assert DoneEvent.model_validate(data).model_dump(exclude_none=True)["cards"] == [card]
    assert "cards" not in DoneEvent().model_dump(exclude_none=True)
    assert "cards" in DoneEvent.model_json_schema()["properties"]


def test_tool_start_keeps_plan_key():
    async def events():
        async def inner():
            stage("weather")
            yield {"event": "token", "data": {"text": "x"}}

        return [e async for e in with_progress(inner())]

    start = next(e for e in asyncio.run(events()) if e["event"] == "tool_start")
    assert ToolStartEvent.model_validate(start["data"]).model_dump(exclude_none=True)["planKey"] == "weather"
    assert "planKey" in ToolStartEvent.model_json_schema()["properties"]
