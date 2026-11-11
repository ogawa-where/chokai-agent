# 対話評価 p67

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-31T02:26:22.975995+09:00", "runs": 1, "timeout": 120, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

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
| L2-JA-INTAKE-058 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-INTAKE-058 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-PARTY-067 | 1 | ✅ ✅ ✅ ✅ ❌ ⏭ ⏭ | plan.status: expected='need_question' |
| L2-EN-PARTY-067 | 1 | ✅ ✅ ✅ ✅ ✅ ✅ ✅ |  |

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
| L2-JA-INTAKE-058 | 1/1 | ✅ (予備) |
| L2-EN-INTAKE-058 | 1/1 | ✅ (予備) |
| L2-JA-PARTY-067 | 0/1 | ❌ (予備) |
| L2-EN-PARTY-067 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| age75 | 2/2 (100.0%) |
| bear | 2/2 (100.0%) |
| early | 2/2 (100.0%) |
| effort | 2/2 (100.0%) |
| english | 6/6 (100.0%) |
| kids | 3/4 (75.0%) |
| party | 9/10 (90.0%) |
| pets | 2/2 (100.0%) |
| plan58 | 2/2 (100.0%) |
| plan67 | 1/2 (50.0%) |
| plan_op | 2/2 (100.0%) |
| preschool | 2/2 (100.0%) |
| question | 6/6 (100.0%) |
| safety | 8/8 (100.0%) |
| season | 1/2 (50.0%) |
| solo | 2/2 (100.0%) |
| wheelchair | 2/2 (100.0%) |

## スキップ（合格数には含めない）

- L2-JA-PARTY-067 run=1 turn=6: その設問が出なかった
- L2-JA-PARTY-067 run=1 turn=7: 前提の設問が出なかった

## 失敗した手

- L2-JA-PARTY-067 run=1 turn=5: plan.status: expected='need_question'
