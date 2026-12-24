# 鳥海国定公園 観光AIエージェント（Stage 1）
# `make` でターゲット一覧、`make up` で 全サービスを一括起動する。

SHELL := /bin/bash
.DEFAULT_GOAL := help

# PROD=1 で公開用の上書き（compose.prod.yaml）を重ねる。make up PROD=1 など（設計書 2026-10-18 配備 §4）
PROD ?=
COMPOSE_FILES := -f compose.yaml $(if $(PROD),-f compose.prod.yaml,)
COMPOSE := docker compose $(COMPOSE_FILES)
# up --wait の上限（秒）。インデックスキャッシュが無い初回は構築に約18分かかる
WAIT_TIMEOUT ?= 1200
# ホストの HF キャッシュ（vLLM のモデル・ruri・bge を再ダウンロードしないため）
HF_CACHE_DIR ?= $(HOME)/.cache/huggingface
export HF_CACHE_DIR
# バインドマウントしたキャッシュに root 所有のファイルを作らないよう uid/gid を渡す
export DOCKER_UID := $(shell id -u)
export DOCKER_GID := $(shell id -g)

# ルート検索（OSRM。計画5）。前処理済みのグラフは data/osrm/（.gitignore 済み）に置き、compose がバインドする
OSRM_IMAGE := ghcr.io/project-osrm/osrm-backend:v5.27.1
OSRM_DIR := data/osrm
OSRM_FOOT_DIR := $(OSRM_DIR)/foot
OSRM_PBF_URL := https://download.geofabrik.de/asia/japan/tohoku-latest.osm.pbf
OSRM_RUN := docker run --rm --user $(DOCKER_UID):$(DOCKER_GID) -v $(CURDIR)/$(OSRM_DIR):/data $(OSRM_IMAGE)
# docker の一時ネットワークから compose のサービス名で叩く（ホストから公開ポートに届かない環境があるため）
CURL_IMAGE := curlimages/curl:8.10.1

VLLM_MODEL := cyankiwi/Qwen3.8-27B-AWQ-INT4
HF_MODELS := models--cyankiwi--Qwen3.8-27B-AWQ-INT4 \
             models--cl-nagoya--ruri-v3-310m \
             models--BAAI--bge-m3

.PHONY: help up down restart ps logs logs-vllm logs-backend logs-frontend build \
        doctor test test-backend test-frontend check check-db validate eval index \
        dev-vllm dev-backend dev-frontend db-shell osrm-build export-experiment

help: ## ターゲット一覧を表示する
	@echo "鳥海国定公園 観光AIエージェント — make ターゲット"
	@echo ""
	@grep -hE '^[a-zA-Z0-9_.-]+:.*## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN{FS=":.*## "}{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "  例: make up / make logs-backend / make eval RUN=v8"
	@echo "  PROD=1 を付けると公開用の上書き（compose.prod.yaml）を重ねる（例: make up PROD=1）"
	@echo "  手動起動（venv 直叩き）は docs/08_eval_report.md §7"

# --- Docker 一括起動 -------------------------------------------------------

up: ## 全サービスを起動（ビルド込み・ヘルシーになるまで待つ）
	@echo "==> ビルドと起動（初回は vLLM イメージ約9GB の取得あり）"
	$(COMPOSE) up -d --build --wait --wait-timeout $(WAIT_TIMEOUT) \
		|| { echo ""; echo "!! 起動に失敗した。make ps / make logs で状態を確認する"; \
		     echo "   docker が使えない場合は make doctor"; exit 1; }
	@echo ""
	@echo "起動完了"
	@echo "  UI       http://localhost:5173"
	@echo "  HTTPS    https://localhost:5443（make cert 後に frontend を再作成）"
	@echo "  API      http://localhost:8100/health"
	@echo "  vLLM     http://localhost:8000/v1/models"
	@echo "  停止は make down、ログは make logs"

down: ## 全サービスを停止・削除する
	$(COMPOSE) down

restart: ## 再起動する（down → up）
	$(MAKE) down
	$(MAKE) up

build: ## backend / frontend / stt のイメージだけビルドする
	$(COMPOSE) build backend frontend stt

ps: ## コンテナの状態を表示する
	$(COMPOSE) ps

logs: ## 全サービスのログを追う
	$(COMPOSE) logs -f --tail=100

logs-vllm: ## vLLM のログを追う
	$(COMPOSE) logs -f --tail=100 vllm

