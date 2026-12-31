"""test_chat_turn.py と、それを読む試験が共有する部品。"""

from __future__ import annotations

from tests.support.chat_fakes import ScriptedChatModel


class DeadModel(ScriptedChatModel):
    async def _astream(self, *a, **kw):
        import httpx
        from openai import APIConnectionError

        raise APIConnectionError(request=httpx.Request("POST", "http://test"))
        yield  # pragma: no cover

    def _stream(self, *a, **kw):
        raise NotImplementedError
