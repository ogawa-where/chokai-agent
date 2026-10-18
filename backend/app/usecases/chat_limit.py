"""チャット生成の受付制限。HTTP に依存せず、待ち行列は作らない。"""
from __future__ import annotations

import asyncio
from functools import lru_cache


class ChatBusy(Exception):
    """同じ利用者の生成が進行中。"""


class ChatCapacity(Exception):
    """全体の生成枠を使い切っている。"""


class ChatLease:
    """取得済みの枠。準備失敗や切断からも安全に解放できる。"""

    def __init__(self, limiter: ChatLimiter, user_id: int):
        self.limiter = limiter
        self.user_id = user_id
        self.released = False

    def release(self) -> None:
        if not self.released:
            self.released = True
            self.limiter.users.remove(self.user_id)
            self.limiter.semaphore.release()


class ChatLimiter:
    """利用者ごとに1枠、プロセス全体では指定数まで許可する。"""

    def __init__(self, capacity: int):
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self.semaphore = asyncio.Semaphore(capacity)
        self.users: set[int] = set()

    async def acquire(self, user_id: int) -> ChatLease:
        if user_id in self.users:
            raise ChatBusy()
        if self.semaphore.locked():
            raise ChatCapacity()
        # 空きがある acquire は中断点を持たず、判定と確保の間に他タスクが入らない。
        await self.semaphore.acquire()
        self.users.add(user_id)
        return ChatLease(self, user_id)


@lru_cache(maxsize=1)
def get_chat_limiter(capacity: int) -> ChatLimiter:
    """単一プロセスの設定値に対応する共有枠。"""
    return ChatLimiter(capacity)
