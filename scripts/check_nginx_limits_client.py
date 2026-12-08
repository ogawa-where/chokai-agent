"""scripts/check-nginx-limits.sh の中で動く、回数制限の確認用の小さな HTTP クライアント（標準ライブラリだけ）。"""
import http.client
import os
import secrets
import sys

PORT = int(os.environ["PORT"])
LABEL = os.environ["LABEL"]
failed = False


def post(path: str, cookie: str | None = None, headers: dict | None = None, conn: http.client.HTTPConnection | None = None):
    own = conn or http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    h = dict(headers or {})
    if cookie:
        h["Cookie"] = f"session={cookie}"
    own.request("POST", path, body=b"", headers=h)
    r = own.getresponse()
    body = r.read().decode()
    if conn is None:
        own.close()
    return r.status, dict(r.getheaders()), body


def burst(path: str, n: int, cookie: str | None = None) -> dict[int, int]:
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    counts: dict[int, int] = {}
    for _ in range(n):
        s = post(path, cookie, conn=conn)[0]
        counts[s] = counts.get(s, 0) + 1
    conn.close()
    return counts


def check(cond: bool, text: str) -> None:
    global failed
    print(("ok  " if cond else "FAIL ") + f"[{LABEL}] {text}")
    failed = failed or not cond


def token() -> str:
    return secrets.token_urlsafe(32)  # backend のセッションの値と同じ形（43 文字）


# 画面の通常の操作は当たらず、連打は 429（枠は経路ごと・利用者ごと）
for path, normal, flood in (("/events", 40, 150), ("/plan", 20, 100), ("/route", 15, 60)):
    c = token()
    r = burst(path, normal, c)
    check(r == {200: normal}, f"{path} x{normal} は全部通る {r}")
    r = burst(path, flood, c)
    check(429 in r and 503 not in r, f"{path} 連打は 429 {r}")
# cookie が違えば互いの枠を食わない・同じ cookie は当たる
a, b = token(), token()
burst("/events", 200, a)
check(burst("/events", 40, b) == {200: 40}, "別の cookie は影響されない")
check(set(burst("/events", 5, a)) == {429}, "同じ cookie は当たったまま")
# 制限に当たった応答は JSON {detail, code}
status, headers, body = 0, {}, ""
for _ in range(400):
    status, headers, body = post("/events", "x")
    if status == 429:
        break
lower = {k.lower(): v for k, v in headers.items()}
check(status == 429 and lower.get("content-type", "").startswith("application/json") and '"code":"chat_capacity"' in body
      and lower.get("x-error-code") == "chat_capacity", f"429 は JSON（detail・code・X-Error-Code） {status} {body[:60]}")
# 制限の無い経路は巻き込まれない・backend 自身の 429 は上書きされず素通し
check(burst("/conversations", 200) == {200: 200}, "/conversations は影響されない")
status, headers, body = post("/conversations", headers={"X-Fake-429": "1"})
check(status == 429 and '"code":"too_many_attempts"' in body, f"backend の 429 は素通し {status} {body[:60]}")
# 乱数の cookie で zone を埋めても、正規の利用者が弾かれない（古い鍵が捨てられる）
conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
bad = 0
for i in range(int(os.environ.get("FILL", "150000"))):
    s = post("/events", token(), conn=conn)[0]
    bad += s != 200
conn.close()
check(bad == 0, f"zone を {os.environ.get('FILL', '150000')} 個の乱数 cookie で埋めた間の拒否 {bad} 件")
check(burst("/events", 40, token()) == {200: 40}, "zone が埋まった後も、新しい利用者は通る")
sys.exit(1 if failed else 0)
