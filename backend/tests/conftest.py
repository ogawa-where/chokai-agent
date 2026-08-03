from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.settings import get_settings
from app.crud.knowledge_store import KnowledgeStore

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_SET = REPO_ROOT / "eval" / "retrieval_eval_set.jsonl"


@pytest.fixture(scope="session")
def settings():
    return get_settings()


@pytest.fixture(scope="session")
def store(settings) -> KnowledgeStore:
    """チャンク・行インデックスのみ（モデルは遅延ロードなので高速）。"""
    return KnowledgeStore(settings)


@pytest.fixture(scope="session")
def indexed_store(store) -> KnowledgeStore:
    """密＋疎インデックスまで用意したストア（初回はモデルロード＋構築が走る）。"""
    store.ensure_index()
    return store


@pytest.fixture(scope="session")
def eval_questions() -> list[dict]:
    return [
        json.loads(line)
        for line in EVAL_SET.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
