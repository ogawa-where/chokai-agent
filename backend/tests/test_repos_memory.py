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
