#!/usr/bin/env bash
# 公開後の更新（deploy/README.md の B）。使い方：
#   ./deploy/update.sh frontend   画面をビルドして /var/www/chokai-agent/dist へ置く
#   ./deploy/update.sh backend    backend を作り直す（compose、公開用の上書きつき）
#   ./deploy/update.sh stt        音声認識を作り直す
#   ./deploy/update.sh all        frontend と backend
#   ./deploy/update.sh check      公開状態の確認（画面・API・compose）
#   ./deploy/update.sh nginx      nginx の設定を置き直して反映（これだけ sudo を使う。実行前に内容を表示して確認する）
#
# sudo について：画面の置き場 /var/www/chokai-agent をこの利用者の所有にしておけば（一度だけ
#   sudo chown -R "$USER":"$USER" /var/www/chokai-agent ）、画面・backend の更新に sudo は要らない。
#   このスクリプトは、置き場に書けないときだけ sudo の cp を使う（固定のパスだけ。入力をコマンドに混ぜない）。
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
WWW=/var/www/chokai-agent
DIST="$ROOT/frontend/dist"
COMPOSE="docker compose -f compose.yaml -f compose.prod.yaml"
HOST=mafu.cps.akita-pu.ac.jp

say() { printf '==> %s\n' "$*"; }

publish_frontend() {
  say "frontend をビルド"
  (cd frontend && npm run build >/dev/null)
  [ -f "$DIST/index.html" ] || { echo "ビルドの出力が無い: $DIST/index.html" >&2; exit 1; }
  if [ -w "$WWW" ] || { [ ! -e "$WWW" ] && [ -w /var/www ]; }; then
    say "$WWW/dist へ置く（sudo なし）"
    mkdir -p "$WWW"
    rm -rf "$WWW/dist.new" && cp -r "$DIST" "$WWW/dist.new"
    rm -rf "$WWW/dist.old"; [ -e "$WWW/dist" ] && mv "$WWW/dist" "$WWW/dist.old"
    mv "$WWW/dist.new" "$WWW/dist"      # 入れ替えは一瞬。失敗したら dist.old が残る
  else
    say "$WWW に書けないので sudo で置く（固定のパスだけ）"
    sudo mkdir -p "$WWW"
    sudo rm -rf "$WWW/dist.new" && sudo cp -r "$DIST" "$WWW/dist.new"
    sudo rm -rf "$WWW/dist.old"; [ -e "$WWW/dist" ] && sudo mv "$WWW/dist" "$WWW/dist.old"
    sudo mv "$WWW/dist.new" "$WWW/dist"
    echo "    次回から sudo を使わないなら一度だけ: sudo chown -R $USER:$USER $WWW"
  fi
}

rebuild() {  # $1 = service
  say "$1 を作り直す（$COMPOSE up -d --build --no-deps $1）"
  $COMPOSE up -d --build --no-deps "$1"
  say "起動を待つ"
  for _ in $(seq 1 60); do
    st=$($COMPOSE ps --format '{{.Service}} {{.Health}}' | awk -v s="$1" '$1==s{print $2}')
    [ "$st" = "healthy" ] && { say "$1: healthy"; return; }
    sleep 3
  done
  echo "$1 が healthy にならない。$COMPOSE logs --tail 100 $1 を見る" >&2; exit 1
}

check() {
  say "画面（/var/www から）"
  curl -s -H "Host: $HOST" http://127.0.0.1/ | grep -o '<title>[^<]*</title>' || echo "画面が返らない"
  curl -s -H "Host: $HOST" http://127.0.0.1/ | grep -o 'assets/index-[^"]*\.js' | head -1
  say "地図の worker（.mjs は text/javascript で配る。octet-stream だと地図が地理院の淡色へ戻る）"
  mjs=$(ls "$WWW"/dist/assets/maplibre-gl-worker-*.mjs 2>/dev/null | head -1 | xargs -r basename)
  [ -n "$mjs" ] && curl -sI -H "Host: $HOST" "http://127.0.0.1/assets/$mjs" | grep -i '^content-type' || echo "worker が無い"
  say "API（compose の backend まで）"
  curl -s -o /dev/null -w 'health %{http_code}\n' -H "Host: $HOST" http://127.0.0.1/health
  say "compose"
  $COMPOSE ps --format '{{.Service}} {{.Status}}'
  say "公開用の上書き（COOKIE_SECURE）"
  $COMPOSE exec -T backend sh -c 'echo "COOKIE_SECURE=${COOKIE_SECURE:-unset}"' 2>/dev/null || true
}

nginx_apply() {
  say "nginx の設定を置き直す（sudo。置く先は固定）"
  for f in chokai-limits.conf:/etc/nginx/conf.d/chokai-limits.conf chokai-proxy.conf:/etc/nginx/snippets/chokai-proxy.conf chokai-agent-http.conf:/etc/nginx/sites-available/chokai-agent; do
    src="deploy/nginx/${f%%:*}"; dst="${f#*:}"
    if sudo diff -q "$src" "$dst" >/dev/null 2>&1; then say "変更なし: $dst"; else sudo diff -u "$dst" "$src" || true; sudo cp "$src" "$dst"; say "置いた: $dst"; fi
  done
  sudo nginx -t && sudo systemctl reload nginx && say "反映した"
}

case "${1:-}" in
  frontend) publish_frontend; check ;;
  backend)  rebuild backend; check ;;
  stt)      rebuild stt ;;
  all)      publish_frontend; rebuild backend; check ;;
  check)    check ;;
  nginx)    nginx_apply ;;
  *) sed -n '2,8p' "$0"; exit 1 ;;
esac
