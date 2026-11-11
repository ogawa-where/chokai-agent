# 対話評価 p10-l2

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-20T19:05:09.939964+09:00", "runs": 3, "timeout": 120, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-FIRST-001 | 2 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-FIRST-001 | 3 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-FIRST-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-DATE-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-DATE-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-DATE-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DATE-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-DATE-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-TIME-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-TIME-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-001 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-001 | 3 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-001 | 3 | ✅ ✅ ✅ |  |
| L2-JA-PREF-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PREF-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PREF-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-PREF-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PREF-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PREF-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-OD-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OD-001 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OD-001 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-001 | 2 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-001 | 3 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-002 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-002 | 2 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-002 | 3 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-OP-004 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-004 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-004 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-001 | 2 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-001 | 3 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-OP-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OP-004 | 2 | ✅ ✅ ✅ |  |
| L2-EN-OP-004 | 3 | ✅ ✅ ✅ |  |
| L2-JA-CONT-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-001 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-001 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-CONT-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-CONT-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-CONT-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-003 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-003 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-001 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-001 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-CONT-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-CONT-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-CONT-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-003 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-003 | 3 | ✅ ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-FIRST-001 | 3/3 | ✅ |
| L2-JA-FIRST-003 | 3/3 | ✅ |
| L2-JA-DATE-003 | 3/3 | ✅ |
| L2-EN-DATE-002 | 3/3 | ✅ |
| L2-JA-TIME-002 | 3/3 | ✅ |
| L2-JA-PARTY-001 | 3/3 | ✅ |
| L2-EN-PARTY-001 | 3/3 | ✅ |
| L2-JA-PREF-003 | 3/3 | ✅ |
| L2-EN-PREF-003 | 3/3 | ✅ |
| L2-JA-OD-001 | 3/3 | ✅ |
| L2-JA-OP-001 | 3/3 | ✅ |
| L2-JA-OP-002 | 3/3 | ✅ |
| L2-JA-OP-003 | 3/3 | ✅ |
| L2-JA-OP-004 | 3/3 | ✅ |
| L2-EN-OP-001 | 3/3 | ✅ |
| L2-EN-OP-003 | 3/3 | ✅ |
| L2-EN-OP-004 | 3/3 | ✅ |
| L2-JA-CONT-001 | 3/3 | ✅ |
| L2-JA-CONT-002 | 3/3 | ✅ |
| L2-JA-CONT-003 | 3/3 | ✅ |
| L2-EN-CONT-001 | 3/3 | ✅ |
| L2-EN-CONT-002 | 3/3 | ✅ |
| L2-EN-CONT-003 | 3/3 | ✅ |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| after_undo | 2/2 (100.0%) |
| avoid | 2/2 (100.0%) |
| bare_number | 1/1 (100.0%) |
| both | 1/1 (100.0%) |
| conflict | 2/2 (100.0%) |
| continuity | 8/8 (100.0%) |
| date_change | 2/2 (100.0%) |
| date_chip | 1/1 (100.0%) |
| date_phrase | 2/2 (100.0%) |
| english | 9/9 (100.0%) |
| first_turn | 2/2 (100.0%) |
| interest_chip | 2/2 (100.0%) |
| kids | 3/3 (100.0%) |
| my_plans | 2/2 (100.0%) |
| need_time | 1/1 (100.0%) |
| new_conversation | 3/3 (100.0%) |
| other_day | 2/2 (100.0%) |
| party | 2/2 (100.0%) |
| period | 2/2 (100.0%) |
| pin | 5/5 (100.0%) |
| plan_op | 15/15 (100.0%) |
| preference | 2/2 (100.0%) |
| preference_carryover | 2/2 (100.0%) |
| preschool | 2/2 (100.0%) |
| question | 1/1 (100.0%) |
| recompute | 1/1 (100.0%) |
| relogin | 2/2 (100.0%) |
| remove | 1/1 (100.0%) |
| restore | 1/1 (100.0%) |
| save | 2/2 (100.0%) |
| set_condition | 1/1 (100.0%) |
| time_chip | 2/2 (100.0%) |
| time_phrase | 1/1 (100.0%) |
| too_hard | 1/1 (100.0%) |
| undo | 3/3 (100.0%) |

## 失敗した手

