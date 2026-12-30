"""実行した計画の処理を、リクエストごとに観測して進捗として流す"""

import asyncio
from contextlib import aclosing, suppress
from contextvars import ContextVar
from functools import wraps

_observer = ContextVar("planning_progress", default=None)


def stage(key: str) -> None:
    observer = _observer.get()
    if observer is not None:
        observer(key)


async def with_progress(stream):
    # 観測とストリームのイベントを発生順に混ぜて流す。切断されたら取り消す
    queue = asyncio.Queue()
    seen = set()

    def observe(key):
        if key in seen:
            return
        seen.add(key)
        ident = f"planning-{len(seen)}"
        queue.put_nowait(
            {"event": "tool_start", "data": {"id": ident, "tool": "_plan_action", "label": "", "planKey": key}}
        )
        queue.put_nowait(
            {
                "event": "tool_end",
                "data": {
                    "id": ident,
                    "tool": "_plan_action",
                    "hit_count": 0,
                    "no_hit": False,
                    "docs": [],
                    "elapsed_ms": 0,
                },
            }
        )

    async def produce():
        token = _observer.set(observe)
        try:
            async with aclosing(stream):
                async for event in stream:
                    queue.put_nowait(event)
        except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001 - 例外はキューへ流して呼び出し側で扱う
            queue.put_nowait(exc)
        finally:
            _observer.reset(token)
            queue.put_nowait(None)

    task = asyncio.create_task(produce())
    try:
        while (event := await queue.get()) is not None:
            if isinstance(event, BaseException):
                raise event
            yield event
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def capture_actions(fn):
    # /chat と同じフックで /plan の処理を観測する（リクエスト内だけ）

    @wraps(fn)
    async def wrapped(*args, **kwargs):
        keys = []

        def observe(key):
            if key not in keys:
                keys.append(key)

        observe.keys = keys
        token = _observer.set(observe)
        try:
            return await fn(*args, **kwargs)
        finally:
            _observer.reset(token)

    return wrapped


def recorded_keys():
    # キーの一覧は /plan の観測関数が持つ
    observer = _observer.get()
    return getattr(observer, "keys", None)
