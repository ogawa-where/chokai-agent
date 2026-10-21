# 対話評価 timephrase-fix

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-21T12:25:08.507693+09:00", "runs": 1, "timeout": 120, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-TIME-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-004 | 1 | ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-TIME-001 | 1/1 | ✅ (予備) |
| L2-JA-TIME-002 | 1/1 | ✅ (予備) |
| L2-JA-TIME-003 | 1/1 | ✅ (予備) |
| L2-JA-TIME-004 | 1/1 | ✅ (予備) |
| L2-EN-TIME-001 | 1/1 | ✅ (予備) |
| L2-EN-TIME-002 | 1/1 | ✅ (予備) |
| L2-EN-TIME-003 | 1/1 | ✅ (予備) |
| L2-EN-TIME-004 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| bare_number | 2/2 (100.0%) |
| counts_not_times | 3/3 (100.0%) |
| end_time | 3/3 (100.0%) |
| english | 4/4 (100.0%) |
| noon | 1/1 (100.0%) |
| oclock | 1/1 (100.0%) |
| plan_op | 1/1 (100.0%) |
| pm_rule | 1/1 (100.0%) |
| time_phrase | 8/8 (100.0%) |

## 失敗した手

