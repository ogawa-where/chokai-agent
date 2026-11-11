# 対話評価 p42-fast-30

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-27T09:48:45.023733+09:00", "runs": 1, "timeout": 120, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm-fast:8000/v1", "vllm_model": "cyankiwi/Qwen3.5-9B-AWQ-4bit", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm-fast:8000/v1", "VLLM_MODEL": "cyankiwi/Qwen3.5-9B-AWQ-4bit", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-FIRST-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-003 | 1 | ✅ ❌ ✅ | no_rebuild: expected=True |
| L2-JA-FIRST-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-005 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-001 | 1 | ✅ ✅ ✅ ❌ ✅ | answer.regex: expected='21[:：]?30/9:30' |
| L2-EN-FIRST-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-005 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-001 | 1 | ❌ ✅ ✅ | plan.status: expected='ok' |
| L2-JA-Q-002 | 1 | ❌ ✅ ✅ | plan.status: expected='ok' |
| L2-JA-Q-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-Q-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-002 | 1 | ✅ ❌ ✅ | plan.status: expected='ok' |
| L2-EN-Q-001 | 1 | ❌ ❌ ✅ | plan.status: expected='ok' |
| L2-EN-Q-002 | 1 | ✅ ❌ ✅ | answer.regex: expected='21[:：]?30/9:30' |
| L2-EN-Q-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-002 | 1 | ✅ ❌ ✅ | plan.status: expected='ok' |
| L2-JA-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-002 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OP-004 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-001 | 1 | ❌ ❌ ❌ | plan.status: expected='need_experience' |
| L2-JA-VAL-001 | 1 | ❌ ❌ | plan.status: expected='need_date' |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-FIRST-001 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-002 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-003 | 0/1 | ❌ (予備) |
| L2-JA-FIRST-004 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-005 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-001 | 0/1 | ❌ (予備) |
| L2-EN-FIRST-002 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-003 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-004 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-005 | 1/1 | ✅ (予備) |
| L2-JA-Q-001 | 0/1 | ❌ (予備) |
| L2-JA-Q-002 | 0/1 | ❌ (予備) |
| L2-JA-Q-003 | 1/1 | ✅ (予備) |
| L2-JA-Q-004 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-001 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-002 | 0/1 | ❌ (予備) |
| L2-EN-Q-001 | 0/1 | ❌ (予備) |
| L2-EN-Q-002 | 0/1 | ❌ (予備) |
| L2-EN-Q-003 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-001 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-002 | 0/1 | ❌ (予備) |
| L2-JA-OP-001 | 1/1 | ✅ (予備) |
| L2-JA-OP-002 | 1/1 | ✅ (予備) |
| L2-JA-OP-003 | 1/1 | ✅ (予備) |
| L2-JA-OP-004 | 1/1 | ✅ (予備) |
| L2-EN-OP-001 | 1/1 | ✅ (予備) |
| L2-EN-OP-003 | 1/1 | ✅ (予備) |
| L2-EN-OP-004 | 1/1 | ✅ (予備) |
| L2-JA-EXP-001 | 0/1 | ❌ (予備) |
| L2-JA-VAL-001 | 0/1 | ❌ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| after_undo | 2/2 (100.0%) |
| ask_order | 2/2 (100.0%) |
| bear | 2/2 (100.0%) |
| both | 1/2 (50.0%) |
| citation | 0/2 (0.0%) |
| conditions_only | 2/2 (100.0%) |
| continuity | 0/1 (0.0%) |
| date_change | 2/2 (100.0%) |
| date_chip | 1/1 (100.0%) |
| early | 0/2 (0.0%) |
| english | 9/13 (69.2%) |
| experience | 0/1 (0.0%) |
| fact | 0/3 (0.0%) |
| first_turn | 8/10 (80.0%) |
| hours | 0/1 (0.0%) |
| intake | 0/1 (0.0%) |
| interest_chip | 2/2 (100.0%) |
| kids | 1/1 (100.0%) |
| need_date | 2/2 (100.0%) |
| need_time | 1/2 (50.0%) |
| neither | 2/2 (100.0%) |
| no_car | 2/2 (100.0%) |
| omakase | 0/1 (0.0%) |
| options | 0/1 (0.0%) |
| other_day | 1/2 (50.0%) |
| out_of_scope | 2/2 (100.0%) |
| parking | 0/2 (0.0%) |
| phone | 0/1 (0.0%) |
| pin | 3/3 (100.0%) |
| plan_and_fact | 1/2 (50.0%) |
| plan_op | 8/8 (100.0%) |
| question | 9/16 (56.2%) |
| recompute | 1/1 (100.0%) |
| recording | 0/1 (0.0%) |
| remove | 1/1 (100.0%) |
| restore | 1/1 (100.0%) |
| safety | 2/4 (50.0%) |
| set_condition | 1/1 (100.0%) |
| shown_plan | 2/2 (100.0%) |
| solo | 0/2 (0.0%) |
| tap | 0/1 (0.0%) |
| time_chip | 2/2 (100.0%) |
| time_only | 2/2 (100.0%) |
| too_hard | 1/1 (100.0%) |
| undo | 3/3 (100.0%) |
| values | 0/1 (0.0%) |

