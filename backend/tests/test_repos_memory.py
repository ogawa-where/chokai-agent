"""MemoryRepos の往復テスト（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

本体は tests/repo_contract.py（PgRepos と共通）。
"""
from __future__ import annotations

import asyncio

import pytest

from app.crud.repos_memory import MemoryRepos
from tests.repo_contract import CONTRACT


@pytest.mark.parametrize("case", CONTRACT, ids=lambda f: f.__name__)
def test_contract(case):
    asyncio.run(case(MemoryRepos()))


def test_list_conversation_items():
    from datetime import datetime, timezone
    from dataclasses import FrozenInstanceError

    async def check():
        repos = MemoryRepos()
        user = await repos.create_user("a", "A", "ja")
        other = await repos.create_user("b", "B", "ja")
        assert await repos.list_conversation_items(user.id) == []
        empty = await repos.create_conversation(user.id, "empty")
        foreign = await repos.create_conversation(other.id, "foreign")
        await repos.add_message(foreign.id, "user", "hi", {})
        rows = []
        at = datetime(2026, 10, 22, tzinfo=timezone.utc)
        for i in range(51):
            conv = await repos.create_conversation(user.id, str(i))
            await repos.add_message(conv.id, "user", "hi", {})
            await repos.touch_conversation(conv.id, at)
            rows.append(conv)
        await repos.add_snapshot(rows[-1].id, {"status": "ok"}, {}, None, "chat", None)
        for conv in rows[-2:]:
            await repos.add_snapshot(conv.id, {"status": "need_date"}, {}, None, "chat", None)
        items = await repos.list_conversation_items(user.id)
        assert [r.id for r in items] == [r.id for r in reversed(rows)][:50]
        assert items[0].has_plan is True
        assert all(not r.has_plan for r in items[1:])
        assert items[0].title == rows[-1].title
        assert items[0].started_at == rows[-1].started_at
        assert items[0].last_at == at
        assert await repos.list_conversation_items(user.id, limit=1) == items[:1]
        assert await repos.list_conversation_items(user.id, limit=0) == []
        with pytest.raises(FrozenInstanceError):
            items[0].title = "changed"
        # last_at takes precedence over id.
        await repos.touch_conversation(rows[0].id, at.replace(day=23))
        assert (await repos.list_conversation_items(user.id, limit=1))[0].id == rows[0].id

    asyncio.run(check())
