"""横断設定（core層）。環境変数 or .env で上書きする。"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# .../backend/app/core/settings.py → parents[2] = backend, parents[3] = リポジトリルート
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_DIR.parent


KNOWN_EXAMPLE_ADMIN_PASSPHRASE = "change-me-to-a-long-random-string"

# 通常の答えの照合・直しで外せる群（answer_check_skip）。前半は違反の種類、後半は決まった直し方の段
ANSWER_CHECK_GROUPS = (
    "assertion",
    "out_of_scope",
    "phone",
    "count",
    "name",
    "period",
    "relation",
    "region",
    "volcano",
    "citation",
    "number",
    "duplicate",
    "contact",
    "internal_id",
    "place_name",
)
logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    stt_url: str | None = None
    admin_names: str = "haruka"
    admin_passphrase: str | None = None

    @field_validator("admin_passphrase")
    @classmethod
    def disable_example_passphrase(cls, value: str | None) -> str | None:
        if value == KNOWN_EXAMPLE_ADMIN_PASSPHRASE:
            logger.warning("既知の例示用合言葉のため管理者ログインを無効にしました")
            return None
        return value

    model_display_names: dict[str, str] = Field(
        default_factory=lambda: {
            "cyankiwi/Qwen3.8-27B-AWQ-INT4": "Qwen3.8 27B",
            "cyankiwi/Qwen3.5-9B-AWQ-4bit": "Qwen3.5 9B",
        }
    )
    model_switcher_url: str = ""
    vllm_fast_base_url: str = "http://localhost:8000/v1"
    vllm_fast_model: str = "cyankiwi/Qwen3.5-9B-AWQ-4bit"
    model_config = SettingsConfigDict(
        env_file=(_BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    intake_questions: bool = True
    intake_voi: bool = True
    intake_agent_questions: bool = True
    intent_llm_enabled: bool = True
    question_writer: bool = True
    question_writer_timeout_s: float = 6.0
    question_writer_temperature: float = 0.7
    experience_options: bool = Field(default=True, description="体験を選ぶ段。研究の比較で切れる")

    # パス
    knowledge_dir: Path = _REPO_ROOT / "chokai_knowledge"
    cache_dir: Path = _BACKEND_DIR / ".cache"
    # RAG対象は01〜12編と15編（13・14編とREADMEは対象外）
    corpus_file_pattern: str = r"^(0[1-9]|1[0-2]|15)_.*\.md$"

    # モデル（アダプタ層の背後で差し替え可能に保つ）
    dense_model: str = "cl-nagoya/ruri-v3-310m"
    dense_query_prefix: str = "検索クエリ: "
    dense_doc_prefix: str = "検索文書: "
    sparse_model: str = "BAAI/bge-m3"
    # reranker は bge-reranker-v2-m3 から差し替え（JQaRA 1,667問で nDCG@10 0.673→0.869、568M→315M）
    reranker_model: str = "cl-nagoya/ruri-v3-reranker-310m"
    # 単機構成では cpu（GPUは LLM が使う）。検索専用サーバー時は cuda
    embed_device: str = "cpu"
    embed_batch_size: int = 32
    sparse_max_length: int = 2048
    reranker_max_length: int = 1024

    # チャンク（###単位 → 800字再分割・行境界・表保護・パンくず前置）
    chunk_target_chars: int = 800
    chunk_hard_chars: int = 1600
    chunk_overlap_lines: int = 2

    # 検索
    rrf_k: int = 60
    rerank_enabled: bool = False  # 単機構成の既定は off
    rerank_pool: int = 20
    no_hit_threshold: float = 0.85
    top_k_default: int = 5
    top_k_retry: int = 3  # 同一ターン2回目以降の既定
    top_k_max: int = 10
    # 上位 k 件にクエリの語のそろう行が無いとき、この件数までの中から1件だけ繰り上げる（0で無効）
    search_promote_pool: int = 10
    # 問い・クエリの語のうち、ナレッジのこの編数以下にしか出ない語は、その語を含む節を
    # 検索結果に1件入れる（0で無効。「喫煙」＝1編、「ニホンカモシカ」＝3編）
    search_rare_term_max_docs: int = 3
    max_queries: int = 3  # queries は1〜3本
    section_context_max_chars: int = 3000

    # grep
    grep_max_matches_default: int = 8
    grep_max_matches_limit: int = 20
    grep_context_max_chars: int = 800

    # エージェントループの予算（usecases 層が参照する）
    loop_max_tool_calls: int = 6
    # 未検索のまま事前知識で答え、それらしい出典を書く失敗への構造的対策。
    # ターン最初の LLM 呼び出しだけ tool_choice="required" にし、ツールを1回も呼ばずに
    # 本文を書き始められなくする。挨拶・範囲外の逃げ道として scope_note を用意する
    force_first_tool_call: bool = True
    tool_result_max_chars: int = 6000
    # プロンプト3.4k＋ツール定義2.1k＝5.5kトークンを常に積む。plan_day の定義（約990）・
    # プロンプトの「プラン」節（約230）・現在のプラン（約210）で固定分は 6.3〜6.5k トークンに増える。
    # 12000字（≈8.9kトークン）＋出力枠1536 だと 16384 を超えて HTTP 400 になる組み合わせがあり、
    # 46問の再生で最大 13.9k（11000字・要約なし）だったため 9500字に下げ、履歴に約1.7kトークンを残す
    turn_context_budget_chars: int = 9500
    # CONTEXT_CHAR_BUDGET でも上書きできるようにする別名
    context_char_budget: int | None = None

    # LLM（usecases 層のみが使う。crud 層は LLM を知らない）
    vllm_extra_base_urls: str = ""
    # 同じ会話のターンを同じ台へ寄せる（プレフィックスキャッシュを効かせる）
    vllm_affinity_enabled: bool = True
    # 寄せ先の進行中ターン数が最も空いている台よりこの数以上多いと、空いている台へ逃がす
    vllm_affinity_max_lead: int = 2
    vllm_base_url: str = "http://localhost:8000/v1"
    # 既定は Qwen3.8-27B（dense 27B・AWQ INT4・21GB）。旧既定の cpatonn/Qwen3-30B-A3B-Instruct-2507-AWQ-4bit は VLLM_MODEL で戻せる
    vllm_model: str = "cyankiwi/Qwen3.8-27B-AWQ-INT4"
    vllm_api_key: str = "EMPTY"  # vLLM は認証なし。OpenAI クライアントが必須にするためのダミー
    # 温度は接地優先の低温。top_p/top_k は Qwen3.8 モデルカードの非thinkingモード推奨値。
    # presence_penalty（カード推奨1.5）は言語混在の副作用が記載されているため既定0
    llm_temperature: float = 0.2
    llm_top_p: float = 0.8
    llm_top_k: int = 20
    llm_presence_penalty: float = 0.0
    # Qwen3.8 は thinking が既定で ON。chat_template_kwargs.enable_thinking=False で切る。
    # thinking を ON にすると推論トークンが llm_max_tokens を食い潰し、本文が空になる
    # （安全の質問が空応答になった）。ON にするなら llm_max_tokens も上げる
    llm_enable_thinking: bool = False
    llm_reasoning_effort: str | None = None  # thinking ON 時のみ: xhigh / medium / low
    llm_max_tokens: int = 1536
    llm_timeout_s: float = 120.0
    # 呼び出しごとのトークン数・キャッシュ命中・最初の応答までの時間を記録する（本文は残さない）
    llm_usage_log_enabled: bool = True
    # 応答トークンの猶予窓（ツール引数生成中のトークンは流さない）。
    # モデル1回の生成の先頭がこの字数に達するまでは送出を保留し、
    # その間に tool_call が現れた場合は本文を1文字も流さずに破棄する。
    stream_token_grace_chars: int = 48
    # 通常のターンの本文を流し終えてから照合し、違反があれば SSE answer_replace で差し替える
    answer_check_enabled: bool = True
    # 照合・直しで外す群（カンマ区切り。ANSWER_CHECK_GROUPS の名前。評価で部品を外して比べる用。空なら全部有効）
    answer_check_skip: str = ""
    # 答えの中の数字と単位（料金・時間・距離など）の照合（number 群）を有効にする。既定は無効
    answer_check_number: bool = False
    # 照合に落ちた本文の LLM による書き直し（1回だけ・温度0）。出力枠は回答（2〜5文・出典つき）が入る程度
    answer_rewrite_max_tokens: int = 700
    answer_rewrite_timeout_s: float = 30.0
    # プランと一緒に個別の事実を聞かれたとき、plan_day のあとに検索を1回だけ許す
    allow_search_after_plan: bool = True
    # 通常のターンの本文が「ナレッジでは確認できませんでした」等を含むとき、
    # 話題の語（言い換えの組）でコードが1回だけ裏取りし、新しい根拠があれば回答を1回だけ書き直す
    absence_recheck_enabled: bool = True
    # 通常の答えの末尾に、問いの場所・行為に合う安全上の注意（gate_rules の文。最大2件）を足す
    caveats_enabled: bool = True

    # 気象庁（clients/jma_client.py が使う）
    # False にすると取得せず「不明」として計画する（オフライン開発・評価用）
    jma_enabled: bool = True
    jma_timeout_s: float = 5.0

    # ルート検索（OSRM。clients 層が使う。ルートは表示だけで計画には使わない）
    # ホストから使う既定は compose の公開ポート 5000。compose 内の backend は OSRM_BASE_URL で osrm:5000 に向ける
    osrm_base_url: str = "http://localhost:5000"
    # 徒歩は別の OSRM サービスを使う
    osrm_foot_base_url: str = "http://localhost:5001"
    osrm_timeout_s: float = 5.0
    # False にすると問い合わせず「ルートは出せない」として扱う（OSRM を立てない開発・評価用）
    osrm_enabled: bool = True

    # 計画エンジン（catalog/activity_store.py・usecases/planning が使う）
    # 体験・場所・判定規則・二次交通・確認先の JSON の置き場所
    knowledge_data_dir: Path = _REPO_ROOT / "chokai_knowledge" / "data"

    # 永続化（PostgreSQL）
    # ホストから使う既定は compose の公開ポート 5433。compose 内の backend は DATABASE_URL で postgres:5432 に向ける
    database_url: str = "postgresql+asyncpg://chokai:chokai@localhost:5433/chokai"
    db_echo: bool = False
    # セッション Cookie の Secure 属性。HTTPS で公開するときに True（COOKIE_SECURE=true）
    cookie_secure: bool = False

    # API
    chat_max_concurrent: int | None = Field(default=None, ge=1)
    max_request_chars: int = 2000
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")

    @field_validator("answer_check_skip")
    @classmethod
    def known_answer_check_groups(cls, value: str) -> str:
        unknown = [g for g in (x.strip() for x in value.split(",")) if g and g not in ANSWER_CHECK_GROUPS]
        if unknown:
            raise ValueError(f"answer_check_skip に未知の群がある: {unknown}（使えるのは {list(ANSWER_CHECK_GROUPS)}）")
        return value

    @property
    def answer_check_skip_groups(self) -> frozenset[str]:
        """answer_check_skip（カンマ区切り）を群の集合にする。"""
        return frozenset(g for g in (x.strip() for x in self.answer_check_skip.split(",")) if g)

    @property
    def turn_budget_chars(self) -> int:
        """同一ターンのツール結果の累積上限（CONTEXT_CHAR_BUDGET で上書きできる）。"""
        return self.context_char_budget or self.turn_context_budget_chars

    @property
    def extra_base_urls(self) -> list[str]:
        """vllm_extra_base_urls（カンマ区切り）を、空白だけの要素を捨て、残りから空白と末尾の / を除いた URL の並びにする。"""
        return [x.strip().rstrip("/") for x in self.vllm_extra_base_urls.split(",") if x.strip()]

    def model_display_name(self, model: str) -> str:
        """モデル名の表示名。model_display_names に無ければモデル名のまま返す。"""
        return self.model_display_names.get(model, model)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
