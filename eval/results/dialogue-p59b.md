# 対話評価 p59b

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T02:32:44.960827+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EDIT-001 | 1 | ✅ ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-EDIT-CTX-001 | 1 | ✅ ✅ ✅ ❌ ✅ ✅ ✅ ✅ ✅ ✅ | plan.has_activity: expected='ACT-0802' |
| L2-EN-EDIT-CTX-001 | 1 | ✅ ✅ ✅ ❌ ✅ ✅ ✅ ✅ ✅ ✅ | plan.has_activity: expected='ACT-0802' |
| L2-JA-EDIT-008 | 1 | ✅ ✅ |  |
| L2-JA-EDIT-013 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-EDIT-004 | 1 | ✅ ✅ |  |
| L2-EN-EDIT-006 | 1 | ✅ ✅ |  |
| L2-EN-EDIT-008 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-COND-057 | 1 | ✅ ✅ |  |
| L2-EN-COND-057 | 1 | ✅ ✅ |  |
| L2-JA-ROUTE-059 | 1 | ✅ ✅ |  |
| L2-JA-TIME-059 | 1 | ✅ ❌ | plan.start_changed_prev: expected=True |
| L2-JA-MORE-059 | 1 | ✅ ❌ | plan.activities_gt_prev: expected=True |
| L2-EN-ROUTE-059 | 1 | ✅ ✅ |  |
| L2-EN-TIME-059 | 1 | ✅ ❌ | plan.start_changed_prev: expected=True |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-PARTY-002 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-004 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-002 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-004 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-001 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-002 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-001 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-002 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-001 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-CTX-001 | 0/1 | ❌ (予備) |
| L2-EN-EDIT-CTX-001 | 0/1 | ❌ (予備) |
| L2-JA-EDIT-008 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-013 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-004 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-006 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-008 | 1/1 | ✅ (予備) |
| L2-JA-COND-057 | 1/1 | ✅ (予備) |
| L2-EN-COND-057 | 1/1 | ✅ (予備) |
| L2-JA-ROUTE-059 | 1/1 | ✅ (予備) |
| L2-JA-TIME-059 | 0/1 | ❌ (予備) |
| L2-JA-MORE-059 | 0/1 | ❌ (予備) |
| L2-EN-ROUTE-059 | 1/1 | ✅ (予備) |
| L2-EN-TIME-059 | 0/1 | ❌ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| age75 | 2/2 (100.0%) |
| bear | 2/2 (100.0%) |
| context | 0/2 (0.0%) |
| continuity | 1/1 (100.0%) |
| early | 2/2 (100.0%) |
| effort | 2/2 (100.0%) |
| end_lunch_repeat | 1/1 (100.0%) |
| english | 4/4 (100.0%) |
| evening | 1/1 (100.0%) |
| fewer | 1/1 (100.0%) |
| more_evening | 1/1 (100.0%) |
| move_times | 1/1 (100.0%) |
| party | 4/4 (100.0%) |
| plan52 | 5/5 (100.0%) |
| plan57 | 2/2 (100.0%) |
| plan59 | 2/5 (40.0%) |
| plan_edit | 6/8 (75.0%) |
| question | 6/6 (100.0%) |
| remove_position | 1/1 (100.0%) |
| researcher_session | 0/2 (0.0%) |
| safety | 8/8 (100.0%) |
| solo | 2/2 (100.0%) |
| wheelchair | 2/2 (100.0%) |

## 失敗した手

- L2-JA-EDIT-CTX-001 run=1 turn=4: plan.has_activity: expected='ACT-0802'
- L2-EN-EDIT-CTX-001 run=1 turn=4: plan.has_activity: expected='ACT-0802'
- L2-JA-TIME-059 run=1 turn=2: plan.start_changed_prev: expected=True
- L2-JA-TIME-059 run=1 turn=2: answer.regex: expected='出発|8:00|8時'
- L2-JA-TIME-059 run=1 turn=2: plan.start: expected=480
- L2-JA-MORE-059 run=1 turn=2: plan.activities_gt_prev: expected=True
- L2-EN-TIME-059 run=1 turn=2: plan.start_changed_prev: expected=True
- L2-EN-TIME-059 run=1 turn=2: answer.regex: expected='leave|depart|start|Start|8:00|8 am'
- L2-EN-TIME-059 run=1 turn=2: plan.start: expected=480