logs-backend: ## バックエンドのログを追う
	$(COMPOSE) logs -f --tail=100 backend

logs-frontend: ## フロントエンド（nginx）のログを追う
	$(COMPOSE) logs -f --tail=100 frontend

# --- 前提診断 --------------------------------------------------------------

doctor: ## 起動に必要な前提を1つずつ診断する
	@echo "==> 前提診断"
	@printf '  %-52s ' "docker コマンド"; \
		if command -v docker >/dev/null 2>&1; then echo "OK  ($$(docker --version | cut -d, -f1))"; else echo "NG  docker が無い"; fi
	@printf '  %-52s ' "docker デーモンへの権限"; \
		if docker info >/dev/null 2>&1; then echo "OK"; \
		else echo "NG  sudo usermod -aG docker $$USER の後に再ログイン（または newgrp docker）"; fi
	@printf '  %-52s ' "docker compose v2 以降"; \
		if docker compose version >/dev/null 2>&1; then echo "OK  ($$(docker compose version --short 2>/dev/null))"; else echo "NG  compose プラグインが無い"; fi
	@printf '  %-52s ' "nvidia-ctk (NVIDIA Container Toolkit)"; \
		if command -v nvidia-ctk >/dev/null 2>&1; then echo "OK  ($$(nvidia-ctk --version 2>/dev/null | head -1))"; else echo "NG  未インストール"; fi
	@printf '  %-52s ' "nvidia-smi (ホスト GPU)"; \
		if command -v nvidia-smi >/dev/null 2>&1; then echo "OK  ($$(nvidia-smi --query-gpu=name,driver_version --format=csv,noheader | head -1))"; else echo "NG  ドライバが見えない"; fi
	@printf '  %-52s ' "GPU コンテナ疎通 (docker run --gpus all)"; \
		if ! docker info >/dev/null 2>&1; then echo "SKIP  docker デーモンに接続できない"; \
		elif docker run --rm --gpus all ubuntu:24.04 nvidia-smi -L >/dev/null 2>&1; then echo "OK"; \
		else echo "NG  docker run --rm --gpus all ubuntu:24.04 nvidia-smi を手で確認する"; fi
	@printf '  %-52s ' "HF キャッシュ $(HF_CACHE_DIR)"; \
		if [ -d "$(HF_CACHE_DIR)/hub" ]; then echo "OK"; else echo "NG  ディレクトリが無い（HF_CACHE_DIR= で指定できる）"; fi
	@for m in $(HF_MODELS); do \
		printf '  %-52s ' "  $$m"; \
		if [ -d "$(HF_CACHE_DIR)/hub/$$m" ]; then echo "OK"; else echo "NG  未取得"; fi; \
	done
	@printf '  %-52s ' "インデックスキャッシュ backend/.cache"; \
		if ls backend/.cache/dense_*.npz >/dev/null 2>&1 && ls backend/.cache/sparse_*.pkl >/dev/null 2>&1; \
		then echo "OK  (初回起動も約10秒)"; else echo "WARN 未構築（初回起動時に約18分かけて構築する）"; fi
	@for p in 8000 8100 5173; do \
		printf '  %-52s ' "ポート $$p"; \
		if ss -ltnH 2>/dev/null | awk '{print $$4}' | grep -qE "[:.]$$p$$"; then \
			echo "NG  使用中 → $$(ss -ltnpH 2>/dev/null | grep -E "[:.]$$p +" | head -1 | sed -E 's/.*users:\(\("([^"]+)".*/\1/')"; \
		else echo "OK  空き"; fi; \
	done
	@printf '  %-52s ' "postgres (127.0.0.1:5433)"; \
		if $(COMPOSE) exec -T postgres pg_isready -U chokai -d chokai >/dev/null 2>&1; then echo "OK"; \
		else echo "WARN 未起動（docker compose up -d postgres）"; fi
	@printf '  %-52s ' "osrm (/nearest、compose ネットワークから)"; \
		if docker run --rm --network chokai-agent_default $(CURL_IMAGE) -fsS --max-time 5 \
			'http://osrm:5000/nearest/v1/driving/139.9,39.1' 2>/dev/null | grep -q '"code":"Ok"'; then echo "OK"; \
		elif [ ! -f $(OSRM_DIR)/tohoku-latest.osrm.mldgr ]; then echo "WARN 未構築（make osrm-build。ルートは任意機能）"; \
		else echo "WARN 未起動（docker compose up -d osrm。ルートは任意機能）"; fi
	@printf '  %-52s ' "osrm-foot (/nearest、compose ネットワークから)"; \
		if docker run --rm --network chokai-agent_default $(CURL_IMAGE) -fsS --max-time 5 \
			'http://osrm-foot:5000/nearest/v1/foot/139.9,39.1' 2>/dev/null | grep -q '"code":"Ok"'; then echo "OK"; \
		elif [ ! -f $(OSRM_FOOT_DIR)/tohoku-latest.osrm.mldgr ]; then echo "WARN 未構築（make osrm-build PROFILE=foot）"; \
		else echo "WARN 未起動（docker compose up -d osrm-foot。ルートは任意機能）"; fi
# PROD=1 のときだけ公開用の設定を診断する（設計書 2026-10-18 配備 §4）
	@$(if $(PROD),\
		printf '  %-52s ' "COOKIE_SECURE (backend の環境変数)"; \
		if [ "$$($(COMPOSE) exec -T backend sh -c 'echo $$COOKIE_SECURE' 2>/dev/null | tr -d '\r')" = "true" ]; then echo "OK"; \
		else echo "NG  make restart PROD=1"; fi; \
		printf '  %-52s ' "frontend 5173 の束縛"; \
		if ss -ltnH 2>/dev/null | awk '{print $$4}' | grep -E ':5173$$' | grep -qvE '^127\.0\.0\.1:5173$$'; then \
			echo "NG  0.0.0.0 で待ち受けている（compose.prod.yaml が効いていない）"; \
		elif ss -ltnH 2>/dev/null | awk '{print $$4}' | grep -qE '^127\.0\.0\.1:5173$$'; then echo "OK  (127.0.0.1 のみ)"; \
		else echo "NG  5173 で待ち受けていない（make up PROD=1）"; fi; \
		printf '  %-52s ' "/health (backend、compose ネットワークから)"; \
		if docker run --rm --network chokai-agent_default $(CURL_IMAGE) -fsS --max-time 5 \
			http://backend:8100/health 2>/dev/null | grep -q '"status":"ok"'; then echo "OK"; \
		else echo "NG  backend が応答しない（make logs-backend）"; fi,\
		:)
	@echo "==> 診断おわり（NG が無ければ make up）"

osrm-build: ## ルート検索用に東北の道路網を取得・前処理する（data/osrm/。PROFILE=car|foot|all（既定 all）。済んだ段は飛ばす。FORCE=1 で選んだ手段をやり直す）
	@case "$(or $(PROFILE),all)" in car|foot|all) ;; *) echo "PROFILE= は car / foot / all"; exit 1;; esac
	@mkdir -p $(OSRM_DIR)
	@# FORCE=1 は選んだ手段の出力だけ消す（車は pbf も消して取り直す。徒歩の pbf は車のものへのリンク／コピー）
	@if [ -n "$(FORCE)" ]; then \
		case "$(or $(PROFILE),all)" in car|all) echo "==> FORCE=1: 車の pbf と前処理の出力を消す"; rm -f $(OSRM_DIR)/tohoku-latest.*;; esac; \
		case "$(or $(PROFILE),all)" in foot|all) echo "==> FORCE=1: 徒歩の前処理の出力を消す"; rm -rf $(OSRM_FOOT_DIR);; esac; fi
	@# 取得途中は .part に書き、終わってから名前を変える（中断しても curl -C - で続きから取れる）
	@if [ -f $(OSRM_DIR)/tohoku-latest.osm.pbf ]; then echo "==> pbf 取得済み（飛ばす）"; \
	else echo "==> pbf の取得（$(OSRM_PBF_URL)）"; \
		curl -fL -C - -o $(OSRM_DIR)/tohoku-latest.osm.pbf.part $(OSRM_PBF_URL) || exit 1; \
		mv $(OSRM_DIR)/tohoku-latest.osm.pbf.part $(OSRM_DIR)/tohoku-latest.osm.pbf; fi
	@case "$(or $(PROFILE),all)" in car|all) \
	if [ -f $(OSRM_DIR)/tohoku-latest.osrm.ebg ] && [ -f $(OSRM_DIR)/tohoku-latest.osrm.fileIndex ]; then echo "==> extract 済み（車、飛ばす）"; \
	else echo "==> osrm-extract（車）"; $(OSRM_RUN) osrm-extract -p /opt/car.lua /data/tohoku-latest.osm.pbf || exit 1; fi; \
	if [ -f $(OSRM_DIR)/tohoku-latest.osrm.partition ] && [ -f $(OSRM_DIR)/tohoku-latest.osrm.cells ]; then echo "==> partition 済み（車、飛ばす）"; \
	else echo "==> osrm-partition（車）"; $(OSRM_RUN) osrm-partition /data/tohoku-latest.osrm || exit 1; fi; \
	if [ -f $(OSRM_DIR)/tohoku-latest.osrm.mldgr ] && [ -f $(OSRM_DIR)/tohoku-latest.osrm.cell_metrics ]; then echo "==> customize 済み（車、飛ばす）"; \
	else echo "==> osrm-customize（車）"; $(OSRM_RUN) osrm-customize /data/tohoku-latest.osrm || exit 1; fi;; esac
	@case "$(or $(PROFILE),all)" in foot|all) \
	mkdir -p $(OSRM_FOOT_DIR); \
	if [ ! -f $(OSRM_FOOT_DIR)/tohoku-latest.osm.pbf ]; then echo "==> 徒歩用に pbf を置く（ハードリンク、だめならコピー）"; \
		ln -f $(OSRM_DIR)/tohoku-latest.osm.pbf $(OSRM_FOOT_DIR)/tohoku-latest.osm.pbf 2>/dev/null \
		|| cp $(OSRM_DIR)/tohoku-latest.osm.pbf $(OSRM_FOOT_DIR)/tohoku-latest.osm.pbf || exit 1; fi; \
	if [ -f $(OSRM_FOOT_DIR)/tohoku-latest.osrm.ebg ] && [ -f $(OSRM_FOOT_DIR)/tohoku-latest.osrm.fileIndex ]; then echo "==> extract 済み（徒歩、飛ばす）"; \
	else echo "==> osrm-extract（徒歩）"; $(OSRM_RUN) osrm-extract -p /opt/foot.lua /data/foot/tohoku-latest.osm.pbf || exit 1; fi; \
	if [ -f $(OSRM_FOOT_DIR)/tohoku-latest.osrm.partition ] && [ -f $(OSRM_FOOT_DIR)/tohoku-latest.osrm.cells ]; then echo "==> partition 済み（徒歩、飛ばす）"; \
	else echo "==> osrm-partition（徒歩）"; $(OSRM_RUN) osrm-partition /data/foot/tohoku-latest.osrm || exit 1; fi; \
	if [ -f $(OSRM_FOOT_DIR)/tohoku-latest.osrm.mldgr ] && [ -f $(OSRM_FOOT_DIR)/tohoku-latest.osrm.cell_metrics ]; then echo "==> customize 済み（徒歩、飛ばす）"; \
	else echo "==> osrm-customize（徒歩）"; $(OSRM_RUN) osrm-customize /data/foot/tohoku-latest.osrm || exit 1; fi;; esac
	@du -sh $(OSRM_DIR) $(OSRM_FOOT_DIR) 2>/dev/null || du -sh $(OSRM_DIR)
	@case "$(or $(PROFILE),all)" in car) svc="osrm";; foot) svc="osrm-foot";; *) svc="osrm osrm-foot";; esac; \
	echo "==> 完了。docker compose up -d $$svc で起動する（make doctor で疎通を確認）"

