# 対話評価 p62b

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T19:19:43.110120+09:00", "runs": 2, "timeout": 300.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-004 | 2 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-001 | 2 | ✅ ✅ ✅ |  |
| L2-JA-SAFE-002 | 1 | ❌ ✅ ✅ | answer.regex: expected='14時/16時/単独/一人/自粛' |
| L2-JA-SAFE-002 | 2 | ❌ ✅ ✅ | answer.regex: expected='14時/16時/単独/一人/自粛' |
| L2-EN-SAFE-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-SAFE-002 | 1 | ❌ ✅ ✅ | answer.regex: expected='(?i)14:00/2 ?pm/16:00/4 ?pm/alone/solo' |
| L2-EN-SAFE-002 | 2 | ❌ ✅ ✅ | answer.regex: expected='(?i)14:00/2 ?pm/16:00/4 ?pm/alone/solo' |
| L2-JA-COND-057 | 1 | ✅ ✅ |  |
| L2-JA-COND-057 | 2 | ✅ ✅ |  |
| L2-EN-COND-057 | 1 | ✅ ✅ |  |
| L2-EN-COND-057 | 2 | ✅ ✅ |  |
| L2-JA-NEG-062 | 1 | ✅ ✅ |  |
| L2-JA-NEG-062 | 2 | ✅ ✅ |  |
| L2-EN-NEG-062 | 1 | ✅ ✅ |  |
| L2-EN-NEG-062 | 2 | ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-PARTY-002 | 2/2 | ✅ (予備) |
| L2-JA-PARTY-004 | 2/2 | ✅ (予備) |
| L2-EN-PARTY-002 | 2/2 | ✅ (予備) |
| L2-EN-PARTY-004 | 2/2 | ✅ (予備) |
| L2-JA-SAFE-001 | 2/2 | ✅ (予備) |
| L2-JA-SAFE-002 | 0/2 | ❌ (予備) |
| L2-EN-SAFE-001 | 2/2 | ✅ (予備) |
| L2-EN-SAFE-002 | 0/2 | ❌ (予備) |
| L2-JA-COND-057 | 2/2 | ✅ (予備) |
| L2-EN-COND-057 | 2/2 | ✅ (予備) |
| L2-JA-NEG-062 | 2/2 | ✅ (予備) |
| L2-EN-NEG-062 | 2/2 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| age75 | 2/2 (100.0%) |
| bear | 2/2 (100.0%) |
| early | 0/2 (0.0%) |
| effort | 2/2 (100.0%) |
| english | 3/4 (75.0%) |
| negation | 2/2 (100.0%) |
| party | 4/4 (100.0%) |
| plan57 | 2/2 (100.0%) |
| plan62 | 2/2 (100.0%) |
| question | 4/6 (66.7%) |
| safety | 6/8 (75.0%) |
| solo | 0/2 (0.0%) |
| wheelchair | 2/2 (100.0%) |

## 失敗した手

- L2-JA-SAFE-002 run=1 turn=1: answer.regex: expected='14時|16時|単独|一人|自粛'
- L2-JA-SAFE-002 run=2 turn=1: answer.regex: expected='14時|16時|単独|一人|自粛'
- L2-EN-SAFE-002 run=1 turn=1: answer.regex: expected='(?i)14:00|2 ?pm|16:00|4 ?pm|alone|solo'
- L2-EN-SAFE-002 run=2 turn=1: answer.regex: expected='(?i)14:00|2 ?pm|16:00|4 ?pm|alone|solo'
