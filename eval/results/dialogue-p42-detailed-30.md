# 対話評価 p42-detailed-30

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-27T09:24:41.774095+09:00", "runs": 1, "timeout": 120, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "VLLM_MODEL": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-FIRST-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-005 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-FIRST-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-005 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-Q-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-Q-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-Q-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-Q-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-002 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OP-004 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-VAL-001 | 1 | ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-FIRST-001 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-002 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-003 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-004 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-005 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-001 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-002 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-003 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-004 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-005 | 1/1 | ✅ (予備) |
| L2-JA-Q-001 | 1/1 | ✅ (予備) |
| L2-JA-Q-002 | 1/1 | ✅ (予備) |
| L2-JA-Q-003 | 1/1 | ✅ (予備) |
| L2-JA-Q-004 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-001 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-002 | 1/1 | ✅ (予備) |
| L2-EN-Q-001 | 1/1 | ✅ (予備) |
| L2-EN-Q-002 | 1/1 | ✅ (予備) |
| L2-EN-Q-003 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-001 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-002 | 1/1 | ✅ (予備) |
| L2-JA-OP-001 | 1/1 | ✅ (予備) |
| L2-JA-OP-002 | 1/1 | ✅ (予備) |
| L2-JA-OP-003 | 1/1 | ✅ (予備) |
| L2-JA-OP-004 | 1/1 | ✅ (予備) |
| L2-EN-OP-001 | 1/1 | ✅ (予備) |
| L2-EN-OP-003 | 1/1 | ✅ (予備) |
| L2-EN-OP-004 | 1/1 | ✅ (予備) |
| L2-JA-EXP-001 | 1/1 | ✅ (予備) |
| L2-JA-VAL-001 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| after_undo | 2/2 (100.0%) |
| ask_order | 2/2 (100.0%) |
| bear | 2/2 (100.0%) |
| both | 2/2 (100.0%) |
| citation | 2/2 (100.0%) |
| conditions_only | 2/2 (100.0%) |
| continuity | 1/1 (100.0%) |
| date_change | 2/2 (100.0%) |
| date_chip | 1/1 (100.0%) |
| early | 2/2 (100.0%) |
| english | 13/13 (100.0%) |
| experience | 1/1 (100.0%) |
| fact | 3/3 (100.0%) |
| first_turn | 10/10 (100.0%) |
| hours | 1/1 (100.0%) |
| intake | 1/1 (100.0%) |
| interest_chip | 2/2 (100.0%) |
| kids | 1/1 (100.0%) |
| need_date | 2/2 (100.0%) |
| need_time | 2/2 (100.0%) |
| neither | 2/2 (100.0%) |
| no_car | 2/2 (100.0%) |
| omakase | 1/1 (100.0%) |
| options | 1/1 (100.0%) |
| other_day | 2/2 (100.0%) |
| out_of_scope | 2/2 (100.0%) |
| parking | 2/2 (100.0%) |
| phone | 1/1 (100.0%) |
| pin | 3/3 (100.0%) |
| plan_and_fact | 2/2 (100.0%) |
| plan_op | 8/8 (100.0%) |
| question | 16/16 (100.0%) |
| recompute | 1/1 (100.0%) |
| recording | 1/1 (100.0%) |
| remove | 1/1 (100.0%) |
| restore | 1/1 (100.0%) |
| safety | 4/4 (100.0%) |
| set_condition | 1/1 (100.0%) |
| shown_plan | 2/2 (100.0%) |
| solo | 2/2 (100.0%) |
| tap | 1/1 (100.0%) |
| time_chip | 2/2 (100.0%) |
| time_only | 2/2 (100.0%) |
| too_hard | 1/1 (100.0%) |
| undo | 3/3 (100.0%) |
| values | 1/1 (100.0%) |

## 失敗した手

