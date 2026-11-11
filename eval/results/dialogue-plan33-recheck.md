# 対話評価 plan33-recheck

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-26T07:25:49.684422+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-EN-DATE-001 | 1 | ✅ ❌ ✅ | plan.date: expected='next:sat' |
| L2-JA-PARTY-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PREF-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 1 | ✅ ✅ ❌ | plan.date: expected='next:sat' |
| L2-JA-DAY-001 | 1 | ✅ ✅ |  |
| L2-JA-DAY-002 | 1 | ✅ ✅ |  |
| L2-JA-DAY-003 | 1 | ✅ ✅ |  |
| L2-JA-DAY-004 | 1 | ✅ ✅ |  |
| L2-EN-DAY-001 | 1 | ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-EN-DATE-001 | 0/1 | ❌ (予備) |
| L2-JA-PARTY-003 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-003 | 1/1 | ✅ (予備) |
| L2-EN-PREF-001 | 1/1 | ✅ (予備) |
| L2-EN-OP-003 | 0/1 | ❌ (予備) |
| L2-JA-DAY-001 | 1/1 | ✅ (予備) |
| L2-JA-DAY-002 | 1/1 | ✅ (予備) |
| L2-JA-DAY-003 | 1/1 | ✅ (予備) |
| L2-JA-DAY-004 | 1/1 | ✅ (予備) |
| L2-EN-DAY-001 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| date_change | 0/2 (0.0%) |
| date_phrase | 0/1 (0.0%) |
| day_shape | 5/5 (100.0%) |
| english | 2/4 (50.0%) |
| lunch | 5/5 (100.0%) |
| more | 1/1 (100.0%) |
| party | 2/2 (100.0%) |
| pets | 2/2 (100.0%) |
| pin | 0/1 (0.0%) |
| plan_op | 0/1 (0.0%) |
| preference | 1/1 (100.0%) |
| question | 0/1 (0.0%) |
| remove | 1/1 (100.0%) |
| undo | 1/1 (100.0%) |

## 失敗した手

- L2-EN-DATE-001 run=1 turn=2: plan.date: expected='next:sat'
- L2-EN-OP-003 run=1 turn=3: plan.date: expected='next:sat'
