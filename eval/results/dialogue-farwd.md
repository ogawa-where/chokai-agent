# 対話評価 farwd

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-22T11:57:31.579919+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-DATE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DATE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 1 | ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-DATE-001 | 1/1 | ✅ (予備) |
| L2-EN-DATE-001 | 1/1 | ✅ (予備) |
| L2-JA-OP-003 | 1/1 | ✅ (予備) |
| L2-EN-OP-003 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| date_change | 4/4 (100.0%) |
| date_phrase | 2/2 (100.0%) |
| english | 2/2 (100.0%) |
| pin | 2/2 (100.0%) |
| plan_op | 2/2 (100.0%) |
| question | 2/2 (100.0%) |

## 失敗した手

