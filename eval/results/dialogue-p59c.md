# 対話評価 p59c

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T02:57:07.024919+09:00", "runs": 2, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-ROUTE-059 | 1 | ✅ ✅ |  |
| L2-JA-ROUTE-059 | 2 | ✅ ✅ |  |
| L2-JA-TIME-059 | 1 | ✅ ✅ |  |
| L2-JA-TIME-059 | 2 | ✅ ✅ |  |
| L2-JA-MORE-059 | 1 | ✅ ✅ |  |
| L2-JA-MORE-059 | 2 | ✅ ✅ |  |
| L2-EN-ROUTE-059 | 1 | ✅ ✅ |  |
| L2-EN-ROUTE-059 | 2 | ✅ ✅ |  |
| L2-EN-TIME-059 | 1 | ✅ ❌ | plan.activities_same_prev: expected=True |
| L2-EN-TIME-059 | 2 | ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-ROUTE-059 | 2/2 | ✅ (予備) |
| L2-JA-TIME-059 | 2/2 | ✅ (予備) |
| L2-JA-MORE-059 | 2/2 | ✅ (予備) |
| L2-EN-ROUTE-059 | 2/2 | ✅ (予備) |
| L2-EN-TIME-059 | 1/2 | ❌ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| plan59 | 4/5 (80.0%) |

## 失敗した手

- L2-EN-TIME-059 run=1 turn=2: plan.activities_same_prev: expected=True
