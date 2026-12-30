"""scripts/check-nginx-limits.sh の中で動く、回数制限の確認用の小さな HTTP クライアント（標準ライブラリだけ）。"""

import http.client
import os
import secrets
import sys

PORT = int(os.environ["PORT"])
LABEL = os.environ["LABEL"]
failed = False


def post(
    path: str, cookie: str | None = None, headers: dict | None = None, conn: http.client.HTTPConnection | None = None
):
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
for path, normal, flood in (("/chat", 20, 80), ("/events", 40, 150), ("/plan", 20, 100), ("/route", 15, 60)):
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
# /chat：同じ cookie は 30r/m＋burst 20 で 429、別の cookie は影響されない、cookie なしは接続元単位（cookie 付きの枠を食わない）
ca, cb = token(), token()
check(burst("/chat", 40, ca).get(429, 0) > 0 and burst("/chat", 5, ca) == {429: 5}, "/chat 同じ cookie は当たったまま")
check(burst("/chat", 20, cb) == {200: 20}, "/chat 別の cookie は影響されない")
burst("/chat", 60)  # cookie なしで枠を使い切る
check(set(burst("/chat", 5)) == {429}, "/chat cookie なしは接続元単位で 429")
check(burst("/chat", 20, token()) == {200: 20}, "/chat cookie なしが当たっても cookie 付きの別利用者は通る")
status, headers, body = post("/chat", ca)
lower = {k.lower(): v for k, v in headers.items()}
check(
    status == 429
    and lower.get("content-type", "").startswith("application/json")
    and '"code":"chat_capacity"' in body
    and lower.get("x-error-code") == "chat_capacity",
    f"/chat の 429 は JSON（code chat_capacity） {status} {body[:60]}",
)
# 制限に当たった応答は JSON {detail, code}
status, headers, body = 0, {}, ""
for _ in range(400):
    status, headers, body = post("/events", "x")
    if status == 429:
        break
lower = {k.lower(): v for k, v in headers.items()}
check(
    status == 429
    and lower.get("content-type", "").startswith("application/json")
    and '"code":"chat_capacity"' in body
    and lower.get("x-error-code") == "chat_capacity",
    f"429 は JSON（detail・code・X-Error-Code） {status} {body[:60]}",
)
# 制限の無い経路は巻き込まれない・backend 自身の 429 は上書きされず素通し
check(burst("/conversations", 200) == {200: 200}, "/conversations は影響されない")
status, headers, body = post("/conversations", headers={"X-Fake-429": "1"})
check(status == 429 and '"code":"too_many_attempts"' in body, f"backend の 429 は素通し {status} {body[:60]}")
# 乱数の cookie で zone を埋めても、正規の利用者が弾かれない（古い鍵が捨てられる）
conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
bad = 0
for _ in range(int(os.environ.get("FILL", "150000"))):
    s = post("/events", token(), conn=conn)[0]
    bad += s != 200
conn.close()
check(bad == 0, f"zone を {os.environ.get('FILL', '150000')} 個の乱数 cookie で埋めた間の拒否 {bad} 件")
check(burst("/events", 40, token()) == {200: 40}, "zone が埋まった後も、新しい利用者は通る")
# /chat の zone も乱数 cookie で埋めて（FILL の 1/3。10m の zone は 1 鍵 約 128 バイト ≒ 8 万鍵）、正規の利用者が弾かれない
fill_chat = int(os.environ.get("FILL", "150000")) // 3 * 2
conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
bad = 0
for _ in range(fill_chat):
    bad += post("/chat", token(), conn=conn)[0] != 200
conn.close()
check(bad == 0, f"/chat の zone を {fill_chat} 個の乱数 cookie で埋めた間の拒否 {bad} 件")
check(burst("/chat", 20, token()) == {200: 20}, "/chat の zone が埋まった後も、新しい利用者は通る")
sys.exit(1 if failed else 0)
