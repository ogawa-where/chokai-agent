"""保存先（DB）が使えないときの共通の定義（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.4）。

fastapi を import しない（core 層）。HTTP への対応づけ（503）は main.py と routers/_deps.py が行う。
"""
from __future__ import annotations

import socket

from sqlalchemy.exc import DBAPIError, DisconnectionError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

DB_UNAVAILABLE = "保存先に接続できません。しばらくしてからもう一度お試しください。"

# 保存先の停止とみなす例外の型（接続できない・時間切れ）。asyncpg の接続の切断・起動中・接続数の上限・ロック待ちの時間切れ・
# デッドロックは SQLAlchemy が素の DBAPIError で投げるので、型だけでは足りず is_db_unavailable が SQLSTATE も見る
DB_ERRORS: tuple[type[Exception], ...] = (
    OperationalError, InterfaceError, DisconnectionError, PoolTimeoutError, ConnectionError, TimeoutError, socket.gaierror,
)
# 一時的な失敗の SQLSTATE：08 接続の例外・53 資源の不足（接続数など）・57 運用者の介入（停止・起動中・取消）・
# 55P03 ロック待ちの時間切れ・40P01 デッドロック・40001 直列化の失敗。23（制約違反）・22（データの誤り）は含めない
_TEMPORARY_SQLSTATES = ("08", "53", "57", "55P03", "40P01", "40001")


def _sqlstate(exc: BaseException | None) -> str | None:
    """DBAPI の例外（とその原因）から SQLSTATE を探す。asyncpg の例外は sqlstate、アダプタは pgcode を持つ。"""
    seen = 0
    while exc is not None and seen < 4:
        code = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
        if isinstance(code, str):
            return code
        exc = exc.__cause__ or exc.__context__
        seen += 1
    return None


def describe_failure(exc: BaseException) -> str:
    """ログの 1 行に入れる、失敗の要約（例外の型と、いちばん奥の原因の型だけ。SQLAlchemy の DBAPIError は orig をたどる。文面は SQL・値・発話を含みうるので入れない）。"""
    root, seen = exc, 0
    while (nxt := root.__cause__ or root.__context__ or getattr(root, "orig", None)) is not None and seen < 8:
        root, seen = nxt, seen + 1
    return type(exc).__name__ if root is exc else f"{type(exc).__name__} ({type(root).__name__})"


def is_db_unavailable(exc: BaseException) -> bool:
    """保存先が（一時的に）使えない失敗か。接続・切断・起動中・接続数の上限・時間切れ・デッドロックは真。
    制約違反・データの誤り・プログラムの誤り・一般の OSError は偽（500 のまま見せる）。"""
    if isinstance(exc, DB_ERRORS):
        return True
    if isinstance(exc, DBAPIError):
        if exc.connection_invalidated:
            return True
        code = _sqlstate(exc.orig)
        return code is not None and code.startswith(_TEMPORARY_SQLSTATES)
    return False


class ChokaiError(Exception):
    """app 内の独自例外の共通の基底。組み込みの例外として捕まえている所は、多重継承で元の型も残す。"""
