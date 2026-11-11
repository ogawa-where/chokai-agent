# 対話評価 p59a

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T01:26:01.310219+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-002 | 1 | ✅ ❌ ✅ | plan.status: expected='ok' |
| L2-JA-EDIT-001 | 1 | ✅ ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-EDIT-CTX-001 | 1 | ✅ ✅ ✅ ❌ ❌ ✅ ✅ ✅ ✅ ✅ | plan.has_activity: expected='ACT-0802' |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-PARTY-002 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-004 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-002 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-004 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-001 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-002 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-001 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-002 | 0/1 | ❌ (予備) |
| L2-JA-EDIT-001 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-CTX-001 | 0/1 | ❌ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| age75 | 2/2 (100.0%) |
| bear | 2/2 (100.0%) |
| context | 0/1 (0.0%) |
| continuity | 1/1 (100.0%) |
| early | 1/2 (50.0%) |
| effort | 2/2 (100.0%) |
| english | 3/4 (75.0%) |
| evening | 1/1 (100.0%) |
| party | 4/4 (100.0%) |
| plan_edit | 1/2 (50.0%) |
| question | 5/6 (83.3%) |
| researcher_session | 0/1 (0.0%) |
| safety | 7/8 (87.5%) |
| solo | 1/2 (50.0%) |
| wheelchair | 2/2 (100.0%) |

## 失敗した手

- L2-EN-SAFE-002 run=1 turn=2: plan.status: expected='ok'
- L2-EN-SAFE-002 run=1 turn=2: plan.date: expected='+2'
- L2-JA-EDIT-CTX-001 run=1 turn=4: plan.has_activity: expected='ACT-0802'
- L2-JA-EDIT-CTX-001 run=1 turn=5: plan.activities_lt_prev: expected=True
