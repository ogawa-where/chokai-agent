"""/chat の SSE の保存（routers/chat.py の _sse_stream）の「何が残り、何が残らないか」を固定する特性化テスト。

保存の単位は 3 つ：プランの snapshot（`plan` イベントの時点で確定。画面へ snapshot_id を渡すため）、
最終の答え（`done` の直前に 1 件）、切断・キャンセル時の「途中までの答え」（plan があり答えが未保存のときだけ）。
どれも 1 回の書き込みなので、ストリームの最後を 1 つのトランザクションにまとめる余地は無い（docs/25 D-1 の見送り）。
"""
from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest

from app.core.settings import get_settings
from app.routers import chat as chat_router
from app.usecases import conversations
from tests.test_conversations import (  # noqa: F401 - fixture
    DONE,
    T0,
    _payload,
    _user,
    fixed_build_plan,
    parse_sse,
    repos,
    scripted,
)


async def _roles(repos, prep) -> list[str]:
    return [m.role for m in await repos.list_messages(prep.conversation.id)]


@pytest.mark.asyncio
async def test_close_after_done_saves_the_answer_once_and_no_cancelled_anchor(repos, scripted):
    """答えを保存して done を流した後に切断しても、「途中の答え」を足さない（assistant は 1 件）。"""
    user = await _user(repos)
    prep = await conversations.prepare_turn(repos, user, None, "plan", T0)
    payload = _payload()
    _, script = scripted
    script.append([{"event": "plan", "data": payload.model_dump(mode="json")},
                   {"event": "token", "data": {"text": "答え"}}, DONE])
    stream = chat_router._sse_stream(repos, prep, get_settings())
    names = []
    async for chunk in stream:
        names.append(parse_sse(chunk)[0][0])
        if names[-1] == "done":
            break
    await stream.aclose()
    assert names == ["turn", "plan", "token", "done"]
    rows = await repos.list_messages(prep.conversation.id)
    assert [m.role for m in rows] == ["user", "assistant"]
    assert "cancelled" not in rows[-1].meta and rows[-1].content == "答え"
    assert len(await repos.list_snapshots(prep.conversation.id)) == 1


@pytest.mark.asyncio
async def test_failed_answer_save_keeps_the_snapshot_and_reports_an_error(repos, scripted):
    """答えの保存が失敗すると error イベントで打ち切る。plan で確定した snapshot はそのまま残り、assistant は残らない。"""
    user = await _user(repos)
    prep = await conversations.prepare_turn(repos, user, None, "plan", T0)
    _, script = scripted
    script.append([{"event": "plan", "data": _payload().model_dump(mode="json")}, DONE])

    async def broken(*args, **kwargs):
        raise RuntimeError("db down")

    with patch.object(conversations, "record_answer", broken):
        chunks = [parse_sse(c)[0] async for c in chat_router._sse_stream(repos, prep, get_settings())]
    assert [name for name, _ in chunks] == ["turn", "plan", "error"]
    assert chunks[-1][1]["code"] == "generic" and chunks[-1][1]["recoverable"] is True
    assert len(await repos.list_snapshots(prep.conversation.id)) == 1
    assert await _roles(repos, prep) == ["user"]


@pytest.mark.asyncio
async def test_failed_plan_save_leaves_neither_snapshot_nor_answer(repos, scripted):
    """プランの保存が失敗すると、その plan イベントを流さずに打ち切る。snapshot も assistant も残らない。"""
    user = await _user(repos)
    prep = await conversations.prepare_turn(repos, user, None, "plan", T0)
    _, script = scripted
    script.append([{"event": "plan", "data": _payload().model_dump(mode="json")}, DONE])

    async def broken(*args, **kwargs):
        raise RuntimeError("db down")

    with patch.object(conversations, "record_plan", broken):
        chunks = [parse_sse(c)[0] async for c in chat_router._sse_stream(repos, prep, get_settings())]
    assert [name for name, _ in chunks] == ["turn", "error"]
    assert await repos.list_snapshots(prep.conversation.id) == []
    assert await _roles(repos, prep) == ["user"]


@pytest.mark.asyncio
async def test_cancel_after_the_plan_but_before_any_text_saves_only_the_anchor(repos, scripted):
    """plan を流した後のキャンセル（本文なし）は、プランの要約文を「途中の答え」として 1 件だけ保存する。"""
    from app.usecases.plan_day import plan_answer_text
    user = await _user(repos)
    prep = await conversations.prepare_turn(repos, user, None, "plan", T0)
    payload = _payload()

    async def events(*args, **kwargs):
        yield {"event": "plan", "data": payload.model_dump(mode="json")}
        raise asyncio.CancelledError

    with patch.object(chat_router, "stream_chat_turn", events):
        stream = chat_router._sse_stream(repos, prep, get_settings())
        await anext(stream)
        await anext(stream)
        with pytest.raises(asyncio.CancelledError):
            await anext(stream)
    rows = await repos.list_messages(prep.conversation.id)
    assert [m.role for m in rows] == ["user", "assistant"]
    assert rows[-1].content == plan_answer_text(payload, lang=prep.lang)
    assert rows[-1].meta["cancelled"] is True
    assert len(await repos.list_snapshots(prep.conversation.id)) == 1
