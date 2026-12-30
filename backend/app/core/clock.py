"""現在時刻（UTC）の置き場。routers と crud が同じものを使う。"""

from __future__ import annotations

from datetime import UTC, datetime


def utcnow() -> datetime:
    """現在時刻（UTC）。テストは期限切れを確かめるために、これを呼ぶ側のモジュールで差し替える。"""
    return datetime.now(UTC)
