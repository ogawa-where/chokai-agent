# 対話評価 p54-c5-flaky

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-28T09:25:57.956370+09:00", "runs": 2, "timeout": 300.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-DATE-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-EDIT-001 | 1 | ✅ ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-EDIT-001 | 2 | ✅ ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-EDIT-002 | 1 | ✅ ❌ ✅ | answer.regex: expected='already in your plan' |
| L2-EN-EDIT-002 | 2 | ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-DATE-002 | 2/2 | ✅ (予備) |
| L2-JA-EDIT-001 | 2/2 | ✅ (予備) |
| L2-EN-EDIT-002 | 1/2 | ❌ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| continuity | 1/1 (100.0%) |
| coreference | 0/1 (0.0%) |
| date_phrase | 1/1 (100.0%) |
| english | 0/1 (0.0%) |
| evening | 1/1 (100.0%) |
| plan_edit | 1/2 (50.0%) |
| question | 1/1 (100.0%) |
| weekend | 1/1 (100.0%) |

## 失敗した手

- L2-EN-EDIT-002 run=1 turn=2: answer.regex: expected='already in your plan'
