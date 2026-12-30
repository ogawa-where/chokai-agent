"""速さの測定：生きている backend（/chat SSE、nginx 経由）に新しい会話で質問を送り、最初の文字と全体の時間を測る。

backend/.venv/bin/python eval/latency_live.py http://127.0.0.1:5173 <ラベル> 2
"""

import http.cookiejar
import json
import random
import statistics
import sys
import time
import urllib.request

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8100"
label = sys.argv[2] if len(sys.argv) > 2 else "run"
reps = int(sys.argv[3]) if len(sys.argv) > 3 else 2
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def post(path, body, lang="ja"):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Accept-Language": lang},
    )
    return op.open(req, timeout=300)


post("/auth/register", {"display_name": f"速さ確認 {label} {random.randint(0, 99999)}"}).read()
QS = [
    ("質問", "獅子ヶ鼻湿原の見どころを教えてください"),
    ("事実", "元滝伏流水は駐車場から何分くらい歩きますか"),
    ("英語", "What can I see at Mototaki Fukuryusui?"),
]
rows = []
for kind, q in QS:
    for i in range(reps):
        t0 = time.monotonic()
        first = None
        ev = None
        status = None
        try:
            with post("/chat", {"message": q}) as r:
                status = r.status
                for raw in r:
                    line = raw.decode().rstrip("\n")
                    if line.startswith("event: "):
                        ev = line[7:]
                    elif line.startswith("data: ") and ev == "token" and first is None:
                        first = time.monotonic() - t0
        except urllib.error.HTTPError as e:
            status = e.code
        total = time.monotonic() - t0
        rows.append(dict(kind=kind, i=i, status=status, first=first, total=total))
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
firsts = [r["first"] for r in rows if r["first"] is not None]
print(
    json.dumps(
        {
            "label": label,
            "median_first": statistics.median(firsts) if firsts else None,
            "median_total": statistics.median(r["total"] for r in rows),
            "n": len(rows),
        },
        ensure_ascii=False,
    )
)
