"""FastAPI アプリ本体。起動時にインデックスをロードし、/health・/chat・/plan・/auth・/conversations・/plans/saved を公開する。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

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
from app.routers._errors import install_error_handlers
from app.usecases.accounts.accounts import initialize_admins
from app.usecases.backends.llm_pool import pool
from app.usecases.backends.llm_profile import state

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if not settings.cookie_secure:
        logger.warning("COOKIE_SECURE が false（開発用）。本番・実験では COOKIE_SECURE=true と HTTPS にすること")
    # DB の移行（alembic upgrade head）と Repos の用意。失敗したら起動しない
    await init_db(settings)
    await initialize_admins(get_repos())
    await state.initialize(get_repos())
    init_knowledge_store()
    # 計画データの読み込みと検査（定型文・座標の欠けがあれば起動しない）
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


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="鳥海国定公園 観光AIエージェント",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=[
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "OPTIONS",
        ],  # 使うメソッドが全部入っているかは tests/api/test_cors.py が見る
        allow_headers=["*"],
    )

    install_error_handlers(app)

    routers = (
        areas.router,
        knowledge.router,
        stt.router,
        model.router,
        admin.router,
        events.router,
        health.router,
        chat.router,
        plan.router,
        accounts.router,
        conversations.router,
        saved_plans.router,
        saved_plans.alias_router,
        route.router,
    )
    for router in routers:  # 先に入れたルートが優先される（順序を変えない）
        app.include_router(router)
    return app


app = create_app()