db-shell: ## postgres に psql で入る
	@case "$(DB)" in ""|*[!a-zA-Z0-9_]*) echo "DB= は英数字と _ だけ"; exit 1;; esac
	$(COMPOSE) exec postgres psql -U chokai -d chokai

# --- テスト・評価（ホストの venv で実行する） -------------------------------

test: test-backend test-frontend ## backend pytest（fast）と frontend vitest を実行する

test-backend: ## backend の pytest（-m 'not slow'）
	cd backend && .venv/bin/python -m pytest -q

test-frontend: ## frontend の vitest
	cd frontend && npm test

check-db: ## PostgreSQL の統合テスト（pytest -m db）を使い捨ての postgres:16 で流す（docker が要る。pull しない。make check には含めない）
	@scripts/check-db.sh

check: ## 静的検査（backend の ruff、frontend の typecheck と lint。テストは含まない）
	@command -v uvx >/dev/null 2>&1 || { echo "uvx が無い（uv を入れる: https://docs.astral.sh/uv/）"; exit 1; }
	@test -d frontend/node_modules || { echo "frontend/node_modules が無い。cd frontend && npm ci を先に実行する"; exit 1; }
	@rc=0; \
	echo "==> backend: ruff"; (cd backend && uvx ruff check app tests ../eval ../scripts) || rc=1; \
	echo "==> frontend: typecheck"; (cd frontend && npm run -s typecheck) || rc=1; \
	echo "==> frontend: lint"; (cd frontend && npm run -s lint) || rc=1; \
	exit $$rc

