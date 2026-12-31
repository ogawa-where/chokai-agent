"""/chat の SSE の保存（routers/chat.py の _sse_stream）の「何が残り、何が残らないか」を固定する特性化テスト。

保存の単位は 3 つ：プランの snapshot（`plan` イベントの時点で確定。画面へ snapshot_id を渡すため）、
最終の答え（`done` の直前に 1 件）、切断・キャンセル時の「途中までの答え」（plan があり答えが未保存のときだけ）。
どれも 1 回の書き込みなので、ストリームの最後を 1 つのトランザクションにまとめる余地は無い（まとめる案は見送った）。
"""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest

from app.core.settings import get_settings
from app.routers import chat as chat_router
from app.usecases.records import conversations, turn_prep
from tests.support.conversation_api import (
    DONE,
    T0,
    _payload,
    _user,
    client,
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
    prep = await turn_prep.prepare_turn(repos, user, None, "plan", T0)
    payload = _payload()
    _, script = scripted
    script.append(
        [{"event": "plan", "data": payload.model_dump(mode="json")}, {"event": "token", "data": {"text": "答え"}}, DONE]
    )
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
    prep = await turn_prep.prepare_turn(repos, user, None, "plan", T0)
    _, script = scripted
    script.append([{"event": "plan", "data": _payload().model_dump(mode="json")}, DONE])

    async def broken(*args, **kwargs):
        raise RuntimeError("db down")

    with patch.object(turn_prep, "record_answer", broken):
        chunks = [parse_sse(c)[0] async for c in chat_router._sse_stream(repos, prep, get_settings())]
    assert [name for name, _ in chunks] == ["turn", "plan", "error"]
    assert chunks[-1][1]["code"] == "generic" and chunks[-1][1]["recoverable"] is True
    assert len(await repos.list_snapshots(prep.conversation.id)) == 1
    assert await _roles(repos, prep) == ["user"]


@pytest.mark.asyncio
async def test_failed_plan_save_leaves_neither_snapshot_nor_answer(repos, scripted):
    """プランの保存が失敗すると、その plan イベントを流さずに打ち切る。snapshot も assistant も残らない。"""
    user = await _user(repos)
    prep = await turn_prep.prepare_turn(repos, user, None, "plan", T0)
    _, script = scripted
    script.append([{"event": "plan", "data": _payload().model_dump(mode="json")}, DONE])

    async def broken(*args, **kwargs):
        raise RuntimeError("db down")

    with patch.object(turn_prep, "record_plan", broken):
        chunks = [parse_sse(c)[0] async for c in chat_router._sse_stream(repos, prep, get_settings())]
    assert [name for name, _ in chunks] == ["turn", "error"]
    assert await repos.list_snapshots(prep.conversation.id) == []
    assert await _roles(repos, prep) == ["user"]


@pytest.mark.asyncio
async def test_cancel_after_the_plan_but_before_any_text_saves_only_the_anchor(repos, scripted):
    """plan を流した後のキャンセル（本文なし）は、プランの要約文を「途中の答え」として 1 件だけ保存する。"""
    from app.usecases.planning.write.answer_text import plan_answer_text

    user = await _user(repos)
    prep = await turn_prep.prepare_turn(repos, user, None, "plan", T0)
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


def _failing_stream(monkeypatch, events, exc):
    async def fake_stream(messages, **kwargs):
        for ev in events:
            yield ev
        raise exc

    monkeypatch.setattr(chat_router, "stream_chat_turn", fake_stream)


def test_unexpected_exception_mid_stream_ends_with_one_error_event_and_frees_the_lease(
    client, repos, monkeypatch, caplog
):
    """/chat の途中で予期しない例外が出ても、error イベント（generic）を 1 つ流してから閉じる。枠は戻り、保存済みの分は今のまま。"""
    from tests.support.conversation_api import _register

    _register(client)
    payload = _payload()
    _failing_stream(
        monkeypatch,
        [{"event": "plan", "data": payload.model_dump(mode="json")}, {"event": "token", "data": {"text": "途中"}}],
        RuntimeError("boom"),
    )
    res = client.post("/chat", json={"message": "プランを"})
    assert res.status_code == 200
    events = parse_sse(res.text)
    assert [e for e, _ in events][-1] == "error"
    assert [e for e, _ in events].count("error") == 1
    err = events[-1][1]
    assert err["code"] == "generic" and err["recoverable"] is True and "boom" not in err["message"]
    assert any("boom" in r.getMessage() or r.exc_info for r in caplog.records)
    conv = int(res.headers["x-conversation-id"])
    # 今と同じ：発話と plan の snapshot は残り、答え（assistant）は残らない
    assert [m["role"] for m in client.get(f"/conversations/{conv}").json()["messages"]] == ["user"]
    assert len(asyncio.run(repos.list_snapshots(conv))) == 1

    # 枠は戻っている：続けて送れる（chat_busy の 409 にならない）
    # monkeypatch.undo は他の差し替え（LLM を使わない autouse の fixture）まで戻し、本物の LLM（127.0.0.1:8000）へつないで止まる。
    # 続きの送信は、本物の流れではなく普通に答える偽の流れにする（枠が戻っていることだけを見る）
    async def ok_stream(messages, **kwargs):
        yield {"event": "token", "data": {"text": "はい"}}
        yield DONE

    monkeypatch.setattr(chat_router, "stream_chat_turn", ok_stream)
    assert client.post("/chat", json={"message": "もう一度", "conversation_id": conv}).status_code == 200


@pytest.mark.asyncio
async def test_cancellation_is_not_swallowed_by_the_outer_error_guard(repos, scripted, monkeypatch):
    """取消・切断（CancelledError）は握りつぶさず、error イベントも流さない。枠は戻る。"""
    from app.usecases.backends.chat_limit import ChatLimiter

    user = await _user(repos)
    prep = await turn_prep.prepare_turn(repos, user, None, "plan", T0)
    started = asyncio.Event()

    async def hang(messages, **kwargs):
        started.set()
        await asyncio.sleep(3600)
        yield {"event": "token", "data": {"text": "x"}}

    monkeypatch.setattr(chat_router, "stream_chat_turn", hang)
    lease = ChatLimiter(4, 5).reserve(user.id)
    await lease.wait()
    seen: list[str] = []

    async def consume():
        async for chunk in chat_router._queued_stream(
            lease, repos, prep, get_settings(), chat_router.ChatRequest(message="x")
        ):
            seen.append(chunk)

    task = asyncio.create_task(consume())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not any("event: error" in c for c in seen)
    assert lease.released


@pytest.mark.asyncio
async def test_llm_calls_are_saved_in_meta_but_not_returned_to_the_screen(repos, scripted):
    """ターンで集めた呼び出しごとの使用量は assistant の meta に残り、会話の取得では画面へ返さない。"""
    from app.usecases.backends import llm_pool

    user = await _user(repos)
    prep = await turn_prep.prepare_turn(repos, user, None, "質問", T0)
    call = {
        "purpose": "agent",
        "tools": ["search_knowledge"],
        "prompt_tokens": 5,
        "completion_tokens": 2,
        "host": "mafu",
    }
    _, script = scripted
    script.append([{"event": "token", "data": {"text": "答え"}}, DONE])
    real = chat_router.stream_chat_turn

    async def with_call(*args, **kwargs):
        llm_pool.current.get().llm_calls.append(call)
        async for event in real(*args, **kwargs):
            yield event

    with patch.object(chat_router, "stream_chat_turn", with_call):
        async for _ in chat_router._sse_stream(repos, prep, get_settings()):
            pass
    rows = await repos.list_messages(prep.conversation.id)
    assert rows[-1].meta["llm_calls"] == [call]
    from app.routers import conversations as conversations_router

    detail = conversations_router._detail(await repos.get_conversation(prep.conversation.id), rows)
    assert all("llm_calls" not in m.meta for m in detail.messages)
