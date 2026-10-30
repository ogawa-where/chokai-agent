# 対話評価 p62a

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T19:12:25.593827+09:00", "runs": 1, "timeout": 300.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-COND-057 | 1 | ✅ ✅ |  |
| L2-EN-COND-057 | 1 | ✅ ✅ |  |
| L2-JA-ROUTE-059 | 1 | ✅ ✅ |  |
| L2-JA-TIME-059 | 1 | ✅ ✅ |  |
| L2-EN-ROUTE-059 | 1 | ✅ ✅ |  |
| L2-EN-TIME-059 | 1 | ✅ ✅ |  |
| L2-JA-EARLY-062 | 1 | ✅ ✅ |  |
| L2-JA-ORDER-062 | 1 | ✅ ✅ |  |
| L2-EN-EARLY-062 | 1 | ✅ ✅ |  |
| L2-EN-ORDER-062 | 1 | ✅ ✅ |  |
| L2-JA-EARLY5-062 | 1 | ✅ ✅ |  |
| L2-JA-NEG-062 | 1 | ✅ ✅ |  |
| L2-EN-NEG-062 | 1 | ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-COND-057 | 1/1 | ✅ (予備) |
| L2-EN-COND-057 | 1/1 | ✅ (予備) |
| L2-JA-ROUTE-059 | 1/1 | ✅ (予備) |
| L2-JA-TIME-059 | 1/1 | ✅ (予備) |
| L2-EN-ROUTE-059 | 1/1 | ✅ (予備) |
| L2-EN-TIME-059 | 1/1 | ✅ (予備) |
| L2-JA-EARLY-062 | 1/1 | ✅ (予備) |
| L2-JA-ORDER-062 | 1/1 | ✅ (予備) |
| L2-EN-EARLY-062 | 1/1 | ✅ (予備) |
| L2-EN-ORDER-062 | 1/1 | ✅ (予備) |
| L2-JA-EARLY5-062 | 1/1 | ✅ (予備) |
| L2-JA-NEG-062 | 1/1 | ✅ (予備) |
| L2-EN-NEG-062 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| negation | 2/2 (100.0%) |
| plan57 | 2/2 (100.0%) |
| plan59 | 4/4 (100.0%) |
| plan62 | 7/7 (100.0%) |

## 失敗した手

