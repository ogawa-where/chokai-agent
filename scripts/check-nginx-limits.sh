#!/usr/bin/env bash
# 外側 nginx の回数制限（deploy/nginx/chokai-limits.conf と chokai-agent-http.conf・chokai-agent-https.conf）を、
# 使い捨ての nginx:alpine で確かめる。中継先は同じ nginx 内の小さな偽の上流（常に 200。X-Fake-429 を付けると backend の 429 を返す）。
# 既存のイメージだけを使い、終わったら必ずコンテナを消す。構文（nginx -t）＋回数制限の動き＋429 の JSON＋backend の 429 の素通し
# ＋zone を乱数の cookie で埋めても正規の利用者が弾かれないこと。
set -euo pipefail

IMAGE="${CHECK_NGINX_IMAGE:-nginx:alpine}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
NAMES=()
cleanup() { for n in "${NAMES[@]:-}"; do [ -n "$n" ] && docker rm -f "$n" >/dev/null 2>&1 || true; done; rm -rf "$WORK"; }
trap cleanup EXIT INT TERM
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "check-nginx-limits: イメージ $IMAGE がありません（pull しません）" >&2; exit 1; }

mkdir -p "$WORK/snippets" "$WORK/site"
echo 'proxy_pass http://127.0.0.1:8099;' > "$WORK/snippets/chokai-proxy.conf"
cat > "$WORK/nginx.conf" <<'CONF'
events {}
http {
    # 偽の上流。return を中継の側に直に書くと limit_req より先に実行されてしまうので、別の server にする
    server {
        listen 127.0.0.1:8099;
        location / {
            if ($http_x_fake_429) { return 429 '{"detail":"試行が多すぎます","code":"too_many_attempts"}'; }
            return 200 "ok";
        }
    }
    include /etc/nginx/limits/chokai-limits.conf;
    include /etc/nginx/site/site.conf;
}
CONF
# http 版はそのまま。https 版は ssl の行・80 → 443 の転送の server を除き、80 で待ち受ける形にして、中継先を偽の上流にする
cp "$ROOT/deploy/nginx/chokai-agent-http.conf" "$WORK/site/http.conf"
awk '/^server \{/{n++} n<2' "$ROOT/deploy/nginx/chokai-agent-https.conf" \
  | sed -e 's/listen 443 ssl http2;/listen 80;/' -e '/listen \[::\]:443/d' -e '/ssl_certificate/d' -e 's#127.0.0.1:5173#127.0.0.1:8099#' > "$WORK/site/https.conf"

fail=0
ok() { echo "ok  $*"; }
bad() { echo "FAIL $*"; fail=1; }

run_variant() { # label conf
  local label="$1" conf="$2" name="chokai-nginx-limits-$$-$1" port r
  NAMES+=("$name")
  cp "$WORK/site/$conf" "$WORK/site/site.conf"
  local args=(--name "$name" -v "$WORK/nginx.conf:/etc/nginx/nginx.conf:ro" -v "$WORK/snippets:/etc/nginx/snippets:ro"
    -v "$ROOT/deploy/nginx/chokai-limits.conf:/etc/nginx/limits/chokai-limits.conf:ro" -v "$WORK/site/site.conf:/etc/nginx/site/site.conf:ro")
  docker run --rm "${args[@]}" "$IMAGE" nginx -t 2>&1 | grep -q "test is successful" || { bad "[$label] nginx -t"; return; }
  ok "[$label] nginx -t"
  docker run -d -p 127.0.0.1::80 "${args[@]}" "$IMAGE" >/dev/null
  sleep 1
  port="$(docker port "$name" 80/tcp | head -1 | sed 's/.*://')"
  PORT="$port" LABEL="$label" python3 "$ROOT/scripts/check_nginx_limits_client.py" || fail=1
}

run_variant http http.conf
run_variant https https.conf
exit "$fail"