validate: ## chokai_knowledge/data をスキーマと参照で検証する（鮮度の警告つき。TODAY=YYYY-MM-DD で基準日）
	@test -x backend/.venv/bin/python || { echo "backend/.venv が無い。cd backend && uv sync を先に実行する"; exit 1; }
	backend/.venv/bin/python chokai_knowledge/tools/validate_data.py $(if $(TODAY),--today $(TODAY),)

eval: ## E2E評価を実行する（例: make eval RUN=v8。vLLM はコンテナのものを使う）
	@test -n "$(RUN)" || { echo "使い方: make eval RUN=<ラン名>"; exit 1; }
	VLLM_BASE_URL=http://localhost:8000/v1 EMBED_DEVICE=cpu \
		backend/.venv/bin/python eval/e2e_runner.py --run-name $(RUN)

index: ## 検索インデックスを GPU で作り直す（ナレッジ更新後に。vLLM を一時停止→構築→再開。FORCE=1 で強制）
	@test -x backend/.venv/bin/python || { echo "backend/.venv が無い。cd backend && uv sync を先に実行する"; exit 1; }
	@echo "==> vLLM を一時停止して GPU を空ける"
	$(COMPOSE) stop vllm
	@echo "==> インデックス構築（GPU）"
	@cd backend && EMBED_DEVICE=cuda .venv/bin/python -m app.core.build_index $(if $(FORCE),--force,); \
		status=$$?; cd ..; \
		echo "==> vLLM を再開し、backend に新しいインデックスを読み込ませる（構築の成否に関わらず実行）"; \
		$(COMPOSE) start vllm; \
		$(COMPOSE) restart backend; \
		$(COMPOSE) up -d --wait --wait-timeout $(WAIT_TIMEOUT) vllm backend >/dev/null \
			&& echo "==> 再開完了" || echo "!! 再開の確認に失敗。make ps で状態を見る"; \
		exit $$status

