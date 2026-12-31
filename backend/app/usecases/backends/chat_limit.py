"""利用者ごとの重複防止と、プロセス共通の FIFO 生成待ち行列。"""

from __future__ import annotations

import asyncio
import weakref
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from functools import lru_cache
from time import monotonic

from app.core.errors import ChokaiError

_user_locks: weakref.WeakValueDictionary[int, asyncio.Lock] = (
    weakref.WeakValueDictionary()
)  # 使われなくなった鍵は自動で消える


def user_state_lock(user_id: int) -> asyncio.Lock:
    """利用者ごとの「状態を読んで書く」順番待ち（/plan の全体と、/chat の前提を読む準備だけ）。単一プロセス前提。

    /chat は生成の間は持たない（数十秒の LLM の間 /plan を止めない）。再入できないので、同じ経路で二重に取らない。
    持っている間に LLM・天気を待つのは /plan の組み立てだけ（/chat の準備は DB だけ）。
    """
    return _user_locks.setdefault(user_id, asyncio.Lock())


class ChatBusy(ChokaiError):
    """同じ利用者の生成・待機が進行中。"""


class ChatCapacity(ChokaiError):
    """生成枠の待機期限を超えた。"""


class ChatLease:
    def __init__(self, limiter, user_id):
        self.limiter = limiter
        self.user_id = user_id
        self.released = False
        self.active = False
        self.conversation_id: int | None = None  # 分かった時点で /chat が入れる（生成中の会話の判定用。不明なら None）
        self.changed = asyncio.Event()
        self.deadline = monotonic() + limiter.timeout

    @property
    def position(self):
        return self.limiter.running + self.limiter.waiters.index(self) if not self.active else 0

    async def wait(self):
        while not self.active:
            self.changed.clear()
            try:
                await asyncio.wait_for(self.changed.wait(), max(0, self.deadline - monotonic()))
            except TimeoutError:
                self.release()
                raise ChatCapacity() from None

    async def queue_positions(self) -> AsyncGenerator[int, None]:
        """順番待ちの間、位置が変わるたびにその位置（前に何人いるか）を返す。枠が取れたら終わる。

        /chat・/plan の SSE が `queue` イベントにするための待ち方（wait は位置を返さない）。待つ前に changed を落として
        から位置を返し、返した後（受け取る側が処理する間に枠が取れうる）にもう一度 active を見てから待つ。
        期限（deadline）を超えたら ChatCapacity。枠は解放しない（呼び出し側が release する）。
        """
        while not self.active:
            self.changed.clear()
            yield self.position
            if self.active:
                break
            try:
                await asyncio.wait_for(self.changed.wait(), max(0, self.deadline - monotonic()))
            except TimeoutError:
                raise ChatCapacity() from None

    def release(self):
        if self.released:
            return
        self.released = True
        self.limiter.users.remove(self.user_id)
        self.limiter.leases.pop(self.user_id, None)
        if self.active:
            self.limiter.running -= 1
        else:
            self.limiter.waiters.remove(self)
        self.limiter.wake()


class ChatLimiter:
    def __init__(self, capacity: int, timeout: float = 180):
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self.timeout = timeout
        self.running = 0
        self.users: set[int] = set()
        self.leases: dict[int, ChatLease] = {}
        self.waiters: list[ChatLease] = []

    def wake(self):
        while self.waiters and self.running < self.capacity:
            lease = self.waiters.pop(0)
            lease.active = True
            self.running += 1
            lease.changed.set()
        for lease in self.waiters:
            lease.changed.set()

    def is_generating(self, user_id, conversation_id: int | None = None) -> bool:
        """その利用者の生成（待機を含む）が進行中か（reserve から release まで）。

        生成枠は利用者単位。生成中の会話が分かっていて conversation_id と違えば False（別の会話を生成中）。
        分からない（/plan・会話の準備中）ときは True。
        """
        lease = self.leases.get(user_id)
        return lease is not None and (conversation_id is None or lease.conversation_id in (None, conversation_id))

    def reserve(self, user_id):
        if user_id in self.users:
            raise ChatBusy()
        self.users.add(user_id)
        lease = ChatLease(self, user_id)
        self.leases[user_id] = lease
        self.waiters.append(lease)
        self.wake()
        return lease

    async def acquire(self, user_id):
        lease = self.reserve(user_id)
        try:
            await lease.wait()
            return lease
        # 待ちが取り消されても枠を返すため、取り消し（CancelledError）も捕まえて再送出する
        except BaseException:
            lease.release()
            raise


def chat_capacity(settings):
    from app.usecases.backends.llm_pool import pool

    if settings.chat_max_concurrent is not None:
        return settings.chat_max_concurrent
    return 4 * max(1, sum(pool.healthy.get(u.rstrip("/"), True) for u in pool.urls(settings)))


@lru_cache(maxsize=1)
def get_chat_limiter(_capacity: int) -> ChatLimiter:
    return ChatLimiter(max(1, _capacity))


def configured_limiter(settings):
    limiter = get_chat_limiter(0)
    limiter.capacity = chat_capacity(settings)
    limiter.wake()
    return limiter


# /plan は実際に質問文を生成するときだけ枠を確保する。
plan_admission = ContextVar("plan_admission", default=None)


@asynccontextmanager
async def llm_slot():
    admission = plan_admission.get()
    if admission is not None:
        await admission()
    yield
