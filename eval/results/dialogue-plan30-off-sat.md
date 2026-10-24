# 対話評価 plan30-off-sat

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-24T22:59:05.603949+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ❌ | plan.suggest_new: expected=True |
| L2-EN-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ❌ | plan.suggest_new: expected=True |
| L2-JA-DATE-002 | 1 | ❌ ❌ ✅ | plan.status: expected='ok' |
| L2-JA-DATE-005 | 1 | ✅ ❌ ✅ | plan.status: expected='ok' |
| L2-JA-OD-001 | 1 | ✅ ✅ ✅ ❌ | plan.status: expected='ok' |
| L2-JA-OD-002 | 1 | ✅ ✅ ❌ | plan.status: expected='ok' |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-FIRST-001 | 0/1 | ❌ (予備) |
| L2-EN-FIRST-001 | 0/1 | ❌ (予備) |
| L2-JA-DATE-002 | 0/1 | ❌ (予備) |
| L2-JA-DATE-005 | 0/1 | ❌ (予備) |
| L2-JA-OD-001 | 0/1 | ❌ (予備) |
| L2-JA-OD-002 | 0/1 | ❌ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| continuity | 0/1 (0.0%) |
| date_change | 0/1 (0.0%) |
| date_phrase | 0/2 (0.0%) |
| english | 0/1 (0.0%) |
| first_turn | 0/2 (0.0%) |
| kids | 0/1 (0.0%) |
| need_time | 0/2 (0.0%) |
| new_conversation | 0/1 (0.0%) |
| other_day | 0/4 (0.0%) |
| plan_op | 0/1 (0.0%) |
| question | 0/4 (0.0%) |
| recording | 0/1 (0.0%) |
| unresolved | 0/1 (0.0%) |
| weekend | 0/1 (0.0%) |

## 失敗した手

- L2-JA-FIRST-001 run=1 turn=5: plan.suggest_new: expected=True
- L2-JA-FIRST-001 run=1 turn=5: no_rebuild: expected=True
- L2-EN-FIRST-001 run=1 turn=5: plan.suggest_new: expected=True
- L2-JA-DATE-002 run=1 turn=1: plan.status: expected='ok'
- L2-JA-DATE-002 run=1 turn=1: plan.date: expected='next:sat'
- L2-JA-DATE-002 run=1 turn=2: plan.status: expected='ok'
- L2-JA-DATE-005 run=1 turn=2: plan.status: expected='ok'
- L2-JA-OD-001 run=1 turn=4: plan.status: expected='ok'
- L2-JA-OD-002 run=1 turn=3: plan.status: expected='ok'