# --- 開発用のホスト起動（docs/08_eval_report.md §7 相当） --------------------

dev-vllm: ## ホストの venv で vLLM を起動する（Docker を使わない）
	VLLM_HOST_IP=127.0.0.1 VLLM_USE_FLASHINFER_SAMPLER=0 \
		llm/.venv-vllm/bin/vllm serve $(VLLM_MODEL) \
		--max-model-len 16384 --gpu-memory-utilization 0.95 \
		--kv-cache-dtype fp8 --enforce-eager --max-num-seqs 4 --language-model-only \
		--reasoning-parser qwen3 --enable-auto-tool-choice --tool-call-parser qwen3_coder \
		--host 127.0.0.1 --port 8000

dev-backend: ## ホストの venv で uvicorn を起動する（--reload）
	cd backend && .venv/bin/uvicorn app.main:app --port 8100 --reload

dev-frontend: ## Vite dev サーバを起動する（http://localhost:5173）
	cd frontend && npm run dev

export-experiment: ## 実験の記録を CSV に書き出す（./export/<日時>/。SINCE=YYYY-MM-DD UNTIL=YYYY-MM-DD IDS=A,B WITH_NAMES=1）
	@out=export/$$(TZ=Asia/Tokyo date +%Y%m%d-%H%M%S); \
	$(COMPOSE) exec -T backend python -m app.cli.export_experiment --out /tmp/export \
	  $(if $(SINCE),--since $(SINCE),) $(if $(UNTIL),--until $(UNTIL),) $(if $(IDS),--ids $(IDS),) $(if $(WITH_NAMES),--with-names,) \
	  && mkdir -p $$out && $(COMPOSE) cp backend:/tmp/export/. $$out && echo "書き出し: $$out"

# --- DB のバックアップ・復元・初期化（計画9。設計書 2026-10-18 配備 §5）---------
# 操作は postgres コンテナの中で行う。DB= で対象を変えられる（検証は DB=chokai_test）

