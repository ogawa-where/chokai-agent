# 対話評価 l2-final

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-19T07:41:27.900551+09:00", "runs": 3, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-EN-FIRST-001 | 1 | ✅ ✅ ✅ ❌ ✅ | answer.regex: expected='21[:：]?30/9:30' |
| L2-EN-FIRST-001 | 2 | ✅ ✅ ✅ ❌ ✅ | answer.regex: expected='21[:：]?30/9:30' |
| L2-EN-FIRST-001 | 3 | ✅ ✅ ✅ ❌ ✅ | answer.regex: expected='21[:：]?30/9:30' |
| L2-JA-PREF-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PREF-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PREF-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-Q-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-Q-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-Q-001 | 3 | ✅ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-EN-FIRST-001 | 0/3 | ❌ |
| L2-JA-PREF-002 | 3/3 | ✅ |
| L2-EN-Q-001 | 3/3 | ✅ |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| citation | 1/1 (100.0%) |
| english | 1/2 (50.0%) |
| fact | 1/1 (100.0%) |
| first_turn | 0/1 (0.0%) |
| history | 1/1 (100.0%) |
| need_time | 0/1 (0.0%) |
| other_day | 0/1 (0.0%) |
| parking | 1/1 (100.0%) |
| preference | 1/1 (100.0%) |
| question | 1/2 (50.0%) |
| quiet | 1/1 (100.0%) |
| recording | 0/1 (0.0%) |

## 失敗した手

- L2-EN-FIRST-001 run=1 turn=4: answer.regex: expected='21[:：]?30|9:30'
- L2-EN-FIRST-001 run=2 turn=4: answer.regex: expected='21[:：]?30|9:30'
- L2-EN-FIRST-001 run=3 turn=4: answer.regex: expected='21[:：]?30|9:30'
