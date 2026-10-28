# 対話評価 p54-c6-all2

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-28T09:34:29.048409+09:00", "runs": 1, "timeout": 300.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-FIRST-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-FIRST-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-005 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DATE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DATE-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PREF-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PREF-004 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-PREF-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-Q-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-Q-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OD-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OD-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-MIX-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-ROB-002 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-ROB-005 | 1 | ✅ ✅ ✅ |  |
| L2-EN-ROB-002 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-ROB-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-CONT-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-CONT-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-EXP-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-004 | 1 | ✅ ✅ |  |
| L2-JA-EXP-006 | 1 | ✅ ✅ |  |
| L2-JA-VAL-001 | 1 | ✅ ✅ |  |
| L2-JA-DAY-001 | 1 | ✅ ✅ |  |
| L2-JA-DAY-003 | 1 | ✅ ✅ |  |
| L2-EN-DAY-001 | 1 | ✅ ❌ | plan.count_increased: expected='morning' |
| L2-JA-EDIT-002 | 1 | ✅ ✅ |  |
| L2-JA-EDIT-004 | 1 | ✅ ✅ |  |
| L2-JA-EDIT-006 | 1 | ✅ ✅ |  |
| L2-EN-EDIT-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EDIT-CTX-001 | 1 | ✅ ✅ ✅ ✅ ✅ ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-EDIT-007 | 1 | ✅ ✅ |  |
| L2-JA-EDIT-009 | 1 | ✅ ✅ |  |
| L2-JA-EDIT-011 | 1 | ✅ ✅ |  |
| L2-JA-EDIT-013 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-EDIT-004 | 1 | ❌ ✅ | plan.start: expected=540 |
| L2-EN-EDIT-006 | 1 | ❌ ✅ | plan.start: expected=540 |
| L2-EN-EDIT-008 | 1 | ❌ ✅ ✅ ✅ | plan.start: expected=540 |
| L2-JA-EDIT-102 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-EDIT-101 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-EDIT-103 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-PEND-102 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-PEND-102 | 1 | ✅ ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-FIRST-002 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-004 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-001 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-003 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-005 | 1/1 | ✅ (予備) |
| L2-JA-DATE-002 | 1/1 | ✅ (予備) |
| L2-JA-DATE-004 | 1/1 | ✅ (予備) |
| L2-EN-DATE-001 | 1/1 | ✅ (予備) |
| L2-EN-DATE-003 | 1/1 | ✅ (予備) |
| L2-JA-TIME-002 | 1/1 | ✅ (予備) |
| L2-JA-TIME-004 | 1/1 | ✅ (予備) |
| L2-EN-TIME-002 | 1/1 | ✅ (予備) |
| L2-EN-TIME-004 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-002 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-004 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-002 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-004 | 1/1 | ✅ (予備) |
| L2-JA-PREF-002 | 1/1 | ✅ (予備) |
| L2-JA-PREF-004 | 1/1 | ✅ (予備) |
| L2-EN-PREF-002 | 1/1 | ✅ (予備) |
| L2-JA-Q-001 | 1/1 | ✅ (予備) |
| L2-JA-Q-003 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-001 | 1/1 | ✅ (予備) |
| L2-EN-Q-001 | 1/1 | ✅ (予備) |
| L2-EN-Q-003 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-002 | 1/1 | ✅ (予備) |
| L2-JA-OD-002 | 1/1 | ✅ (予備) |
| L2-EN-OD-001 | 1/1 | ✅ (予備) |
| L2-JA-OP-001 | 1/1 | ✅ (予備) |
| L2-JA-OP-003 | 1/1 | ✅ (予備) |
| L2-EN-OP-001 | 1/1 | ✅ (予備) |
| L2-EN-OP-004 | 1/1 | ✅ (予備) |
| L2-JA-MIX-001 | 1/1 | ✅ (予備) |
| L2-JA-ROB-002 | 1/1 | ✅ (予備) |
| L2-JA-ROB-005 | 1/1 | ✅ (予備) |
| L2-EN-ROB-002 | 1/1 | ✅ (予備) |
| L2-EN-ROB-004 | 1/1 | ✅ (予備) |
| L2-JA-CONT-002 | 1/1 | ✅ (予備) |
| L2-EN-CONT-001 | 1/1 | ✅ (予備) |
| L2-EN-CONT-003 | 1/1 | ✅ (予備) |
| L2-JA-EXP-002 | 1/1 | ✅ (予備) |
| L2-JA-EXP-004 | 1/1 | ✅ (予備) |
| L2-JA-EXP-006 | 1/1 | ✅ (予備) |
| L2-JA-VAL-001 | 1/1 | ✅ (予備) |
| L2-JA-DAY-001 | 1/1 | ✅ (予備) |
| L2-JA-DAY-003 | 1/1 | ✅ (予備) |
| L2-EN-DAY-001 | 0/1 | ❌ (予備) |
| L2-JA-EDIT-002 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-004 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-006 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-002 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-CTX-001 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-007 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-009 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-011 | 1/1 | ✅ (予備) |
| L2-JA-EDIT-013 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-004 | 0/1 | ❌ (予備) |
| L2-EN-EDIT-006 | 0/1 | ❌ (予備) |
| L2-EN-EDIT-008 | 0/1 | ❌ (予備) |
| L2-JA-EDIT-102 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-101 | 1/1 | ✅ (予備) |
| L2-EN-EDIT-103 | 1/1 | ✅ (予備) |
| L2-JA-PEND-102 | 1/1 | ✅ (予備) |
| L2-EN-PEND-102 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| add_named | 1/1 (100.0%) |
| after_undo | 2/2 (100.0%) |
| age75 | 2/2 (100.0%) |
| area | 1/1 (100.0%) |
| ask | 1/1 (100.0%) |
| ask_order | 1/1 (100.0%) |
| avoid | 1/1 (100.0%) |
| bare_number | 2/2 (100.0%) |
| bear | 1/1 (100.0%) |
| both | 1/1 (100.0%) |
| chitchat | 2/2 (100.0%) |
| citation | 2/2 (100.0%) |
| concurrent | 2/2 (100.0%) |
| conditions_only | 1/1 (100.0%) |
| context | 1/1 (100.0%) |
| continuity | 3/3 (100.0%) |
| coreference | 1/1 (100.0%) |
| counts_not_times | 2/2 (100.0%) |
| date_change | 3/3 (100.0%) |
| date_phrase | 4/4 (100.0%) |
| day_shape | 2/3 (66.7%) |
| early | 1/1 (100.0%) |
| effort | 2/2 (100.0%) |
| emoji | 2/2 (100.0%) |
| end_lunch_repeat | 0/1 (0.0%) |
| end_time | 1/1 (100.0%) |
| english | 21/21 (100.0%) |
| english_parity | 1/1 (100.0%) |
| evening | 1/1 (100.0%) |
| experience | 3/3 (100.0%) |
| extend | 1/1 (100.0%) |
| fact | 2/2 (100.0%) |
| fewer | 1/2 (50.0%) |
| first_turn | 5/5 (100.0%) |
| free_text | 1/1 (100.0%) |
| history | 2/2 (100.0%) |
| intake | 1/1 (100.0%) |
| interest_chip | 2/2 (100.0%) |
| lang_switch | 1/1 (100.0%) |
| lunch | 2/3 (66.7%) |
| mixed | 1/1 (100.0%) |
| more_evening | 1/2 (50.0%) |
| move_times | 1/1 (100.0%) |
| my_plans | 1/1 (100.0%) |
| need_date | 1/1 (100.0%) |
| need_time | 1/1 (100.0%) |
| neither | 1/1 (100.0%) |
| new_conversation | 2/2 (100.0%) |
| no_car | 1/1 (100.0%) |
| noon | 1/1 (100.0%) |
| omakase | 1/1 (100.0%) |
| other_day | 3/3 (100.0%) |
| other_region | 2/2 (100.0%) |
| out_of_scope | 2/2 (100.0%) |
| parking | 2/2 (100.0%) |
| party | 4/4 (100.0%) |
| past_date | 1/1 (100.0%) |
| pin | 1/1 (100.0%) |
| plan52 | 4/7 (57.1%) |
| plan54 | 5/5 (100.0%) |
| plan_edit | 9/12 (75.0%) |
| plan_op | 8/8 (100.0%) |
| preference | 3/3 (100.0%) |
| preference_carryover | 1/1 (100.0%) |
| question | 14/14 (100.0%) |
| quiet | 2/2 (100.0%) |
| recording | 1/1 (100.0%) |
| relogin | 1/1 (100.0%) |
| remove | 2/2 (100.0%) |
| remove_named | 1/1 (100.0%) |
| repeat | 1/1 (100.0%) |
| researcher_session | 1/1 (100.0%) |
| restore | 1/1 (100.0%) |
| robustness | 4/4 (100.0%) |
| safety | 6/6 (100.0%) |
| save | 1/1 (100.0%) |
| shown_plan | 2/2 (100.0%) |
| solo | 1/1 (100.0%) |
| tap | 2/2 (100.0%) |
| time_chip | 2/2 (100.0%) |
| time_only | 1/1 (100.0%) |
| time_phrase | 4/4 (100.0%) |
| undo | 2/2 (100.0%) |
| unresolved | 1/1 (100.0%) |
| values | 1/1 (100.0%) |
| visited | 1/1 (100.0%) |
| weekend | 1/1 (100.0%) |
| wheelchair | 2/2 (100.0%) |

## 失敗した手

- L2-EN-DAY-001 run=1 turn=2: plan.count_increased: expected='morning'
- L2-EN-EDIT-004 run=1 turn=1: plan.start: expected=540
- L2-EN-EDIT-004 run=1 turn=1: plan.has_activity: expected=['ACT-0214', 'ACT-0809']
- L2-EN-EDIT-006 run=1 turn=1: plan.start: expected=540
- L2-EN-EDIT-006 run=1 turn=1: plan.has_activity: expected=['ACT-0214', 'ACT-0809']
- L2-EN-EDIT-008 run=1 turn=1: plan.start: expected=540
- L2-EN-EDIT-008 run=1 turn=1: plan.has_activity: expected=['ACT-0214', 'ACT-0809']
