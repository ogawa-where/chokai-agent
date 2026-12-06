"""FastAPI アプリ本体（04編 §1）。起動時にインデックスをロードし、/health・/chat・/plan・/auth・/conversations・/plans/saved を公開する。"""
from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.errors import DB_ERRORS, DB_UNAVAILABLE
from app.core.settings import get_settings
from app.core.startup import get_repos, init_db, init_knowledge_store, init_planning_data
from app.routers import (
    accounts,
    admin,
    areas,
    chat,
    conversations,
    events,
    health,
    knowledge,
    model,
    plan,
    route,
    saved_plans,
    stt,
)
from app.usecases.accounts import initialize_admins
from app.usecases.llm_pool import pool
from app.usecases.llm_profile import state

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if not settings.cookie_secure:
        logger.warning("COOKIE_SECURE が false（開発用）。本番・実験では COOKIE_SECURE=true と HTTPS にすること")
    # DB の移行（alembic upgrade head）と Repos の用意。失敗したら起動しない（設計書 §4.4）
    await init_db(settings)
    await initialize_admins(get_repos())
    await state.initialize(get_repos())
    init_knowledge_store()
    # 計画データの読み込みと検査（定型文・座標の欠けがあれば起動しない：21編 §4.1）
    init_planning_data()

    if settings.vllm_extra_base_urls.strip():
        await pool.probe(settings)
        monitor = asyncio.create_task(pool.monitor(settings))
    else:
        monitor = None
    try:
        yield
    finally:
        if monitor is not None:
            monitor.cancel()
            with suppress(asyncio.CancelledError):
                await monitor


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """拒否した非有限値をエラー本文へ再掲するときも、JSON の 422 を保つ。"""
    def safe(value: Any) -> Any:
        if isinstance(value, float) and not math.isfinite(value):
            return str(value)
        if isinstance(value, dict):
            return {key: safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [safe(item) for item in value]
        return value
    return JSONResponse(status_code=422, content={"detail": safe(jsonable_encoder(exc.errors()))})


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="鳥海国定公園 観光AIエージェント",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    async def db_unavailable_handler(request: Request, exc: Exception) -> JSONResponse:
        """どの経路でも保存先の停止は 503 で同じ文面にする（§4.4）。"""
        logger.error("保存先の停止: %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse(status_code=503, content={"detail": DB_UNAVAILABLE})

    for exc_type in DB_ERRORS:  # ハンドラの引きは例外の型ごと（タプルは 1 つのキーにならない）
        app.add_exception_handler(exc_type, db_unavailable_handler)

    app.include_router(areas.router)
    app.include_router(knowledge.router)
    app.include_router(stt.router)
    app.include_router(model.router)
    app.include_router(admin.router)
    app.include_router(events.router)
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(plan.router)
    app.include_router(accounts.router)
    app.include_router(conversations.router)
    app.include_router(saved_plans.router)
    app.include_router(saved_plans.alias_router)
    app.include_router(route.router)
    return app


app = create_app()
