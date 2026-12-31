"""vLLM のプレフィックスキャッシュの様子を、短い要求で確かめる（同時 1 本・出力 1 トークン）。

python eval/cache_probe.py http://HOST:8000/v1
(i) 同じプロンプトを 2 回、(ii) 先頭の共通の長さを変えた 2 回、(iii) 版と /metrics の指標名、
(iv) usage に prompt_tokens_details.cached_tokens が出るか、を表にする。
出るには vLLM の起動引数に --enable-prompt-tokens-details が要る。
"""

from __future__ import annotations

import json
import secrets
import sys

import httpx

SENTENCE = "鳥海山の麓の湿原では、季節ごとに違う花が咲き、木道を歩きながら水の音を聞くことができます。"


def metric_names(text: str) -> list[str]:
    """/metrics の本文から、キャッシュに関わる指標名を重複なしで並べる。"""
    names = {line.split("{")[0].split(" ")[0] for line in text.splitlines() if line.startswith("vllm:")}
    return sorted(n for n in names if "cache" in n or "prompt_tokens" in n)


def ask(client: httpx.Client, base: str, model: str, text: str, stream: bool = False) -> dict:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": text}],
        "max_tokens": 1,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if stream:
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
    response = client.post(base + "/chat/completions", json=body)
    response.raise_for_status()
    if not stream:
        return response.json()["usage"]
    usage = {}
    for line in response.text.splitlines():
        if line.startswith("data:") and "usage" in line:
            try:
                usage = json.loads(line[5:]).get("usage") or usage
            except ValueError:
                continue
    return usage


def cached(usage: dict):
    return (usage.get("prompt_tokens_details") or {}).get("cached_tokens")


def main(base: str) -> int:
    base = base.rstrip("/")
    root = base.removesuffix("/v1")
    with httpx.Client(timeout=120) as client:
        model = client.get(base + "/models").json()["data"][0]["id"]
        print("版:", client.get(root + "/version").text.strip())
        print("指標名:", ", ".join(metric_names(client.get(root + "/metrics").text)) or "(読めない)")
        nonce = secrets.token_hex(8)
        body = nonce + "。" + SENTENCE * 200
        print("\n(i) 同じプロンプトを 2 回と、ストリーム")
        for label, stream in (("1回目", False), ("2回目", False), ("3回目(stream)", True)):
            usage = ask(client, base, model, body[:1500], stream)
            print(f"  {label}: prompt_tokens={usage.get('prompt_tokens')} cached_tokens={cached(usage)}")
        print("\n(ii) 先頭の共通の文字数を変える（共通部分のあとは毎回違う尾）")
        print("  共通の字数 | prompt_tokens | cached_tokens")
        for n in (600, 1200, 1800, 2400, 3000, 3600, 4200, 5400):
            head = nonce[::-1] + secrets.token_hex(4) + "。" + SENTENCE * 200
            ask(client, base, model, head[:n] + "A" * 40 + secrets.token_hex(4))
            usage = ask(client, base, model, head[:n] + "B" * 40 + secrets.token_hex(4))
            print(f"  {n} | {usage.get('prompt_tokens')} | {cached(usage)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/v1"))
