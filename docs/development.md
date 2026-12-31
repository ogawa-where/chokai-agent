# 開発者向けの手引き

開発・起動・運用の手順です。パスはリポジトリのルートからの表記です。システムの紹介は [README](../README.md) にあります。

LLM は vLLM でローカルに動かします。外に出る通信は、気象庁の予報・警報の取得と、画面が読む地図の背景（OpenFreeMap。読めないときは国土地理院）・Web フォント（Google Fonts）だけです。

## 構成

`make up` で起動する compose のサービスは次のとおりです（`compose.yaml`）。

| サービス | 役割 | ポート（ホスト側） |
|---|---|---|
| `vllm` | LLM（Qwen3.8-27B AWQ）。GPU を専有 | 127.0.0.1:8000 |
| `vllm-fast` | 軽い LLM（Qwen3.5-9B）。profile `fast`、通常は起動しない | 8000（`vllm` と同じ。同時には動かさない） |
| `model-switcher` | `vllm` と `vllm-fast` の切り替え。ポート公開なし | なし |
| `postgres` | 会話・プラン・操作の記録・嗜好の保存 | 127.0.0.1:5433 |
| `stt` | 音声入力の文字起こし（CPU） | なし |
| `backend` | FastAPI。検索、計画エンジン、API | 127.0.0.1:8100 |
| `osrm` / `osrm-foot` | 車・徒歩の道順 | 127.0.0.1:5000 / 5001 |
| `frontend` | React をビルドして nginx で配る。API も中継する | 5173（HTTP）、5443（HTTPS、証明書があるときだけ） |

ディレクトリ：

| パス | 内容 |
|---|---|
| `backend/` | FastAPI のアプリ（`app/`）、テスト（`tests/`）、DB の移行（`alembic/`） |
| `frontend/` | React + Vite の画面（`src/app/`）、nginx の設定 |
| `chokai_knowledge/` | ナレッジ本文（01〜15編）と構造化データ（`data/`）、検証ツール（`tools/`） |
| `eval/` | 評価の問題集と実行スクリプト |
| `deploy/` | 公開用の nginx 設定、更新スクリプト、2台目の AI サーバの設定 |
| `stt/` | 音声入力のサービス |
| `model-switcher/` | モデル切り替えのサービス |
| `scripts/` | 体験データの検査、OSM の抽出、画像の生成、開発用証明書の作成 |
| `docs/` | 設計・API・運用の文書 |
| `data/` | 実行時に作るデータ（`osrm/`、`certs/`）。git には入れない |

## 前提

- NVIDIA GPU（VRAM 24GB。RTX 3090 Ti で確認）、NVIDIA ドライバ、NVIDIA Container Toolkit
- Docker Engine と Compose v2。docker を sudo なしで使えること
  （`sudo usermod -aG docker $USER` のあと再ログイン、または `newgrp docker`）
- テストをホストで回すなら、uv（Python 3.12）と Node.js

## 起動

モデルの重みはホストの HF キャッシュ（既定 `~/.cache/huggingface`、別の場所なら `make up HF_CACHE_DIR=...`）を共有します。
backend と `stt` はキャッシュをオフラインで読むので、先に取得してください。

```bash
huggingface-cli download cyankiwi/Qwen3.8-27B-AWQ-INT4    # LLM
huggingface-cli download cl-nagoya/ruri-v3-310m           # 埋め込み
huggingface-cli download BAAI/bge-m3                      # 埋め込み
huggingface-cli download Systran/faster-whisper-medium    # 音声入力
```

```bash
make doctor         # docker 権限、GPU、モデルの取得、ポートの空きなどを診断する
make osrm-build     # 道路網の取得と前処理（初回だけ。数分）
make up             # ビルドして起動し、ヘルシーになるまで待つ
```

| | URL |
|---|---|
| 画面 | http://localhost:5173 |
| API ヘルス | http://localhost:8100/health |
| vLLM | http://localhost:8000/v1/models |

停止は `make down`、ログは `make logs`（`make logs-vllm`、`make logs-backend`、`make logs-frontend`）です。

はまりどころ：

- ホストで vLLM や uvicorn を動かしたままだと 8000・8100・5173 が衝突します（`make doctor` が見つけます）。
- `make osrm-build` より先に `make up` すると `osrm` が再起動を繰り返し、`make up` が失敗します。
- `backend/.cache/`（検索インデックス）が無いと、初回の起動に約 18 分かかります。あれば約 10 秒です。
- スマホの音声入力と現在地は HTTPS が要ります。LAN で試すには `make cert`（[operations.md](operations.md)）。

