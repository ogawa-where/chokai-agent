"""評価の実行時にだけ使う、答えの照合の記録（本番では何も記録しない）。"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

_entries: ContextVar[list[dict[str, Any]] | None] = ContextVar("answer_check_trace", default=None)


def begin() -> list[dict[str, Any]]:
    """この文脈での記録を始める。戻り値の一覧に、照合のたびに 1 件ずつ足される。"""
    entries: list[dict[str, Any]] = []
    _entries.set(entries)
    return entries


def end() -> None:
    _entries.set(None)


def active() -> bool:
    return _entries.get() is not None


def record(entry: dict[str, Any]) -> None:
    entries = _entries.get()
    if entries is not None:
        entries.append(entry)
