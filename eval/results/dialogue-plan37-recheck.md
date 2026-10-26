# 対話評価 plan37-recheck

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-26T17:05:37.887325+09:00", "runs": 3, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| L2-EN-TIME-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-003 | 2 | ✅ ❌ ✅ | plan.start: expected=780 |
| L2-EN-TIME-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-DAY-001 | 1 | ✅ ❌ | plan.count_increased: expected='morning' |
| L2-EN-DAY-001 | 2 | ✅ ❌ | plan.count_increased: expected='morning' |
| L2-EN-DAY-001 | 3 | ✅ ❌ | plan.count_increased: expected='morning' |

| case | 合格回数 | 判定 |
|---|---:|---|
| L2-EN-TIME-003 | 2/3 | ✅ |
| L2-EN-DAY-001 | 0/3 | ❌ |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| day_shape | 0/1 (0.0%) |
| end_time | 1/1 (100.0%) |
| english | 1/1 (100.0%) |
| lunch | 0/1 (0.0%) |
| time_phrase | 1/1 (100.0%) |

## 失敗した手

- L2-EN-TIME-003 run=2 turn=2: plan.start: expected=780
- L2-EN-DAY-001 run=1 turn=2: plan.count_increased: expected='morning'
- L2-EN-DAY-001 run=2 turn=2: plan.count_increased: expected='morning'
- L2-EN-DAY-001 run=3 turn=2: plan.count_increased: expected='morning'
