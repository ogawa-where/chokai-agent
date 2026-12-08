#!/usr/bin/env bash
# PostgreSQL の統合テスト（pytest -m db）を、使い捨ての postgres:16 で流す（make check-db）。
# 既存のイメージだけを使う（pull しない）。tmpfs・127.0.0.1 の空きポート・一時的な名前で起動し、終わったら（失敗しても）必ず消す。
set -euo pipefail

IMAGE="${CHECK_DB_IMAGE:-postgres:16}"
NAME="chokai-checkdb-$$"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "check-db: イメージ $IMAGE がありません（pull はしません）。先に docker pull $IMAGE してください。" >&2
  exit 1
fi

PORT="$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true' EXIT INT TERM

docker run -d --rm --name "$NAME" --network host --tmpfs /var/lib/postgresql/data \
  -e POSTGRES_PASSWORD=pw -e POSTGRES_DB=chokai_test -e PGPORT="$PORT" \
  "$IMAGE" -c listen_addresses=127.0.0.1 >/dev/null

for _ in $(seq 1 60); do
  if docker exec "$NAME" pg_isready -h 127.0.0.1 -p "$PORT" >/dev/null 2>&1; then break; fi
  sleep 1
done
docker exec "$NAME" pg_isready -h 127.0.0.1 -p "$PORT" >/dev/null

cd "$(dirname "$0")/../backend"
DATABASE_URL_TEST="postgresql+asyncpg://postgres:pw@127.0.0.1:${PORT}/chokai_test" REQUIRE_DB=1 \
  .venv/bin/python -m pytest -q -m db -p no:cacheprovider
