# 対話評価 p67b

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-31T02:41:19.367930+09:00", "runs": 2, "timeout": 120, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-PARTY-067 | 1 | ✅ ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-PARTY-067 | 2 | ✅ ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-PARTY-067 | 1 | ✅ ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-PARTY-067 | 2 | ✅ ✅ ✅ ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-PARTY-067 | 2/2 | ✅ (予備) |
| L2-EN-PARTY-067 | 2/2 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| kids | 2/2 (100.0%) |
| party | 2/2 (100.0%) |
| plan67 | 2/2 (100.0%) |
| season | 2/2 (100.0%) |

## スキップ（合格数には含めない）


## 失敗した手

