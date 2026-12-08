#!/usr/bin/env bash
# 外側 nginx の回数制限（deploy/nginx/chokai-limits.conf と chokai-agent-http.conf）を、使い捨ての nginx:alpine で確かめる。
# 中継先は固定の 200 に差し替える（backend は要らない）。既存のイメージだけを使い、終わったら必ずコンテナを消す。
#   scripts/check-nginx-limits.sh        構文（nginx -t）＋回数制限の動き
set -euo pipefail

IMAGE="${CHECK_NGINX_IMAGE:-nginx:alpine}"
NAME="${CHECK_NGINX_NAME:-chokai-nginx-limits-$$}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true; rm -rf "$WORK"' EXIT INT TERM

docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "check-nginx-limits: イメージ $IMAGE がありません（pull しません）" >&2; exit 1; }

# 中継の共通設定は同じ nginx 内の小さな中継先（常に 200）へ。return を直に書くと limit_req より先に実行されてしまう
mkdir -p "$WORK/snippets"
echo 'proxy_pass http://127.0.0.1:8099;' > "$WORK/snippets/chokai-proxy.conf"
cat > "$WORK/nginx.conf" <<'CONF'
events {}
http {
    server { listen 127.0.0.1:8099; return 200 "ok"; }
    include /etc/nginx/limits/chokai-limits.conf;
    include /etc/nginx/site/chokai-agent-http.conf;
}
CONF

DOCKER_ARGS=(-d --name "$NAME" -p 127.0.0.1::80
  -v "$WORK/nginx.conf:/etc/nginx/nginx.conf:ro"
  -v "$WORK/snippets:/etc/nginx/snippets:ro"
  -v "$ROOT/deploy/nginx/chokai-limits.conf:/etc/nginx/limits/chokai-limits.conf:ro"
  -v "$ROOT/deploy/nginx/chokai-agent-http.conf:/etc/nginx/site/chokai-agent-http.conf:ro")

docker run --rm "${DOCKER_ARGS[@]:3}" "$IMAGE" nginx -t 2>&1 | tail -2 | grep -q "successful" || { echo "FAIL nginx -t"; exit 1; }
echo "ok  nginx -t"

docker run "${DOCKER_ARGS[@]}" "$IMAGE" >/dev/null
sleep 1
PORT="$(docker port "$NAME" 80/tcp | head -1 | sed 's/.*://')"
fail=0
# 1 つの経路へ n 回、続けて POST し、状態コードごとの数を返す
COOKIE=""
burst() { # path n
  for _ in $(seq 1 "$2"); do curl -s -o /dev/null -w '%{http_code}\n' -X POST ${COOKIE:+-H "Cookie: session=$COOKIE"} "http://127.0.0.1:$PORT$1"; done | sort | uniq -c | tr '\n' ' '
}
expect_all_200() { # path n
  local r; r="$(burst "$1" "$2")"
  if [ "$r" = "$2 200 " ] || [[ "$r" =~ ^[[:space:]]*$2[[:space:]]200 ]]; then echo "ok  $1 x$2 -> $r"; else echo "FAIL $1 x$2 は全部通るはず -> $r"; fail=1; fi
}
expect_limited() { # path n
  local r; r="$(burst "$1" "$2")"
  if [[ "$r" == *429* ]] && [[ "$r" != *503* ]]; then echo "ok  $1 x$2 -> $r"; else echo "FAIL $1 x$2 は 429 が出るはず -> $r"; fail=1; fi
}

# 画面の通常の操作は当たらない（別の経路は別の枠。確かめる順に、枠が混ざらないよう 1 経路ずつ）
expect_all_200 /events 40
expect_limited /events 150
expect_all_200 /plan 20
expect_limited /plan 100
expect_all_200 /route 15
expect_limited /route 60
# 数える単位は cookie：同じ cookie は当たり、別の cookie は互いの枠を食わない
COOKIE=userA; expect_limited /events 200
COOKIE=userB; expect_all_200 /events 40
COOKIE=userA; expect_limited /events 5
COOKIE=""
# 制限に当たった応答は JSON {detail, code}
body=""
for _ in $(seq 1 300); do
  body="$(curl -s -i -X POST "http://127.0.0.1:$PORT/events")"
  grep -q '^HTTP/1.1 429' <<<"$body" && break
done
if grep -qi '^content-type: application/json' <<<"$body" && grep -q '"code"' <<<"$body" && grep -qi '^x-error-code:' <<<"$body"; then echo "ok  429 は JSON（detail・code・X-Error-Code）"; else echo "FAIL 429 の本文が JSON でない"; echo "$body" | head -12; fail=1; fi
# 制限の無い経路は巻き込まれない
expect_all_200 /conversations 200
exit "$fail"
