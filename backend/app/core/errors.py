"""保存先（DB）が使えないときの共通の定義（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.4）。

fastapi を import しない（core 層）。HTTP への対応づけ（503）は main.py と routers/_deps.py が行う。
"""
from __future__ import annotations

from sqlalchemy.exc import DBAPIError

DB_UNAVAILABLE = "保存先に接続できません。しばらくしてからもう一度お試しください。"

# 保存先の停止とみなす例外。プログラムの誤り（RuntimeError など）は含めず 500 のまま見せる
DB_ERRORS: tuple[type[Exception], ...] = (DBAPIError, OSError, ConnectionError)


class ChokaiError(Exception):
    """app 内の独自例外の共通の基底。組み込みの例外として捕まえている所は、多重継承で元の型も残す。"""