## 開発

ホストで backend と frontend を動かし、vLLM と postgres は compose のものを使うのが手軽です。

```bash
(cd backend && uv sync)                    # backend/.venv を作る
(cd frontend && npm ci)
docker compose up -d vllm postgres
make dev-backend                           # http://localhost:8100（--reload）
make dev-frontend                          # http://localhost:5173（API は 8100 へ中継）
```

### 依存の更新

依存は `backend/pyproject.toml` を直し、`(cd backend && uv lock)` で `uv.lock` を更新してコミットします。本番のイメージは `uv.lock` の版のまま CPU 版 torch で入れる作りなので、反映は `./deploy/update.sh backend`（イメージの作り直し）です。`uv.lock` を変えた回だけ、依存の層が作り直されて時間がかかります。

### 手動起動（vLLM を含まない backend と frontend）

GPU を使わずに画面と API だけ確かめるときは、postgres だけを compose で起こし、backend と frontend を venv と npm で直接起動します（`make dev-backend`・`make dev-frontend` はこの 2 行を包んだものです）。

```bash
docker compose up -d postgres                                       # 127.0.0.1:5433
cd backend && .venv/bin/uvicorn app.main:app --port 8100 --reload   # DB の移行は起動時に流れる
cd frontend && npm run dev                                          # API は 8100 へ中継
```

backend の接続先の既定は `postgresql+asyncpg://chokai:chokai@localhost:5433/chokai`、vLLM は `http://localhost:8000/v1` です（`backend/app/core/settings.py`。`backend/.env` か環境変数 `DATABASE_URL`・`VLLM_BASE_URL` で変えられます）。vLLM を起動していない間は、LLM を使う応答（チャットの生成）は失敗しますが、ログイン・会話の一覧・プランの履歴などは動きます。検索インデックス（`backend/.cache/`）が無いと初回の起動に時間がかかります。

テスト：

```bash
make test                                                   # backend と frontend の両方
cd backend && HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/pytest -q -n auto -m 'not slow and not db'   # backend だけ（並列。1 本だけ流すときは -n を付けない）
cd frontend && npm run typecheck && npm test                # frontend だけ
make check                                                  # 静的検査（ruff・typecheck・lint。テストは回さない）
make check-db                                               # PostgreSQL の統合テスト（pytest -m db）を使い捨ての postgres:16 で流す（docker が要る。pull しない）
```

型検査は `cd backend && uvx basedpyright --pythonpath .venv/bin/python`（既存の違反は `backend/.basedpyright/baseline.json` に記録済みで、新しい違反だけが出ます）。

CI は DB を使わないテストを 4 つに分けて並列で流し（`pytest-split`。分け方は `backend/.test_durations` の所要時間による）、db のテストは別のジョブで流します。テストを大きく足したり重くしたりしたら `make test-durations` でこのファイルを作り直します。

`REQUIRE_DB=1` を指定すると、DB テストの `DATABASE_URL_TEST` 未設定・接続失敗を skip ではなく失敗にします。

backend の `slow` はモデルのロードを伴うテスト、`db` は PostgreSQL を使うテスト（`DATABASE_URL_TEST` が無ければ skip）です（`backend/pyproject.toml`）。

テストは `backend/tests/` に分野ごとのフォルダーで置いています（テストの名前は `test_<主題>.py`）。

| フォルダー | 入っているもの |
|---|---|
| `api/` | HTTP の入口（routers）、OpenAPI の宣言、エラーの形、認証・管理者、SSE の形、保存したプランの API |
| `chat/` | 1 回の会話ターンの制御、意図の振り分け、雑談・質問の扱い、会話の記憶、チャットのツール |
| `planning/intake/` | 計画の聞き取り（自由文の読み取り・質問・値と体験の選び方・好みの反映） |
| `planning/edit/` | 出したプランの編集（入れる・外す・差し替え・条件変更・やり直し） |
| `planning/engine/` | 計画エンジン本体（日付・時刻・行き先・出発地・天気・不変条件・英語表示） |
| `answers/` | 答えの組み立て、事実の照合、注意書き、カード、ターンの検査 |
| `knowledge/` | 知識データの検査、検索・索引、データ辞書、表示名・翻訳辞書 |
| `db/` | リポジトリの契約（メモリ版・PostgreSQL 版）、移行、同時更新、エクスポート |
| `infra/` | LLM の同時実行、気象庁クライアント、設定の読み取り |
| `architecture/` | 層の規則、プロンプトの予算、出力のスナップショット（`snapshot_cases.py`） |
| `evalsets/` | `eval/` の評価セット・ランナーが壊れていないことの確認 |
| `support/` | 複数のフォルダーから使う補助（基準の日時 `clock.py`、計画エンジンの入力と作り物の天気 `planning_fakes.py`、チャット LLM の代役 `chat_fakes.py`、会話 API の fixture `conversation_api.py` など。中身で名づけている） |
| `fixtures/`・`snapshots/` | テストが読むデータ（JSON） |

