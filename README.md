# chokai-agent — 鳥海国定公園 観光AIエージェント（Stage 1）

鳥海国定公園のナレッジベース（`chokai_knowledge/` 01〜12編と15編）に**接地した回答だけ**を返すチャットです。
LLM が自分で検索ツール（ハイブリッド検索 / grep）を選んで複数回呼ぶ Agentic RAG で、出典（編名・見出し）つきで答えます。
ローカル完結（vLLM + Qwen3.8-27B〈`cyankiwi/Qwen3.8-27B-AWQ-INT4`、thinking OFF〉）で、外部 API は使いません。モデルの選定経緯は `docs/05_llm.md`（§8 が Qwen3.8 への切替）。

構成は **vLLM（GPU）/ FastAPI バックエンド（CPU 埋め込み）/ React + nginx フロント** の3サービスです。

---

## Quickstart（Docker、推奨）

前提:

- NVIDIA GPU 24GB（RTX 3090 Ti で確認）、NVIDIA ドライバ + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)
- Docker Engine 24 以降（Compose v2 プラグイン込み）
- **docker を sudo なしで使えること**

```bash
# 一度だけ: docker グループに入る（入った後に再ログイン、または newgrp docker）
sudo usermod -aG docker $USER
newgrp docker

# 前提の診断（docker 権限・GPU・HF キャッシュ・ポートの空きを1つずつ確認）
make doctor

# 起動（初回は vLLM イメージ約9GB の取得あり）
make up
```

起動後:

| | URL |
|---|---|
| チャット UI | http://localhost:5173 |
| API ヘルス | http://localhost:8100/health |
| vLLM | http://localhost:8000/v1/models |

停止は `make down`、ログは `make logs`（サービス別は `make logs-vllm` / `make logs-backend`）。

補足:

- モデルの重みは**ホストの HF キャッシュ**（既定 `~/.cache/huggingface`）を共有します。再ダウンロードはしません。
  別の場所にあるときは `make up HF_CACHE_DIR=/path/to/huggingface`。
- 検索インデックスは `backend/.cache/` を再利用します。**キャッシュがあれば約10秒**、無ければ初回だけ構築に約18分かかります。
- ホスト側で vLLM や uvicorn を起動したままだと**ポート 8000 / 8100 が衝突**します（`make doctor` が検出します）。
- GPU は vLLM が専有し、埋め込み（ruri-v3-310m / bge-m3）は CPU で回します（`EMBED_DEVICE=cpu`）。

## make ターゲット

`make` だけ実行すると一覧が出ます。

| ターゲット | 内容 |
|---|---|
| `make up` | 3サービスをビルド＋起動し、ヘルシーになるまで待つ |
| `make down` | 停止・削除 |
| `make restart` | `down` → `up` |
| `make build` | backend / frontend のイメージだけビルド |
| `make ps` | コンテナの状態 |
| `make logs` / `logs-vllm` / `logs-backend` / `logs-frontend` | ログ追尾 |
| `make doctor` | 前提診断（docker 権限・nvidia-ctk・GPU コンテナ疎通・HF キャッシュ・ポート） |
| `make test` | backend pytest（fast）＋ frontend vitest（ホストの venv / node_modules で実行） |
| `make eval RUN=<名前>` | 46問 E2E 評価（ホストの `backend/.venv`、vLLM はコンテナのものを使う） |
| `make index` | ナレッジ更新後に検索インデックスを GPU で作り直す（vLLM を一時停止→数分で構築→再開。CPU だと約20分）。`FORCE=1` で強制再構築 |
| `make dev-vllm` / `dev-backend` / `dev-frontend` | Docker を使わないホスト起動（開発用） |

## 手動起動（Docker を使わない）

venv を直接叩く従来手順は **[docs/08_eval_report.md §7](docs/08_eval_report.md#7-起動手順運用の最小手順)** にあります
（`make dev-vllm` / `make dev-backend` / `make dev-frontend` はその手順をそのまま呼ぶだけです）。

## ドキュメント

| 種別 | 場所 |
|---|---|
| 設計・要件 | `docs/00_design_overview.md` 〜 `docs/06_frontend.md` |
| 検索の実測 | `docs/02R_retrieval_results.md` |
| LLM 選定 | `docs/05_llm.md` |
| 最終評価 | `docs/08_eval_report.md` |
| 獅子ヶ鼻湿原 現地案内の評価（64問） | `eval/shishigahana_qa.jsonl`・`eval/shishigahana_eval.py`・結果は `eval/results/` |
| ナレッジ本体 | `chokai_knowledge/`（整備計画と進捗は `chokai_knowledge/HANDOVER_ナレッジ整備計画.md`） |
