# 対話評価 dialogue-plan32-rerun2

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-26T03:27:25.075801+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-JA-FIRST-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-DATE-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-DATE-005 | 1 | ✅ ✅ ✅ |  |
| L2-EN-DATE-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-ROB-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-VAL-001 | 1 | ✅ ✅ |  |
| L2-EN-VAL-001 | 1 | ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-JA-FIRST-001 | 1/1 | ✅ (予備) |
| L2-JA-DATE-001 | 1/1 | ✅ (予備) |
| L2-JA-DATE-005 | 1/1 | ✅ (予備) |
| L2-EN-DATE-003 | 1/1 | ✅ (予備) |
| L2-JA-ROB-001 | 1/1 | ✅ (予備) |
| L2-JA-VAL-001 | 1/1 | ✅ (予備) |
| L2-EN-VAL-001 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| date_change | 1/1 (100.0%) |
| date_phrase | 3/3 (100.0%) |
| english | 2/2 (100.0%) |
| first_turn | 1/1 (100.0%) |
| intake | 2/2 (100.0%) |
| kids | 1/1 (100.0%) |
| multi_day | 1/1 (100.0%) |
| need_time | 1/1 (100.0%) |
| omakase | 2/2 (100.0%) |
| other_day | 1/1 (100.0%) |
| overnight | 1/1 (100.0%) |
| plan_op | 1/1 (100.0%) |
| question | 4/4 (100.0%) |
| robustness | 1/1 (100.0%) |
| unresolved | 2/2 (100.0%) |
| values | 2/2 (100.0%) |

## 失敗した手

