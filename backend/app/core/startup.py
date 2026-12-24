"""起動時初期化（core層）。インデックス構築・モデルロード・DB 移行を1プロセス1回に固定し、共有物を配る。

core 層は名目上は crud・usecases の下だが、この module は実質「組み立て役」で、catalog の
KnowledgeStore・activity_store と crud の Repos（と db.get_repos）を import して、プロセスで1つの
インスタンスを持つ（core→catalog・crud の向きはここと build_index.py に集まる）。移動はしていない。

- 検索ナレッジ: init_knowledge_store / get_knowledge_store（usecases 層のツールが使う）
- 計画データ: init_planning_data / data_freshness
- 永続化（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2・§4.4）:
  init_db で alembic 移行してから Repos を1つ作り、get_repos() で配る（テストは set_repos で差し替え）。
FastAPI の lifespan は app/main.py にある（core 層は fastapi を知らない）。
"""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

from app.catalog.activity_store import (
    DataFreshness,
    PlanningData,
    get_data_freshness,
    get_planning_data,
    log_data_freshness,
)
from app.catalog.knowledge_store import KnowledgeStore
from app.core.settings import Settings, get_settings
from app.crud.repos import Repos

logger = logging.getLogger(__name__)

_store: KnowledgeStore | None = None


def init_knowledge_store(settings: Settings | None = None,
                         force_rebuild: bool = False,
                         warmup: bool = True) -> KnowledgeStore:
    """チャンク分割とインデックス（密＋疎）を用意する。2回目以降は同じインスタンスを返す。

    キャッシュ（CACHE_DIR）があればロード、無ければ構築して保存する。
    warmup=True ならクエリ側モデルも起動時に読み込む（初回リクエストの待ちを消す）。
    """
    global _store
    settings = settings or get_settings()
    if _store is None:
        t0 = time.time()
        _store = KnowledgeStore(settings)
        logger.info("チャンク構築: %d chunks / %d sections (%.2fs)",
                    len(_store.chunks), len(_store.sections), time.time() - t0)
    t0 = time.time()
    _store.ensure_index(force_rebuild=force_rebuild)
    if warmup:
        _store.warmup()
    logger.info("インデックス準備完了 (%.2fs, device=%s, rerank=%s)",
                time.time() - t0, settings.embed_device, settings.rerank_enabled)
    return _store


def get_knowledge_store() -> KnowledgeStore:
    """初期化済みのストアを返す（未初期化ならその場で初期化する）。"""
    if _store is None:
        return init_knowledge_store()
    return _store


def is_knowledge_store_ready() -> bool:
    """初期化済みかを、初期化を起こさずに調べる（/health 用）。"""
    return _store is not None


def reset_knowledge_store() -> None:
    """テスト用。プロセス内シングルトンを破棄する。"""
    global _store
    _store = None


def init_planning_data(settings: Settings | None = None) -> PlanningData:
    """計画エンジンのデータを読み込み・検査する（DataIntegrityError なら起動を止める）。"""
    data = get_planning_data(settings)
    logger.info("計画データ: 体験 %d件（場所の無い体験 %d件は候補外）・規則 %d件",
                len(data.activities), len(data.skipped), len(data.rules))
    log_data_freshness(data)  # 切れた・60日以内に切れるデータを警告（/health の data と同じ判定）
    return data


def data_freshness() -> DataFreshness:
    """/health の data。日付ごとに1回だけ計算する（catalog 層のキャッシュ）。"""
    return get_data_freshness()


# --- 永続化（設計書 §4.4：backend の起動時に alembic upgrade head） ---

_ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"
_repos: Repos | None = None


def upgrade_head(database_url: str) -> None:
    """alembic upgrade head を流す（同期。失敗は例外のまま）。"""
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(_ALEMBIC_INI))
    cfg.attributes["database_url"] = database_url
    cfg.attributes["configure_logging"] = False  # アプリのログ設定を上書きしない
    command.upgrade(cfg, "head")


async def init_db(settings: Settings | None = None) -> None:
    """DB を最新の表に移行し、プロセスで1つの Repos（PostgreSQL）を作る。移行の失敗は起動を止める。"""
    global _repos
    from app.crud.db import get_repos as make_pg_repos

    settings = settings or get_settings()
    t0 = time.time()
    # alembic の command は同期で、env.py が自前のイベントループを回すので別スレッドで流す
    await asyncio.to_thread(upgrade_head, settings.database_url)
    logger.info("DB 移行: alembic upgrade head 完了 (%.2fs)", time.time() - t0)
    _repos = make_pg_repos(settings)


def get_repos() -> Repos:
    """起動時（init_db）に作った Repos を返す。テストでは set_repos(MemoryRepos()) で差し替える。"""
    if _repos is None:
        raise RuntimeError("Repos が未初期化（init_db か set_repos を先に呼ぶ）")
    return _repos


def set_repos(repos: Repos | None) -> None:
    """テスト用。Repos を差し替える（None で未初期化に戻す）。"""
    global _repos
    _repos = repos
