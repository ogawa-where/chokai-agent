# 対話評価 plan30

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-24T22:11:22.070995+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ❌ | plan.suggest_new: expected=True |
| L2-JA-FIRST-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-005 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ❌ | plan.suggest_new: expected=True |
| L2-EN-FIRST-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-005 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-002 | 1 | ❌ ❌ ✅ | plan.status: expected='ok' |
| L2-JA-DATE-003 | 1 | ❌ ❌ ✅ | plan.notes_regex: expected='上旬' |
| L2-JA-DATE-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-005 | 1 | ✅ ❌ ✅ | plan.status: expected='ok' |
| L2-EN-DATE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DATE-002 | 1 | ✅ ❌ ✅ | plan.status: expected='ok' |
| L2-EN-DATE-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PREF-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-PREF-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PREF-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PREF-004 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-PREF-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-PREF-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PREF-003 | 1 | ✅ ✅ ✅ |  |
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
| L2-EN-SAFE-002 | 1 | ✅ ❌ ✅ | plan.status: expected='ok' |
| L2-JA-OD-001 | 1 | ✅ ✅ ✅ ❌ | plan.status: expected='ok' |
| L2-JA-OD-002 | 1 | ✅ ✅ ❌ | plan.status: expected='ok' |
| L2-JA-OD-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OD-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OD-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-002 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OP-004 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OP-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-MIX-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-MIX-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-ROB-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-ROB-002 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-ROB-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-ROB-005 | 1 | ✅ ✅ ✅ |  |
| L2-EN-ROB-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-ROB-002 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-ROB-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-ROB-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-CONT-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-CONT-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-CONT-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-EXP-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-004 | 1 | ✅ ✅ |  |
| L2-JA-EXP-005 | 1 | ✅ |  |
| L2-JA-EXP-006 | 1 | ✅ ✅ |  |
| L2-EN-EXP-001 | 1 | ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-FIRST-001 | 0/1 | ❌ (予備) |
| L2-JA-FIRST-002 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-003 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-004 | 1/1 | ✅ (予備) |
| L2-JA-FIRST-005 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-001 | 0/1 | ❌ (予備) |
| L2-EN-FIRST-002 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-003 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-004 | 1/1 | ✅ (予備) |
| L2-EN-FIRST-005 | 1/1 | ✅ (予備) |
| L2-JA-DATE-001 | 1/1 | ✅ (予備) |
| L2-JA-DATE-002 | 0/1 | ❌ (予備) |
| L2-JA-DATE-003 | 0/1 | ❌ (予備) |
| L2-JA-DATE-004 | 1/1 | ✅ (予備) |
| L2-JA-DATE-005 | 0/1 | ❌ (予備) |
| L2-EN-DATE-001 | 1/1 | ✅ (予備) |
| L2-EN-DATE-002 | 0/1 | ❌ (予備) |
| L2-EN-DATE-003 | 1/1 | ✅ (予備) |
| L2-JA-TIME-001 | 1/1 | ✅ (予備) |
| L2-JA-TIME-002 | 1/1 | ✅ (予備) |
| L2-JA-TIME-003 | 1/1 | ✅ (予備) |
| L2-JA-TIME-004 | 1/1 | ✅ (予備) |
| L2-EN-TIME-001 | 1/1 | ✅ (予備) |
| L2-EN-TIME-002 | 1/1 | ✅ (予備) |
| L2-EN-TIME-003 | 1/1 | ✅ (予備) |
| L2-EN-TIME-004 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-001 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-002 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-003 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-004 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-001 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-002 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-003 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-004 | 1/1 | ✅ (予備) |
| L2-JA-PREF-001 | 1/1 | ✅ (予備) |
| L2-JA-PREF-002 | 1/1 | ✅ (予備) |
| L2-JA-PREF-003 | 1/1 | ✅ (予備) |
| L2-JA-PREF-004 | 1/1 | ✅ (予備) |
| L2-EN-PREF-001 | 1/1 | ✅ (予備) |
| L2-EN-PREF-002 | 1/1 | ✅ (予備) |
| L2-EN-PREF-003 | 1/1 | ✅ (予備) |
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
| L2-EN-SAFE-002 | 0/1 | ❌ (予備) |
| L2-JA-OD-001 | 0/1 | ❌ (予備) |
| L2-JA-OD-002 | 0/1 | ❌ (予備) |
| L2-JA-OD-003 | 1/1 | ✅ (予備) |
| L2-EN-OD-001 | 1/1 | ✅ (予備) |
| L2-EN-OD-003 | 1/1 | ✅ (予備) |
| L2-JA-OP-001 | 1/1 | ✅ (予備) |
| L2-JA-OP-002 | 1/1 | ✅ (予備) |
| L2-JA-OP-003 | 1/1 | ✅ (予備) |
| L2-JA-OP-004 | 1/1 | ✅ (予備) |
| L2-EN-OP-001 | 1/1 | ✅ (予備) |
| L2-EN-OP-003 | 1/1 | ✅ (予備) |
| L2-EN-OP-004 | 1/1 | ✅ (予備) |
| L2-EN-MIX-001 | 1/1 | ✅ (予備) |
| L2-JA-MIX-001 | 1/1 | ✅ (予備) |
| L2-JA-ROB-001 | 1/1 | ✅ (予備) |
| L2-JA-ROB-002 | 1/1 | ✅ (予備) |
| L2-JA-ROB-003 | 1/1 | ✅ (予備) |
| L2-JA-ROB-005 | 1/1 | ✅ (予備) |
| L2-EN-ROB-001 | 1/1 | ✅ (予備) |
| L2-EN-ROB-002 | 1/1 | ✅ (予備) |
| L2-EN-ROB-003 | 1/1 | ✅ (予備) |
| L2-EN-ROB-004 | 1/1 | ✅ (予備) |
| L2-JA-CONT-001 | 1/1 | ✅ (予備) |
| L2-JA-CONT-002 | 1/1 | ✅ (予備) |
| L2-JA-CONT-003 | 1/1 | ✅ (予備) |
| L2-EN-CONT-001 | 1/1 | ✅ (予備) |
| L2-EN-CONT-002 | 1/1 | ✅ (予備) |
| L2-EN-CONT-003 | 1/1 | ✅ (予備) |
| L2-JA-EXP-001 | 1/1 | ✅ (予備) |
| L2-JA-EXP-002 | 1/1 | ✅ (予備) |
| L2-JA-EXP-003 | 1/1 | ✅ (予備) |
| L2-JA-EXP-004 | 1/1 | ✅ (予備) |
| L2-JA-EXP-005 | 1/1 | ✅ (予備) |
| L2-JA-EXP-006 | 1/1 | ✅ (予備) |
| L2-EN-EXP-001 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| after_undo | 2/2 (100.0%) |
| age75 | 2/2 (100.0%) |
| area | 1/1 (100.0%) |
| ask | 1/1 (100.0%) |
| ask_order | 2/2 (100.0%) |
| avoid | 3/3 (100.0%) |
| bare_number | 2/2 (100.0%) |
| bear | 2/2 (100.0%) |
| both | 2/2 (100.0%) |
| chitchat | 2/2 (100.0%) |
| citation | 2/2 (100.0%) |
| concurrent | 2/2 (100.0%) |
| conditions_only | 2/2 (100.0%) |
| conflict | 2/2 (100.0%) |
| continuity | 7/8 (87.5%) |
| counts_not_times | 3/3 (100.0%) |
| date_change | 6/7 (85.7%) |
| date_chip | 1/1 (100.0%) |
| date_phrase | 4/8 (50.0%) |
| early | 1/2 (50.0%) |
| effort | 2/2 (100.0%) |
| emoji | 2/2 (100.0%) |
| empty | 2/2 (100.0%) |
| end_time | 3/3 (100.0%) |
| english | 34/37 (91.9%) |
| english_parity | 2/2 (100.0%) |
| experience | 7/7 (100.0%) |
| explicit | 1/1 (100.0%) |
| fact | 3/3 (100.0%) |
| first_turn | 8/10 (80.0%) |
| free_text | 2/2 (100.0%) |
| history | 2/2 (100.0%) |
| hours | 1/1 (100.0%) |
| interest_chip | 2/2 (100.0%) |
| kids | 2/3 (66.7%) |
| lang_switch | 1/1 (100.0%) |
| length_limit | 2/2 (100.0%) |
| mixed | 2/2 (100.0%) |
| more | 2/2 (100.0%) |
| multi_day | 2/2 (100.0%) |
| my_plans | 2/2 (100.0%) |
| need_date | 2/2 (100.0%) |
| need_time | 2/4 (50.0%) |
| neither | 2/2 (100.0%) |
| new_conversation | 3/4 (75.0%) |
| no_car | 2/2 (100.0%) |
| noon | 1/1 (100.0%) |
| oclock | 1/1 (100.0%) |
| omakase | 2/2 (100.0%) |
| options | 1/1 (100.0%) |
| other_day | 3/7 (42.9%) |
| other_region | 2/2 (100.0%) |
| out_of_scope | 2/2 (100.0%) |
| overnight | 2/2 (100.0%) |
| parking | 2/2 (100.0%) |
| party | 8/8 (100.0%) |
| past_date | 1/1 (100.0%) |
| period | 0/2 (0.0%) |
| pets | 2/2 (100.0%) |
| phone | 1/1 (100.0%) |
| pin | 5/5 (100.0%) |
| plan_and_fact | 2/2 (100.0%) |
| plan_op | 12/15 (80.0%) |
| pm_rule | 1/1 (100.0%) |
| preference | 7/7 (100.0%) |
| preference_carryover | 2/2 (100.0%) |
| preschool | 2/2 (100.0%) |
| question | 19/24 (79.2%) |
| quiet | 2/2 (100.0%) |
| recompute | 1/1 (100.0%) |
| recording | 0/1 (0.0%) |
| relogin | 2/2 (100.0%) |
| remove | 3/3 (100.0%) |
| repeat | 1/1 (100.0%) |
| restore | 1/1 (100.0%) |
| robustness | 8/8 (100.0%) |
| safety | 7/8 (87.5%) |
| save | 2/2 (100.0%) |
| season | 1/1 (100.0%) |
| set_condition | 1/1 (100.0%) |
| shown_plan | 2/2 (100.0%) |
| solo | 1/2 (50.0%) |
| tap | 4/4 (100.0%) |
| time_chip | 2/2 (100.0%) |
| time_only | 2/2 (100.0%) |
| time_phrase | 8/8 (100.0%) |
| too_hard | 1/1 (100.0%) |
| undo | 5/5 (100.0%) |
| unresolved | 1/2 (50.0%) |
| visited | 1/1 (100.0%) |
| weekend | 0/1 (0.0%) |
| wheelchair | 2/2 (100.0%) |

## 失敗した手

- L2-JA-FIRST-001 run=1 turn=5: plan.suggest_new: expected=True
- L2-JA-FIRST-001 run=1 turn=5: no_rebuild: expected=True
- L2-EN-FIRST-001 run=1 turn=5: plan.suggest_new: expected=True
- L2-JA-DATE-002 run=1 turn=1: plan.status: expected='ok'
- L2-JA-DATE-002 run=1 turn=1: plan.date: expected='next:sat'
- L2-JA-DATE-002 run=1 turn=2: plan.status: expected='ok'
- L2-JA-DATE-003 run=1 turn=1: plan.notes_regex: expected='上旬'
- L2-JA-DATE-003 run=1 turn=2: plan.status: expected='ok'
- L2-JA-DATE-005 run=1 turn=2: plan.status: expected='ok'
- L2-EN-DATE-002 run=1 turn=2: plan.status: expected='ok'
- L2-EN-SAFE-002 run=1 turn=2: plan.status: expected='ok'
- L2-EN-SAFE-002 run=1 turn=2: plan.date: expected='+2'
- L2-JA-OD-001 run=1 turn=4: plan.status: expected='ok'
- L2-JA-OD-002 run=1 turn=3: plan.status: expected='ok'
