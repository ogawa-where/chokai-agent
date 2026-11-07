#!/usr/bin/env bash
# 本番の会話データを汚さずに、いまのコードで実際の LLM に質問を投げて確かめるための使い捨て backend。
# DB は chokai_eval（研究の DB とは別）、ポートは 127.0.0.1:8190。vLLM は本番と同じもの（mafu）を使う。
set -euo pipefail
cd "$(dirname "$0")/../.."
docker build -q -t chokai-backend:eval backend >/dev/null
docker compose exec -T postgres psql -U chokai -d postgres -tc "select 1 from pg_database where datname='chokai_eval'" | grep -q 1 \
  || docker compose exec -T postgres psql -U chokai -d postgres -c "create database chokai_eval" >/dev/null
docker rm -f chokai-eval-backend >/dev/null 2>&1 || true
docker run -d --name chokai-eval-backend --network chokai-agent_default -p 127.0.0.1:8190:8100 \
  -v "$PWD/chokai_knowledge:/knowledge:ro" -v "$PWD/backend/.cache:/app/.cache" -v "${HF_CACHE_DIR:-$HOME/.cache/huggingface}:/hf-cache:ro" \
  -e VLLM_BASE_URL=http://vllm:8000/v1 -e STT_URL=http://stt:9100 -e MODEL_SWITCHER_URL=http://model-switcher:9000 \
  -e DATABASE_URL=postgresql+asyncpg://chokai:chokai@postgres:5432/chokai_eval -e OSRM_BASE_URL=http://osrm:5000 -e OSRM_FOOT_BASE_URL=http://osrm-foot:5000 \
  -e EMBED_DEVICE=cpu -e KNOWLEDGE_DIR=/knowledge -e KNOWLEDGE_DATA_DIR=/knowledge/data -e CACHE_DIR=/app/.cache -e HF_HOME=/hf-cache \
  -e HF_HUB_OFFLINE=1 -e TRANSFORMERS_OFFLINE=1 -e OMP_NUM_THREADS=4 -e TOKENIZERS_PARALLELISM=false chokai-backend:eval >/dev/null
for _ in $(seq 1 60); do curl -sf http://127.0.0.1:8190/health >/dev/null && { echo ready; exit 0; }; sleep 5; done
echo "not ready"; docker logs --tail 30 chokai-eval-backend; exit 1
