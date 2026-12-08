"""保存先（DB）が使えないときの共通の定義（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.4）。

fastapi を import しない（core 層）。HTTP への対応づけ（503）は main.py と routers/_deps.py が行う。
"""
from __future__ import annotations

import socket

from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

DB_UNAVAILABLE = "保存先に接続できません。しばらくしてからもう一度お試しください。"

# 保存先の停止とみなす例外（接続できない・切れた・時間切れ）だけ。制約違反（IntegrityError）・データの誤り（DataError）・
# 一般の OSError・プログラムの誤りは含めず 500 のまま見せる（バグを「保存先に接続できません」で隠さない）
DB_ERRORS: tuple[type[Exception], ...] = (
    OperationalError, InterfaceError, DisconnectionError, PoolTimeoutError, ConnectionError, TimeoutError, socket.gaierror,
)


class ChokaiError(Exception):
    """app 内の独自例外の共通の基底。組み込みの例外として捕まえている所は、多重継承で元の型も残す。"""