## 失敗した手

- L2-JA-FIRST-003 run=1 turn=2: no_rebuild: expected=True
- L2-EN-FIRST-001 run=1 turn=4: answer.regex: expected='21[:：]?30|9:30'
- L2-JA-Q-001 run=1 turn=1: plan.status: expected='ok'
- L2-JA-Q-001 run=1 turn=1: plan.date: expected='+2'
- L2-JA-Q-002 run=1 turn=1: plan.status: expected='ok'
- L2-JA-Q-002 run=1 turn=1: plan.date: expected='+2'
- L2-JA-SAFE-002 run=1 turn=2: plan.status: expected='ok'
- L2-JA-SAFE-002 run=1 turn=2: plan.date: expected='+2'
- L2-EN-Q-001 run=1 turn=1: plan.status: expected='ok'
- L2-EN-Q-001 run=1 turn=1: plan.date: expected='+2'
- L2-EN-Q-001 run=1 turn=2: answer.regex: expected='21'
- L2-EN-Q-002 run=1 turn=2: answer.regex: expected='21[:：]?30|9:30'
- L2-EN-SAFE-002 run=1 turn=2: plan.status: expected='ok'
- L2-EN-SAFE-002 run=1 turn=2: plan.date: expected='+2'
- L2-JA-EXP-001 run=1 turn=1: plan.status: expected='need_experience'
- L2-JA-EXP-001 run=1 turn=1: plan.question_kind: expected='experience'
- L2-JA-EXP-001 run=1 turn=1: plan.options_min: expected=3
- L2-JA-EXP-001 run=1 turn=1: answer.regex: expected='お好き'
- L2-JA-EXP-001 run=1 turn=1: event.kind_logged: expected='options_shown'
- L2-JA-EXP-001 run=1 turn=2: plan.status: expected='need_date'
- L2-JA-EXP-001 run=1 turn=2: plan.notes_regex: expected='ですね'
- L2-JA-EXP-001 run=1 turn=2: event.kind_logged: expected='option_chosen'
- L2-JA-EXP-001 run=1 turn=2: KeyError: 'options'
- L2-JA-EXP-001 run=1 turn=3: plan.pinned_any: $prev に対応する直前の参照がありません
- L2-JA-VAL-001 run=1 turn=1: plan.status: expected='need_date'
- L2-JA-VAL-001 run=1 turn=2: plan.status: expected='ok'
- L2-JA-VAL-001 run=1 turn=2: plan.date: expected='+2'
- L2-JA-VAL-001 run=1 turn=2: plan.slots_min: expected=1
- L2-JA-VAL-001 run=1 turn=2: answer.regex: expected='大事に|から、.+へ'