共通の fixture は `backend/tests/conftest.py` にあります。補助は `from tests.support.planning_fakes import …` のように、`tests.` から始まる絶対 import で読み込みます。テストが別のテストを import することはなく、1 つのフォルダーだけが使う補助は、そのフォルダーの中の `test_` で始まらないモジュール（例: `planning/intake_talk.py`・`chat/offer_turns.py`）に置きます。同じ値の基準日時（`NOW`・`DAY` など）は `tests/support/clock.py` から読み込みます。

`planning/edit/test_plan_edit_*.py` のうち、`unreadable_ops`・`facility_requests`・`time_changes`・`options_and_lunch`・`run_edit_buttons` は、編集の分岐ごとに「いまの出力を期待値にした」特性化テストです（意図した仕様の確認ではなく、出力が変わったことの検知が目的）。入力の組み立ては `planning/edit_branch_harness.py` にあります。

ナレッジ（`chokai_knowledge/`）を変えたとき：

```bash
make validate       # 構造化データをスキーマと参照で検証する
make index          # 検索インデックスを GPU で作り直す（vLLM を一時停止。数分）
```

ブランチ：作業は `develop` に積み、リリースは `develop` から `main` へ PR を出します。

## make ターゲット

全部は `make` で出ます。`PROD=1` を付けると公開用の上書き（`compose.prod.yaml`）を重ねます。

| ターゲット | 内容 |
|---|---|
| `make doctor` | 前提の診断（`PROD=1` で公開用の確認も） |
| `make up` / `make down` / `make restart` | 起動・停止・再起動 |
| `make logs` / `make ps` | ログの追尾、コンテナの状態 |
| `make osrm-build` | 道路網の前処理（`PROFILE=car\|foot\|all`、`FORCE=1`） |
| `make test` | backend と frontend のテスト |
| `make validate` / `make index` | ナレッジの検証、検索インデックスの再構築 |
| `make eval RUN=<名前>` | E2E 評価 |
| `make db-shell` | postgres に psql で入る |
| `make db-backup` / `make db-restore FILE=` | バックアップ、復元 |
| `make export-experiment` | 実験の記録を CSV に書き出す |

## 設定

`.env.example` を `.env` にコピーして使います（`.env` はコミットしません）。compose が読みます。

| 変数 | 内容 |
|---|---|
| `ADMIN_NAMES` | 管理者にする呼び名（カンマ区切り。既定は `backend/app/core/settings.py`） |
| `ADMIN_PASSPHRASE` | 管理者のパスワード。空または旧例示値なら管理画面は無効。使うなら自分で長い値を入れる |
| `HF_CACHE_DIR` | HF キャッシュの場所（既定 `~/.cache/huggingface`） |
| `VLLM_EXTRA_BASE_URLS` | 2台目以降の vLLM（カンマ区切り。空なら1台） |
| `STT_MODEL` | 音声入力のモデル（既定 `Systran/faster-whisper-medium`） |

そのほかの backend の設定は `compose.yaml` の `backend.environment` と `backend/app/core/settings.py` にあります。
公開時は `compose.prod.yaml`（`make up PROD=1`）が `COOKIE_SECURE=true` を設定します。

## 評価

| 評価 | 場所 |
|---|---|
| 質問応答の E2E 評価（`make eval RUN=<名前>`） | `eval/e2e_runner.py`、結果は `eval/e2e_results/` |
| 獅子ヶ鼻湿原の問題集 | `eval/README.md`、`eval/shishigahana_qa.jsonl` |
| プラン提案（条件の取り出し・判定規則・データ監査） | `eval/stage2/README.md` |
| 対話の台本 | `eval/dialogue/README.md` |
| LLM の使用量（入力・キャッシュ命中・TTFT）の再生 | `eval/usage_replay.py`、使い方は [llm.md](llm.md) §4.4 |
| 安全の不変条件 | `backend/tests/planning/engine/test_planning_invariants.py`（`pytest -m slow`） |

測定の方法と数字は [evaluation.md](evaluation.md) にあります。

