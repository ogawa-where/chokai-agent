"""MemoryRepos の往復テスト（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

本体は tests/repo_contract.py（PgRepos と共通）。
"""
from __future__ import annotations

import asyncio
from dataclasses import FrozenInstanceError

import pytest

from app.crud.repos_memory import MemoryRepos
from tests.repo_contract import CONTRACT


@pytest.mark.parametrize("case", CONTRACT, ids=lambda f: f.__name__)
def test_contract(case):
    asyncio.run(case(MemoryRepos()))


def test_list_conversation_item_is_frozen():
    async def check():
        repos = MemoryRepos()
        user = await repos.create_user("a", "A", "ja")
        conv = await repos.create_conversation(user.id, "相談")
        await repos.add_message(conv.id, "user", "hi", {})
        (item,) = await repos.list_conversation_items(user.id)
        with pytest.raises(FrozenInstanceError):
            item.title = "changed"

    asyncio.run(check())


def test_outer_repos_inside_transaction_is_detected():
    """transaction() のブロックの中で外側の repos を使うと RuntimeError（PgRepos では別の接続になり、書き込みが外に出る）。"""
    async def check():
        repos = MemoryRepos()
        user = await repos.create_user("a", "A", "ja")
        async with repos.transaction() as tx:
            await tx.set_preferences(user.id, {"x": 1})
            with pytest.raises(RuntimeError, match="外側の repos.set_preferences"):
                await repos.set_preferences(user.id, {"x": 2})
            async with tx.transaction() as inner:
                with pytest.raises(RuntimeError):
                    await repos.get_preferences(user.id)
                await inner.set_preferences(user.id, {"x": 3})
        assert await repos.get_preferences(user.id) == {"x": 3}  # ブロックを出れば外側も使える
        # 別のタスクがブロックの外で使うのは妨げない
        async with repos.transaction() as tx:
            async def other():
                return await repos.get_user(user.id)

            assert await asyncio.create_task(other()) is not None
            await tx.get_user(user.id)

    asyncio.run(check())


def test_conversation_list_returns_up_to_200_newest_first():
    """会話の一覧は 50 件で切らない（上限は 200。docs/04 §1.3）。"""
    from app.usecases import conversations

    async def check():
        repos = MemoryRepos()
        user = await repos.create_user("a", "A", "ja")
        ids = []
        for i in range(205):
            conv = await repos.create_conversation(user.id, str(i))
            await repos.add_message(conv.id, "user", "hi", {})
            ids.append(conv.id)
        items = await conversations.list_conversation_items(repos, user)
        assert len(items) == conversations.CONVERSATION_LIST_LIMIT == 200
        assert items[0].id == ids[-1]

    asyncio.run(check())