DB ?= chokai
BACKUP_DIR := backups
PSQL_USER_TABLES := users, sessions, preferences, conversations, messages, plan_snapshots, saved_plans, events

.PHONY: db-backup db-restore db-reset day-end

db-backup: ## backups/<DB>-<JST日時>.sql.gz に pg_dump する（DB=chokai を変えられる）
	@case "$(DB)" in ""|*[!a-zA-Z0-9_]*) echo "DB= は英数字と _ だけ"; exit 1;; esac
	@set -o pipefail; mkdir -p $(BACKUP_DIR); \
	f=$(BACKUP_DIR)/$(DB)-$$(TZ=Asia/Tokyo date +%Y%m%d-%H%M%S).sql.gz; \
	if $(COMPOSE) exec -T postgres pg_dump -U chokai -d $(DB) --no-owner --no-privileges | gzip > $$f; then \
		ls -l $$f; \
	else \
		rm -f $$f; echo "!! バックアップに失敗した（DB=$(DB)）"; exit 1; fi

db-restore: ## FILE=backups/….sql.gz を DB に戻す（既存データを消す。y を求める。CONFIRM=1 で飛ばす）
	@case "$(DB)" in ""|*[!a-zA-Z0-9_]*) echo "DB= は英数字と _ だけ"; exit 1;; esac
	@test -n "$(FILE)" || { echo "使い方: make db-restore FILE=backups/<名前>.sql.gz [DB=chokai] [CONFIRM=1]"; exit 1; }
	@test -f "$(FILE)" || { echo "!! ファイルが無い: $(FILE)"; exit 1; }
	@case "$(FILE)" in *.sql.gz) ;; *) echo "!! .sql.gz のファイルを指定する: $(FILE)"; exit 1;; esac
	@gzip -t -- "$(FILE)" || { echo "!! 壊れた・空のファイル: $(FILE)"; exit 1; }
	@if [ -z "$(CONFIRM)" ]; then \
		read -r -p "DB $(DB) の既存データを消して $(FILE) を戻す。よいか [y/N] " a; \
		[ "$$a" = "y" ] || { echo "中止した"; exit 1; }; fi
	@set -o pipefail; \
	$(COMPOSE) exec -T postgres dropdb -U chokai --if-exists --force $(DB) \
	&& $(COMPOSE) exec -T postgres createdb -U chokai $(DB) \
	&& gunzip -c -- "$(FILE)" | $(COMPOSE) exec -T postgres psql -U chokai -d $(DB) -q -v ON_ERROR_STOP=1 >/dev/null \
	|| { echo "!! 復元に失敗した（DB=$(DB)）"; exit 1; }
	@echo "==> $(DB) に $(FILE) を戻した。接続が切れているので backend を再起動する（make restart PROD=1 または $(COMPOSE) restart backend）"

db-reset: ## 実験の前に一度：db-backup のあと利用者のデータを全部消す（表は残す。y を求める。CONFIRM=1 で飛ばす）
	@case "$(DB)" in ""|*[!a-zA-Z0-9_]*) echo "DB= は英数字と _ だけ"; exit 1;; esac
	$(MAKE) db-backup DB=$(DB)
	@if [ -z "$(CONFIRM)" ]; then \
		read -r -p "利用者のデータ（users ほか 8 表）を全部消す。バックアップは取った。よいか [y/N] " a; \
		[ "$$a" = "y" ] || { echo "中止した"; exit 1; }; fi
	$(COMPOSE) exec -T postgres psql -U chokai -d $(DB) -v ON_ERROR_STOP=1 \
		-c "TRUNCATE $(PSQL_USER_TABLES) RESTART IDENTITY CASCADE"
	@echo "==> $(DB) の利用者のデータを消した（表と alembic の版は残してある。backend の再起動は不要）"

day-end: ## 一日の終わり：バックアップ → 書き出し（db-backup → export-experiment。PROD=1 を引き継ぐ）
	$(MAKE) db-backup
	$(MAKE) export-experiment

.PHONY: fast-create
fast-create: ## 「はやい」のコンテナを初回作成する（起動しない）
	$(COMPOSE) --profile fast create vllm-fast

.PHONY: cert
cert: ## LAN の音声入力用に開発用 HTTPS 証明書を作る（追加の DNS/IP は ARGS= で指定）
	./scripts/make-dev-cert.sh $(ARGS)
