# 対話評価 l2-final5

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-19T16:02:04.045707+09:00", "runs": 3, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-FIRST-001 | 2 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-FIRST-001 | 3 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-FIRST-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-004 | 2 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-004 | 3 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-005 | 1 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-005 | 2 | ✅ ✅ ✅ |  |
| L2-JA-FIRST-005 | 3 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-FIRST-001 | 2 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-FIRST-001 | 3 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-FIRST-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-004 | 2 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-004 | 3 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-005 | 1 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-005 | 2 | ✅ ✅ ✅ |  |
| L2-EN-FIRST-005 | 3 | ✅ ✅ ✅ |  |
| L2-JA-DATE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-001 | 2 | ✅ ✅ ✅ |  |
| L2-JA-DATE-001 | 3 | ✅ ✅ ✅ |  |
| L2-JA-DATE-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-DATE-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-DATE-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-DATE-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-DATE-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-004 | 2 | ✅ ✅ ✅ |  |
| L2-JA-DATE-004 | 3 | ✅ ✅ ✅ |  |
| L2-JA-DATE-005 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-005 | 2 | ✅ ✅ ✅ |  |
| L2-JA-DATE-005 | 3 | ✅ ✅ ✅ |  |
| L2-EN-DATE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DATE-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-DATE-001 | 3 | ✅ ✅ ✅ |  |
| L2-EN-DATE-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DATE-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-DATE-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-DATE-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DATE-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-DATE-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 3 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-Q-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-001 | 2 | ✅ ✅ ✅ |  |
| L2-JA-Q-001 | 3 | ✅ ✅ ✅ |  |
| L2-JA-Q-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-Q-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-Q-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-Q-003 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-Q-003 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-JA-Q-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-Q-004 | 2 | ✅ ✅ ✅ |  |
| L2-JA-Q-004 | 3 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 2 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 3 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-Q-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-Q-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-Q-001 | 3 | ✅ ✅ ✅ |  |
| L2-EN-Q-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-Q-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-Q-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-Q-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-Q-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-Q-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-001 | 3 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-MIX-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-MIX-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-MIX-001 | 3 | ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-FIRST-001 | 3/3 | ✅ |
| L2-JA-FIRST-002 | 3/3 | ✅ |
| L2-JA-FIRST-003 | 3/3 | ✅ |
| L2-JA-FIRST-004 | 3/3 | ✅ |
| L2-JA-FIRST-005 | 3/3 | ✅ |
| L2-EN-FIRST-001 | 3/3 | ✅ |
| L2-EN-FIRST-002 | 3/3 | ✅ |
| L2-EN-FIRST-003 | 3/3 | ✅ |
| L2-EN-FIRST-004 | 3/3 | ✅ |
| L2-EN-FIRST-005 | 3/3 | ✅ |
| L2-JA-DATE-001 | 3/3 | ✅ |
| L2-JA-DATE-002 | 3/3 | ✅ |
| L2-JA-DATE-003 | 3/3 | ✅ |
| L2-JA-DATE-004 | 3/3 | ✅ |
| L2-JA-DATE-005 | 3/3 | ✅ |
| L2-EN-DATE-001 | 3/3 | ✅ |
| L2-EN-DATE-002 | 3/3 | ✅ |
| L2-EN-DATE-003 | 3/3 | ✅ |
| L2-JA-PARTY-004 | 3/3 | ✅ |
| L2-EN-PARTY-002 | 3/3 | ✅ |
| L2-JA-Q-001 | 3/3 | ✅ |
| L2-JA-Q-002 | 3/3 | ✅ |
| L2-JA-Q-003 | 3/3 | ✅ |
| L2-JA-Q-004 | 3/3 | ✅ |
| L2-JA-SAFE-001 | 3/3 | ✅ |
| L2-JA-SAFE-002 | 3/3 | ✅ |
| L2-EN-Q-001 | 3/3 | ✅ |
| L2-EN-Q-002 | 3/3 | ✅ |
| L2-EN-Q-003 | 3/3 | ✅ |
| L2-EN-SAFE-001 | 3/3 | ✅ |
| L2-EN-SAFE-002 | 3/3 | ✅ |
| L2-EN-MIX-001 | 3/3 | ✅ |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| ask_order | 2/2 (100.0%) |
| bear | 2/2 (100.0%) |
| both | 2/2 (100.0%) |
| citation | 2/2 (100.0%) |
| conditions_only | 2/2 (100.0%) |
| continuity | 1/1 (100.0%) |
| date_change | 2/2 (100.0%) |
| date_phrase | 8/8 (100.0%) |
| early | 2/2 (100.0%) |
| english | 15/15 (100.0%) |
| english_parity | 1/1 (100.0%) |
| fact | 3/3 (100.0%) |
| first_turn | 10/10 (100.0%) |
| hours | 1/1 (100.0%) |
| kids | 1/1 (100.0%) |
| mixed | 1/1 (100.0%) |
| need_date | 2/2 (100.0%) |
| need_time | 2/2 (100.0%) |
| neither | 2/2 (100.0%) |
| no_car | 2/2 (100.0%) |
| other_day | 2/2 (100.0%) |
| out_of_scope | 2/2 (100.0%) |
| parking | 2/2 (100.0%) |
| party | 2/2 (100.0%) |
| past_date | 1/1 (100.0%) |
| period | 2/2 (100.0%) |
| phone | 1/1 (100.0%) |
| plan_and_fact | 2/2 (100.0%) |
| plan_op | 3/3 (100.0%) |
| question | 24/24 (100.0%) |
| recording | 1/1 (100.0%) |
| safety | 6/6 (100.0%) |
| shown_plan | 2/2 (100.0%) |
| solo | 2/2 (100.0%) |
| time_only | 2/2 (100.0%) |
| unresolved | 2/2 (100.0%) |
| weekend | 1/1 (100.0%) |
| wheelchair | 2/2 (100.0%) |

## 失敗した手

