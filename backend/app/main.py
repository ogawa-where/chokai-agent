"""FastAPI アプリ本体（04編 §1）。起動時にインデックスをロードし、/health・/chat・/plan・/auth・/conversations を公開する。"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.settings import get_settings
from app.core.startup import init_db, init_knowledge_store, init_planning_data
from app.routers import accounts, chat, conversations, health, plan

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if not settings.cookie_secure:
        logger.warning("COOKIE_SECURE が false（開発用）。本番・実験では COOKIE_SECURE=true と HTTPS にすること")
    # DB の移行（alembic upgrade head）と Repos の用意。失敗したら起動しない（設計書 §4.4）
    await init_db(settings)
    init_knowledge_store()
    # 計画データの読み込みと検査（定型文・座標の欠けがあれば起動しない：21編 §4.1）
    init_planning_data()
    yield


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
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(plan.router)
    app.include_router(accounts.router)
    app.include_router(conversations.router)
    return app


app = create_app()
