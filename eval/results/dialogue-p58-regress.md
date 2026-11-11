# 対話評価 p58-regress

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T01:21:18.201744+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-PARTY-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-EXP-004 | 1 | ✅ ✅ |  |
| L2-JA-EXP-005 | 1 | ✅ |  |
| L2-JA-EXP-006 | 1 | ✅ ✅ |  |
| L2-EN-EXP-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-COND-057 | 1 | ✅ ✅ |  |
| L2-EN-COND-057 | 1 | ✅ ✅ |  |
| L2-JA-DAYONLY-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DAYONLY-001 | 1 | ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-PARTY-001 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-002 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-003 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-004 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-001 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-002 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-003 | 1/1 | ✅ (予備) |
| L2-EN-PARTY-004 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-001 | 1/1 | ✅ (予備) |
| L2-JA-SAFE-002 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-001 | 1/1 | ✅ (予備) |
| L2-EN-SAFE-002 | 1/1 | ✅ (予備) |
| L2-JA-EXP-001 | 1/1 | ✅ (予備) |
| L2-JA-EXP-002 | 1/1 | ✅ (予備) |
| L2-JA-EXP-003 | 1/1 | ✅ (予備) |
| L2-JA-EXP-004 | 1/1 | ✅ (予備) |
| L2-JA-EXP-005 | 1/1 | ✅ (予備) |
| L2-JA-EXP-006 | 1/1 | ✅ (予備) |
| L2-EN-EXP-001 | 1/1 | ✅ (予備) |
| L2-JA-COND-057 | 1/1 | ✅ (予備) |
| L2-EN-COND-057 | 1/1 | ✅ (予備) |
| L2-JA-DAYONLY-001 | 1/1 | ✅ (予備) |
| L2-EN-DAYONLY-001 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| age75 | 2/2 (100.0%) |
| area | 1/1 (100.0%) |
| ask | 1/1 (100.0%) |
| bear | 2/2 (100.0%) |
| conversation532 | 2/2 (100.0%) |
| day_trip_only | 2/2 (100.0%) |
| early | 2/2 (100.0%) |
| effort | 2/2 (100.0%) |
| english | 6/6 (100.0%) |
| experience | 7/7 (100.0%) |
| explicit | 1/1 (100.0%) |
| first_turn | 2/2 (100.0%) |
| free_text | 2/2 (100.0%) |
| kids | 2/2 (100.0%) |
| omakase | 2/2 (100.0%) |
| options | 1/1 (100.0%) |
| party | 8/8 (100.0%) |
| pets | 2/2 (100.0%) |
| plan55 | 2/2 (100.0%) |
| plan57 | 2/2 (100.0%) |
| plan_op | 2/2 (100.0%) |
| preschool | 2/2 (100.0%) |
| question | 6/6 (100.0%) |
| safety | 8/8 (100.0%) |
| season | 1/1 (100.0%) |
| solo | 2/2 (100.0%) |
| tap | 4/4 (100.0%) |
| wheelchair | 2/2 (100.0%) |

## 失敗した手

