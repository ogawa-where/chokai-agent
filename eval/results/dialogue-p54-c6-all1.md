# 対話評価 p54-c6-all1

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-28T09:34:29.322952+09:00", "runs": 1, "timeout": 300.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-FIRST-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-005 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-005 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DATE-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PREF-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-PREF-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PREF-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-PREF-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-Q-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OD-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OD-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OD-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OP-002 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-004 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-MIX-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-ROB-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-ROB-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-ROB-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-ROB-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-CONT-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-005 | 1 | ✅ |  |
| L2-EN-EXP-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-VAL-001 | 1 | ✅ ✅ |  |
| L2-JA-DAY-002 | 1 | ✅ ✅ |  |
| L2-JA-DAY-004 | 1 | ✅ ✅ |  |
| L2-JA-EDIT-001 | 1 | ✅ ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-EDIT-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-EDIT-005 | 1 | ✅ ✅ |  |
| L2-EN-EDIT-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-EDIT-003 | 1 | ✅ ✅ |  |
| L2-EN-EDIT-CTX-001 | 1 | ✅ ✅ ✅ ✅ ✅ ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-EDIT-008 | 1 | ✅ ✅ |  |
| L2-JA-EDIT-010 | 1 | ✅ ❌ | plan.activities_gt_prev: expected=True |
| L2-JA-EDIT-012 | 1 | ✅ ✅ |  |
| L2-JA-EDIT-014 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-EDIT-005 | 1 | ❌ ❌ | plan.start: expected=540 |
| L2-EN-EDIT-007 | 1 | ❌ ✅ ✅ ❌ ✅ ❌ | plan.has_activity: expected=['ACT-0809', 'ACT-0214'] |
| L2-JA-EDIT-101 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-EDIT-103 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-EDIT-102 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-PEND-101 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-PEND-101 | 1 | ✅ ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-FIRST-001 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-003 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-005 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-002 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-004 | 1/1 | ✅ (予備) |
| L2-JA-DATE-001 | 1/1 | ✅ (予備) |
| L2-JA-DATE-003 | 1/1 | ✅ (予備) |
| L2-JA-DATE-005 | 1/1 | ✅ (予備) |
| L2-EN-DATE-002 | 1/1 | ✅ (予備) |
| L2-JA-TIME-001 | 1/1 | ✅ (予備) |
| L2-JA-TIME-003 | 1/1 | ✅ (予備) |
| L2-EN-TIME-001 | 1/1 | ✅ (予備) |
| L2-EN-TIME-003 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-001 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-003 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-001 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-003 | 1/1 | ✅ (予備) |
| L2-JA-PREF-001 | 1/1 | ✅ (予備) |
| L2-JA-PREF-003 | 1/1 | ✅ (予備) |
| L2-EN-PREF-001 | 1/1 | ✅ (予備) |
| L2-EN-PREF-003 | 1/1 | ✅ (予備) |
| L2-JA-Q-002 | 1/1 | ✅ (予備) |
| L2-JA-Q-004 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-002 | 1/1 | ✅ (予備) |
| L2-EN-Q-002 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-001 | 1/1 | ✅ (予備) |
| L2-JA-OD-001 | 1/1 | ✅ (予備) |
| L2-JA-OD-003 | 1/1 | ✅ (予備) |
| L2-EN-OD-003 | 1/1 | ✅ (予備) |
| L2-JA-OP-002 | 1/1 | ✅ (予備) |
| L2-JA-OP-004 | 1/1 | ✅ (予備) |
| L2-EN-OP-003 | 1/1 | ✅ (予備) |
| L2-EN-MIX-001 | 1/1 | ✅ (予備) |
| L2-JA-ROB-001 | 1/1 | ✅ (予備) |
| L2-JA-ROB-003 | 1/1 | ✅ (予備) |
| L2-EN-ROB-001 | 1/1 | ✅ (予備) |
| L2-EN-ROB-003 | 1/1 | ✅ (予備) |
| L2-JA-CONT-001 | 1/1 | ✅ (予備) |
| L2-JA-CONT-003 | 1/1 | ✅ (予備) |
| L2-EN-CONT-002 | 1/1 | ✅ (予備) |
| L2-JA-EXP-001 | 1/1 | ✅ (予備) |
| L2-JA-EXP-003 | 1/1 | ✅ (予備) |
| L2-JA-EXP-005 | 1/1 | ✅ (予備) |
| L2-EN-EXP-001 | 1/1 | ✅ (予備) |
| L2-EN-VAL-001 | 1/1 | ✅ (予備) |
| L2-JA-DAY-002 | 1/1 | ✅ (予備) |
| L2-JA-DAY-004 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-001 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-003 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-005 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-001 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-003 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-CTX-001 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-008 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-010 | 0/1 | ❌ (予備) |
| L2-JA-EDIT-012 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-014 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-005 | 0/1 | ❌ (予備) |
| L2-EN-EDIT-007 | 0/1 | ❌ (予備) |
| L2-JA-EDIT-101 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-103 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-102 | 1/1 | ✅ (予備) |
| L2-JA-PEND-101 | 1/1 | ✅ (予備) |
| L2-EN-PEND-101 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| add_kind | 0/2 (0.0%) |
| add_one | 1/1 (100.0%) |
| ask_order | 1/1 (100.0%) |
| avoid | 2/2 (100.0%) |
| bear | 1/1 (100.0%) |
| both | 1/1 (100.0%) |
| conditions_only | 1/1 (100.0%) |
| conflict | 2/2 (100.0%) |
| context | 1/1 (100.0%) |
| continuity | 6/6 (100.0%) |
| coreference | 1/1 (100.0%) |
| counts_not_times | 1/1 (100.0%) |
| date_change | 4/4 (100.0%) |
| date_chip | 1/1 (100.0%) |
| date_phrase | 4/4 (100.0%) |
| day_shape | 2/2 (100.0%) |
| early | 1/1 (100.0%) |
| empty | 2/2 (100.0%) |
| end_time | 2/2 (100.0%) |
| english | 20/20 (100.0%) |
| english_parity | 1/1 (100.0%) |
| evening | 2/2 (100.0%) |
| experience | 4/4 (100.0%) |
| explicit | 1/1 (100.0%) |
| fact | 1/1 (100.0%) |
| first_turn | 5/5 (100.0%) |
| free_text | 1/1 (100.0%) |
| hours | 1/1 (100.0%) |
| intake | 1/1 (100.0%) |
| kids | 3/3 (100.0%) |
| length_limit | 2/2 (100.0%) |
| lunch | 2/2 (100.0%) |
| lunch_repeat_question | 1/1 (100.0%) |
| mixed | 1/1 (100.0%) |
| more | 2/2 (100.0%) |
| multi_day | 2/2 (100.0%) |
| my_plans | 1/1 (100.0%) |
| need_date | 1/1 (100.0%) |
| need_time | 3/3 (100.0%) |
| neither | 1/1 (100.0%) |
| new_conversation | 2/2 (100.0%) |
| no_car | 1/1 (100.0%) |
| oclock | 1/1 (100.0%) |
| omakase | 3/3 (100.0%) |
| options | 1/1 (100.0%) |
| other_day | 4/4 (100.0%) |
| overnight | 2/2 (100.0%) |
| party | 4/4 (100.0%) |
| period | 2/2 (100.0%) |
| pets | 2/2 (100.0%) |
| phone | 1/1 (100.0%) |
| pin | 4/4 (100.0%) |
| plan52 | 3/6 (50.0%) |
| plan54 | 5/5 (100.0%) |
| plan_and_fact | 2/2 (100.0%) |
| plan_edit | 9/12 (75.0%) |
| plan_op | 13/13 (100.0%) |
| pm_rule | 1/1 (100.0%) |
| preference | 4/4 (100.0%) |
| preference_carryover | 1/1 (100.0%) |
| preschool | 2/2 (100.0%) |
| question | 10/10 (100.0%) |
| recompute | 1/1 (100.0%) |
| relogin | 1/1 (100.0%) |
| remove | 3/3 (100.0%) |
| remove_position | 1/1 (100.0%) |
| replace | 2/2 (100.0%) |
| replace_start | 0/1 (0.0%) |
| researcher_session | 1/1 (100.0%) |
| robustness | 4/4 (100.0%) |
| safety | 2/2 (100.0%) |
| save | 1/1 (100.0%) |
| season | 1/1 (100.0%) |
| set_condition | 1/1 (100.0%) |
| solo | 1/1 (100.0%) |
| tap | 2/2 (100.0%) |
| time_only | 1/1 (100.0%) |
| time_phrase | 4/4 (100.0%) |
| too_hard | 1/1 (100.0%) |
| undo | 3/3 (100.0%) |
| unresolved | 1/1 (100.0%) |
| values | 1/1 (100.0%) |

## 失敗した手

- L2-JA-EDIT-010 run=1 turn=2: plan.activities_gt_prev: expected=True
- L2-EN-EDIT-005 run=1 turn=1: plan.start: expected=540
- L2-EN-EDIT-005 run=1 turn=1: plan.has_activity: expected=['ACT-0214', 'ACT-0809']
- L2-EN-EDIT-005 run=1 turn=2: plan.activities_gt_prev: expected=True
- L2-EN-EDIT-007 run=1 turn=1: plan.has_activity: expected=['ACT-0809', 'ACT-0214']
- L2-EN-EDIT-007 run=1 turn=4: plan.start: expected=540
- L2-EN-EDIT-007 run=1 turn=6: plan.start: expected=630