### 部品を外す・繰り返す・比べる

`e2e_runner.py` と `shishigahana_eval.py` に共通の引数があります（LLM が要るのは流すときだけ）。

| 引数 | 内容 |
|---|---|
| `--qa-set <jsonl>` | 質問集を選ぶ（複数回指定できる） |
| `--repeat N` | 同じ質問をN回流す。質問ごとの合格率と、全体の安定度（N回とも同じ判定だった質問の割合）を `summary.json` に出す |
| `--set KEY=VALUE` | backend の設定を上書きする（例 `--set answer_check_skip=phone,citation`）。使った設定は結果の `summary.json` と `metrics.json` に残る |

`answer_check_skip` は通常の答えの照合・直しで外す群（カンマ区切り）です。違反の種類は `assertion`・`out_of_scope`・`phone`・`count`・`name`・`period`・`relation`・`region`・`volcano`・`citation`・`number`、決まった直し方の段は `duplicate`・`contact`・`internal_id`・`place_name` です。既定は空（全部有効）。外した群の違反と、外した直し方が何件あったかは、`summary.json` の `answer_check` に数が出ます。計画エンジンの安全の検査は外せません。`number`（数字と単位の照合）だけは既定が無効で、`--set answer_check_number=true` で有効にします。

```
python eval/compare_runs.py eval/e2e_results/<基準> eval/e2e_results/<新>   # 良くなった・悪くなった質問
```

`summary.json` が無い古い結果も、`transcripts.jsonl` から作って比べます。

### 照合（検査器）の成績表

```
python eval/checker_export.py eval/e2e_results/<run> -o labels.jsonl   # 人が正誤を付ける一覧（.csv も可）
python eval/checker_score.py labels.jsonl                              # 誤検出率・見逃し率
```

一覧には、照合が落とした・直した文（`flagged`）と、通した文の無作為の標本（`passed`。既定 100 件）が、ツール結果の該当部分つきで入ります。人が `label` に、`flagged` なら `correct`（妥当）か `wrong`（正しい文を落とした）、`passed` なら `ok` か `missed`（根拠が無いのに通した）を入れます。照合の記録は評価の実行時だけ `transcripts.jsonl` の `check_trace` に残り、本番の記録には何も足しません。

## 配備と運用

| 文書 | 内容 |
|---|---|
| `deploy/README.md` | 研究室の入口の後ろで公開する手順と、公開後の更新（`deploy/update.sh`） |
| `deploy/qilin/README.md` | 2台目の AI サーバの設定 |
| [field-runbook.md](field-runbook.md) | 実地実験の当日の手順書（前日、受付、トラブル、終了） |
| [operations.md](operations.md) | 音声入力と HTTPS、OSRM の詳細、管理画面とモデルの切り替え、nginx の見本、バックアップ、記録の書き出し、DB の確認 |
| [migrations.md](migrations.md) | 研究データを残す DB 移行の運用規則 |

## ドキュメント

| 場所 | 内容 |
|---|---|
| [README.md](README.md) | 文書の目次 |
| [architecture.md](architecture.md) | 全体の構成、1 ターンの流れ、検索の内部 |
| [api.md](api.md) | HTTP API、SSE イベント、エラーの形 |
| [llm.md](llm.md) | LLM の構成、vLLM の起動、プロンプトとトークンの予算 |
| [frontend.md](frontend.md) | フロントエンドの構成、画面、状態、SSE の受け方 |
| [evaluation.md](evaluation.md) | 評価の方法と測定した数字 |
| [engineering.md](engineering.md) | 実装の工夫、構成、限界の概説 |
| [data-dictionary.md](data-dictionary.md) | 研究記録のデータ辞書（表・JSONB・イベント・書き出し） |
| [design/](design/) | 実地実験（`field-experiment-design.md`）とモデル切り替え（`model-switch-design.md`）の設計書 |
| [../eval/README.md](../eval/README.md) | 評価の問題集と実行 |
| [../deploy/README.md](../deploy/README.md) | 公開の手順と更新 |
| [../chokai_knowledge/README.md](../chokai_knowledge/README.md) | ナレッジの構成 |

## データの出典

場所検索のデータ（`chokai_knowledge/data/places_osm.json`）は [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) によるもので、[ODbL](https://opendatacommons.org/licenses/odbl/1-0/) に従います。鳥海国定公園周辺の抽出手順は `scripts/extract_osm_places.py`、検索用の別名は `chokai_knowledge/data/place_aliases.json` を参照してください。
