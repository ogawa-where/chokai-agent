# 対話評価 p63base

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T21:40:44.123536+09:00", "runs": 1, "timeout": 300.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-ORIGIN-063 | 1 | ✅ ❌ | plan.origin: expected={'ref': 'ORG-0018'} |
| L2-EN-ORIGIN-063 | 1 | ✅ ❌ | plan.origin: expected={'ref': 'ORG-0018'} |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-ORIGIN-063 | 0/1 | ❌ (予備) |
| L2-EN-ORIGIN-063 | 0/1 | ❌ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| plan63 | 0/2 (0.0%) |

## スキップ（合格数には含めない）


## 失敗した手

- L2-JA-ORIGIN-063 run=1 turn=2: plan.origin: expected={'ref': 'ORG-0018'}
- L2-EN-ORIGIN-063 run=1 turn=2: plan.origin: expected={'ref': 'ORG-0018'}
