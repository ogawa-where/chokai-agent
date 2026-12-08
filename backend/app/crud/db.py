"""PostgreSQL への接続（crud層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

非同期エンジン（asyncpg）とセッションの工場を作り、PgRepos を返す。プロセスで1回だけ呼ぶ
（app.core.startup.init_db）。
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.core.settings import Settings
from app.crud.repos import Repos
from app.crud.repos_pg import PgRepos


def make_engine(url: str, echo: bool = False) -> AsyncEngine:
    # pool_pre_ping: postgres の再起動で切れた接続を使わない
    # hide_parameters: SQL エラーの文字列（ログに出る）に、束縛した値（発話の本文・payload）を入れない
    return create_async_engine(url, echo=echo, pool_pre_ping=True, hide_parameters=True)


def get_repos(settings: Settings) -> Repos:
    engine = make_engine(settings.database_url, echo=settings.db_echo)
    return PgRepos(async_sessionmaker(engine, expire_on_commit=False))
