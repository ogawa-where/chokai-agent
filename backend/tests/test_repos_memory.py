"""MemoryRepos の往復テスト（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。"""
from __future__ import annotations

import asyncio
import datetime as dt

from app.crud.repos_memory import MemoryRepos

T0 = dt.datetime(2026, 10, 17, 9, 0, tzinfo=dt.timezone.utc)


def run(coro):
    return asyncio.run(coro)


def test_users_and_sessions_roundtrip():
    async def go():
        r = MemoryRepos()
        u = await r.create_user("a01", "Aさん", "ja")
        assert (await r.get_user(u.id)) == u
        assert (await r.get_user_by_login("a01")) == u
        assert await r.get_user_by_login("zzz") is None
        assert await r.get_user(999) is None
        await r.set_user_lang(u.id, "en")
        assert (await r.get_user(u.id)).lang == "en"
        assert await r.get_session("nope") is None
        s = await r.create_session("tok", u.id, T0)
        assert (await r.get_session("tok")) == s and s.revoked_at is None
        await r.revoke_session("tok", T0)
        assert (await r.get_session("tok")).revoked_at == T0

    run(go())


def test_preferences_roundtrip():
    async def go():
        r = MemoryRepos()
        u = await r.create_user("a01", "A", "ja")
        assert await r.get_preferences(u.id) is None
        await r.set_preferences(u.id, {"x": 1})
        await r.set_preferences(u.id, {"x": 2})
        assert await r.get_preferences(u.id) == {"x": 2}

    run(go())


def test_conversations_and_messages():
    async def go():
        r = MemoryRepos()
        u = await r.create_user("a01", "A", "ja")
        assert await r.latest_conversation(u.id) is None
        c1 = await r.create_conversation(u.id, "一つ目")
        c2 = await r.create_conversation(u.id, "二つ目")
        assert (await r.get_conversation(c1.id)) == c1
        assert await r.get_conversation(999) is None
        await r.touch_conversation(c1.id, T0 + dt.timedelta(days=1))
        assert (await r.get_conversation(c1.id)).last_at == T0 + dt.timedelta(days=1)
        assert (await r.latest_conversation(u.id)).id == c1.id
        assert [c.id for c in await r.list_conversations(u.id)] == [c1.id, c2.id]
        m1 = await r.add_message(c1.id, "user", "こんにちは", {})
        m2 = await r.add_message(c1.id, "assistant", "どうも", {"k": 1})
        assert [m.id for m in await r.list_messages(c1.id)] == [m1.id, m2.id]
        assert m2.meta == {"k": 1}
        assert await r.list_messages(c2.id) == []

    run(go())


def test_snapshots_seq_and_latest():
    async def go():
        r = MemoryRepos()
        u = await r.create_user("a01", "A", "ja")
        c1 = await r.create_conversation(u.id, "t")
        c2 = await r.create_conversation(u.id, "t")
        s1 = await r.add_snapshot(c1.id, {"p": 1}, {"s": 1}, None, "chat", None)
        s2 = await r.add_snapshot(c1.id, {"p": 2}, {"s": 2}, {"a": 1}, "chat", s1.id)
        o1 = await r.add_snapshot(c2.id, {}, {}, None, "chat", None)
        assert (s1.seq, s2.seq, o1.seq) == (1, 2, 1)
        assert s2.undo_of == s1.id and s2.action == {"a": 1}
        assert (await r.latest_snapshot(c1.id)) == s2
        assert [s.seq for s in await r.list_snapshots(c1.id)] == [1, 2]
        assert (await r.get_snapshot(s1.id)) == s1
        assert await r.get_snapshot(999) is None
        c3 = await r.create_conversation(u.id, "t")
        assert await r.latest_snapshot(c3.id) is None

    run(go())


def test_saved_plans_and_events():
    async def go():
        r = MemoryRepos()
        u = await r.create_user("a01", "A", "ja")
        c = await r.create_conversation(u.id, "t")
        sn = await r.add_snapshot(c.id, {}, {}, None, "chat", None)
        p1 = await r.save_plan(u.id, c.id, sn.id, "案1", "h1")
        p2 = await r.save_plan(u.id, c.id, sn.id, "案2", "h2")
        assert p1.deleted_at is None and p1.content_hash == "h1"
        assert (await r.find_saved_by_hash(u.id, "h1")) == p1
        assert await r.find_saved_by_hash(u.id, "zz") is None
        assert [p.id for p in await r.list_saved(u.id)] == [p2.id, p1.id]
        assert (await r.get_saved(p1.id)) == p1
        await r.delete_saved(p1.id, T0)
        assert await r.find_saved_by_hash(u.id, "h1") is None
        assert [p.id for p in await r.list_saved(u.id)] == [p2.id]
        assert (await r.get_saved(p1.id)).deleted_at == T0
        assert await r.get_saved(999) is None
        await r.add_event(u.id, c.id, "k", {"a": 1})
        await r.add_event(u.id, None, "k2", {})

    run(go())
