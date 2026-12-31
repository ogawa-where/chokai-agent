"""test_chat_turn_done_events.py と、それを読む試験が共有する部品。"""

from __future__ import annotations

from app.core.settings import Settings
from app.usecases.chat_turn import stream_chat_turn

QUIET = Settings(osrm_enabled=False)


async def _run(text, plan_turn, settings=QUIET, **kwargs):
    return [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}], plan_turn=plan_turn, settings=settings, **kwargs
        )
    ]
