"""ターン内で共有する vLLM 接続先とプロセス内の負荷・死活。"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from urllib.parse import urlsplit

import httpx
from langchain_openai import ChatOpenAI
from openai import APIConnectionError, APIStatusError, AsyncOpenAI

from app.core.settings import Settings, get_settings
from app.usecases.backends.llm_profile import active_profile

logger = logging.getLogger(__name__)
# 「vLLM 疎通失敗」のログは app.routers.health の logger 名で出す（運用側のログ絞り込みを変えない）
health_logger = logging.getLogger("app.routers.health")

# vLLM の /models への疎通確認の待ち時間（秒）
PROBE_TIMEOUT_S = 3.0


async def _get_models(base_url: str, timeout: float, headers: dict[str, str] | None = None) -> httpx.Response:
    """vLLM（OpenAI互換）の /models を取る。HTTP の失敗は例外にする。"""
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.get(f"{base_url.rstrip('/')}/models", headers=headers)
        response.raise_for_status()
        return response


def rendezvous_pick(conversation_id, urls):
    """会話 ID と URL の組のハッシュが最大の URL を返す。台の増減で他の会話の割り当てが動かない。"""

    def score(url):
        return hashlib.sha256(f"{conversation_id}|{url.rstrip('/')}".encode()).digest()

    return max(urls, key=score)


class EndpointPool:
    def __init__(self):
        self.running: dict[str, int] = {}
        self.healthy: dict[str, bool] = {}

    def urls(self, settings):
        profile, primary, _ = active_profile(settings)
        extras = settings.extra_base_urls if profile == "detailed" else []
        if not extras:
            return [primary]
        return list(dict.fromkeys([primary.rstrip("/"), *extras]))

    def pick(self, settings, exclude=None, conversation_id=None):
        urls = self.urls(settings)
        available = [u for u in urls if u != exclude and self.healthy.get(u.rstrip("/"), True)]
        if not available:
            if exclude is not None:
                return None
            return urls[0]  # 全滅時も従来のエラー処理へ渡す
        least = min(available, key=lambda u: self.running.get(u, 0))
        if conversation_id is None or len(available) < 2 or not settings.vllm_affinity_enabled:
            return least
        preferred = rendezvous_pick(conversation_id, available)
        lead = self.running.get(preferred, 0) - self.running.get(least, 0)
        if lead >= settings.vllm_affinity_max_lead:
            # 寄せ先が空いている台より混んでいるときは、空いている台へ逃がす
            logger.info(
                "LLM 台の寄せを外す conversation_id=%s preferred=%s fallback=%s lead=%s",
                conversation_id,
                urlsplit(preferred).hostname,
                urlsplit(least).hostname,
                lead,
            )
            return least
        return preferred

    async def probe(self, settings):
        urls = list(
            dict.fromkeys(
                [settings.vllm_base_url, settings.vllm_fast_base_url, *settings.vllm_extra_base_urls.split(",")]
            )
        )

        async def check(url):
            url = url.strip().rstrip("/")
            if not url:
                return
            try:
                await _get_models(url, PROBE_TIMEOUT_S, {"Authorization": f"Bearer {settings.vllm_api_key}"})
                if self.healthy.get(url) is False:
                    logger.info("vLLM 疎通が復旧: %s", url)
                self.healthy[url] = True
            except Exception as exc:  # noqa: BLE001 - ヘルスチェックの失敗は非健全として記録する
                # 健全から不健全に変わったときだけ WARNING にし、継続中は DEBUG にする
                level = logging.DEBUG if self.healthy.get(url) is False else logging.WARNING
                logger.log(level, "vLLM 疎通失敗: %s (%s)", url, type(exc).__name__)
                self.healthy[url] = False

        await asyncio.gather(*(check(u) for u in urls))

    async def monitor(self, settings):
        while True:
            await self.probe(settings)
            await asyncio.sleep(15)


pool = EndpointPool()


@dataclass
class TurnEndpoint:
    settings: Settings
    url: str
    conversation_id: object = None
    calls: int = 0
    profile: tuple | None = None
    urls: tuple[str, ...] = ()
    llm_calls: list[dict] = field(default_factory=list)

    def log(self):
        logger.info("LLM conversation_id=%s host=%s", self.conversation_id, urlsplit(self.url).hostname)

    def retry(self, exc):
        eligible = isinstance(exc, (APIConnectionError, httpx.TransportError)) or (
            isinstance(exc, APIStatusError) and exc.status_code >= 500
        )
        if not eligible:
            return False
        pool.healthy[self.url] = False
        available = [u for u in self.urls if u != self.url and pool.healthy.get(u.rstrip("/"), True)]
        if not available:
            return False
        other = min(available, key=lambda u: pool.running.get(u, 0))
        pool.running[self.url] -= 1
        self.url = other
        pool.running[other] = pool.running.get(other, 0) + 1
        self.log()
        return True


current: ContextVar[TurnEndpoint | None] = ContextVar("llm_endpoint", default=None)


@contextmanager
def pick_llm_endpoint(settings=None, conversation_id=None):
    if current.get() is not None:
        yield current.get()
        return
    settings = settings or get_settings()
    url = pool.pick(settings, conversation_id=conversation_id) or settings.vllm_base_url
    turn = TurnEndpoint(settings, url, conversation_id)
    turn.profile = active_profile(settings)
    turn.urls = tuple(pool.urls(settings))
    pool.running[turn.url] = pool.running.get(turn.url, 0) + 1
    token = current.set(turn)
    turn.log()
    try:
        yield turn
    finally:
        pool.running[turn.url] -= 1
        current.reset(token)


async def probe_vllm(base_url: str, model: str, timeout: float = PROBE_TIMEOUT_S) -> dict:
    """vLLM（OpenAI互換）に疎通確認する。モデル名の一致もあわせて見る。"""
    try:
        res = await _get_models(base_url, timeout)
        served = [m.get("id") for m in res.json().get("data", [])]
    except Exception as exc:  # noqa: BLE001 - 死活確認なので理由は要約だけ返す
        health_logger.warning("vLLM 疎通失敗: %s", exc)
        return {"reachable": False, "model": model, "served_models": [], "error": type(exc).__name__}
    return {
        "reachable": True,
        "model": model,
        "served_models": served,
        "model_available": model in served,
    }


def endpoint_profile(settings):
    key, url, model = active_profile(settings)
    turn = current.get()
    return (turn.profile[0], turn.url, turn.profile[2]) if turn else (key, url, model)


def endpoint_turn(*, stream=False, settings_arg=None, conversation_arg=None, conversation_of=None):
    def decorate(fn):
        def context(args, kwargs):
            settings = kwargs.get("settings") or (args[settings_arg] if settings_arg is not None else None)
            cid = kwargs.get("conversation_id") or (args[conversation_arg] if conversation_arg is not None else None)
            if conversation_of is not None:
                cid = conversation_of(args)
            return pick_llm_endpoint(settings, cid)

        if stream:

            @wraps(fn)
            async def wrapped(*args, **kwargs):
                with context(args, kwargs):
                    iterator = fn(*args, **kwargs)
                    try:
                        async for item in iterator:
                            yield item
                    finally:
                        await iterator.aclose()
        else:

            @wraps(fn)
            async def wrapped(*args, **kwargs):
                with context(args, kwargs):
                    return await fn(*args, **kwargs)

        return wrapped

    return decorate


def build_chat_model(settings, **kwargs):
    if not settings.vllm_extra_base_urls.strip():
        # テストが langchain_openai.ChatOpenAI を差し替えるので、呼ぶ時に取り込む
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(**kwargs)
    return PooledChatOpenAI(**kwargs)


def build_endpoint_model(settings, *, purpose=None, **kwargs):
    """今のターンの接続先（base_url・api_key・model）を足して build_chat_model を呼ぶ。

    purpose は使用量の記録に付ける用途の名前。

    max_retries のように呼び出しごとに違う引数は kwargs で渡す（渡さなければライブラリの既定）。
    """
    from app.usecases.backends.llm_usage import usage_kwargs

    _, url, model = endpoint_profile(settings)
    kwargs = {**usage_kwargs(settings, purpose), **kwargs}
    return build_chat_model(settings, base_url=url, api_key=settings.vllm_api_key, model=model, **kwargs)


def _pooled_turn() -> TurnEndpoint | None:
    """接続先を振り分ける対象のターン。ターン外・追加の接続先なしなら None。"""
    turn = current.get()
    if turn is None or not turn.settings.vllm_extra_base_urls.strip():
        return None
    return turn


class PooledChatOpenAI(ChatOpenAI):
    def target(self, turn):
        client = AsyncOpenAI(
            base_url=turn.url,
            api_key=self.openai_api_key.get_secret_value(),
            timeout=self.request_timeout,
            max_retries=0,
        )
        return self.model_copy(update={"async_client": client.chat.completions, "root_async_client": client})

    async def _agenerate(self, *args, **kwargs):
        turn = _pooled_turn()
        if turn is None:
            return await super()._agenerate(*args, **kwargs)
        first = turn.calls == 0
        turn.calls += 1
        for attempt in range(2):
            target = self.target(turn)
            try:
                return await super(PooledChatOpenAI, target)._agenerate(*args, **kwargs)
            except Exception as exc:
                if attempt or not first or not turn.retry(exc):
                    raise
            finally:
                await target.root_async_client.close()
        return None

    async def _astream(self, *args, **kwargs):
        turn = _pooled_turn()
        if turn is None:
            async for chunk in super()._astream(*args, **kwargs):
                yield chunk
            return
        first = turn.calls == 0
        turn.calls += 1
        emitted = False
        for attempt in range(2):
            target = self.target(turn)
            try:
                async for chunk in super(PooledChatOpenAI, target)._astream(*args, **kwargs):
                    message = getattr(chunk, "message", None)
                    emitted = emitted or bool(
                        getattr(chunk, "text", chunk if isinstance(chunk, str) else "")
                        or getattr(message, "tool_call_chunks", None)
                        or (getattr(message, "additional_kwargs", {}) or {}).get("reasoning_content")
                    )
                    yield chunk
                return
            except Exception as exc:
                if attempt or emitted or not first or not turn.retry(exc):
                    raise
            finally:
                await target.root_async_client.close()


def build_writer_llm(settings: Settings):
    """問いを選び言う短い呼び出し。思考とストリーミングは使わない。"""
    return build_endpoint_model(
        settings,
        purpose="writer",
        temperature=settings.question_writer_temperature,
        max_tokens=200,
        timeout=settings.question_writer_timeout_s,
        streaming=False,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
