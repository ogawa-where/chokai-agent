# 対話評価 time004-fix

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-21T12:22:54.435216+09:00", "runs": 3, "timeout": 120, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-EN-TIME-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-004 | 2 | ✅ ✅ ✅ |  |
| L2-EN-TIME-004 | 3 | ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-EN-TIME-004 | 3/3 | ✅ |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| counts_not_times | 1/1 (100.0%) |
| english | 1/1 (100.0%) |
| time_phrase | 1/1 (100.0%) |

## 失敗した手

