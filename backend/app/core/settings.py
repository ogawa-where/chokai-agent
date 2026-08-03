"""横断設定（core層）。環境変数 or .env で上書きする。

既定値の根拠は docs/03_tools_and_eval.md（§1.2 VRAM予算・§2 ツール仕様・§3 ループ契約）
および docs/02R_retrieval_results.md §1（採用構成）。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# .../backend/app/core/settings.py → parents[2] = backend, parents[3] = リポジトリルート
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- パス ---
    knowledge_dir: Path = _REPO_ROOT / "chokai_knowledge"
    cache_dir: Path = _BACKEND_DIR / ".cache"
    # RAG対象は01〜12編のみ（要件D3。13・14編とREADMEは対象外）
    corpus_file_pattern: str = r"^(0[1-9]|1[0-2])_.*\.md$"

    # --- モデル（02R §1 の採用構成。アダプタ層の背後で差し替え可能に保つ） ---
    dense_model: str = "cl-nagoya/ruri-v3-310m"
    dense_query_prefix: str = "検索クエリ: "
    dense_doc_prefix: str = "検索文書: "
    sparse_model: str = "BAAI/bge-m3"
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    # 単機構成では cpu（GPUは LLM が使う。03編 §1.2）。検索専用サーバー時は cuda
    embed_device: str = "cpu"
    embed_batch_size: int = 32
    sparse_max_length: int = 2048
    reranker_max_length: int = 1024

    # --- チャンク（02R §1: C4 = ###単位 → 800字再分割・行境界・表保護・パンくず前置） ---
    chunk_target_chars: int = 800
    chunk_hard_chars: int = 1600
    chunk_overlap_lines: int = 2

    # --- 検索（03編 §2.1） ---
    rrf_k: int = 60
    rerank_enabled: bool = False  # R2: 単機構成の既定は off
    rerank_pool: int = 20
    no_hit_threshold: float = 0.85  # R3
    top_k_default: int = 5  # R1
    top_k_retry: int = 3  # 03編 §3: 同一ターン2回目以降の既定
    top_k_max: int = 10
    max_queries: int = 3  # 03編 §2.1: queries は1〜3本
    section_context_max_chars: int = 3000

    # --- grep（03編 §2.2） ---
    grep_max_matches_default: int = 8
    grep_max_matches_limit: int = 20
    grep_context_max_chars: int = 800

    # --- エージェントループの予算（03編 §3。usecases 層が参照する） ---
    loop_max_tool_calls: int = 6
    tool_result_max_chars: int = 6000
    turn_context_budget_chars: int = 12000


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
