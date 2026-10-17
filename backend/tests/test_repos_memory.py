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
