# 対話評価 p61r1s0

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T13:56:52.092044+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| X61-JA-001 | 1 | ✅ ✅ ✅ |  |
| X61-JA-004 | 1 | ✅ ✅ ✅ |  |
| X61-JA-007 | 1 | ✅ ✅ ✅ |  |
| X61-JA-010 | 1 | ✅ ✅ ✅ |  |
| X61-JA-013 | 1 | ❌ ✅ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-016 | 1 | ✅ ✅ ✅ |  |
| X61-JA-019 | 1 | ✅ ✅ ✅ |  |
| X61-EN-001 | 1 | ✅ ✅ ✅ |  |
| X61-EN-004 | 1 | ✅ ✅ ✅ |  |
| X61-EN-007 | 1 | ✅ ✅ ✅ |  |
| X61-JA-024 | 1 | ✅ ✅ ✅ |  |
| X61-JA-027 | 1 | ✅ ✅ ✅ |  |
| X61-JA-030 | 1 | ❌ ✅ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-033 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-036 | 1 | ❌ ⏭ ❌ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-039 | 1 | ❌ ⏭ ❌ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-042 | 1 | ❌ ❌ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-045 | 1 | ❌ ✅ ⏭ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-048 | 1 | ❌ ❌ ✅ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-010 | 1 | ✅ ✅ ✅ |  |
| X61-EN-013 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-016 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-019 | 1 | ❌ ⏭ ✅ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-022 | 1 | ❌ ❌ ⏭ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-049 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-025 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |

| case | 合格回数 | 判定 |
|---|---:|---|
| X61-JA-001 | 1/1 | ✅ (予備) |
| X61-JA-004 | 1/1 | ✅ (予備) |
| X61-JA-007 | 1/1 | ✅ (予備) |
| X61-JA-010 | 1/1 | ✅ (予備) |
| X61-JA-013 | 0/1 | ❌ (予備) |
| X61-JA-016 | 1/1 | ✅ (予備) |
| X61-JA-019 | 1/1 | ✅ (予備) |
| X61-EN-001 | 1/1 | ✅ (予備) |
| X61-EN-004 | 1/1 | ✅ (予備) |
| X61-EN-007 | 1/1 | ✅ (予備) |
| X61-JA-024 | 1/1 | ✅ (予備) |
| X61-JA-027 | 1/1 | ✅ (予備) |
| X61-JA-030 | 0/1 | ❌ (予備) |
| X61-JA-033 | 0/1 | ❌ (予備) |
| X61-JA-036 | 0/1 | ❌ (予備) |
| X61-JA-039 | 0/1 | ❌ (予備) |
| X61-JA-042 | 0/1 | ❌ (予備) |
| X61-JA-045 | 0/1 | ❌ (予備) |
| X61-JA-048 | 0/1 | ❌ (予備) |
| X61-EN-010 | 1/1 | ✅ (予備) |
| X61-EN-013 | 0/1 | ❌ (予備) |
| X61-EN-016 | 0/1 | ❌ (予備) |
| X61-EN-019 | 0/1 | ❌ (予備) |
| X61-EN-022 | 0/1 | ❌ (予備) |
| X61-JA-049 | 0/1 | ❌ (予備) |
| X61-EN-025 | 0/1 | ❌ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| explore | 12/26 (46.2%) |
| plan61 | 12/26 (46.2%) |

## スキップ（合格数には含めない）

- X61-JA-033 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-JA-036 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-JA-039 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-JA-045 run=1 turn=3: その設問が出なかった
- X61-EN-013 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-EN-016 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-EN-019 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-EN-022 run=1 turn=3: その設問が出なかった
- X61-JA-049 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-EN-025 run=1 turn=2: 対象設問に到達済み（準備操作を省略）

## 失敗した手

- X61-JA-013 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-030 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-030 run=1 turn=3: question.not_repeat_prev: expected=True
- X61-JA-033 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-036 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-036 run=1 turn=3: answer.max_sentences: expected=3
- X61-JA-039 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-039 run=1 turn=3: answer.regex: expected='出発|駅|移動'
- X61-JA-039 run=1 turn=4: answer.questions_max: expected=1
- X61-JA-039 run=1 turn=4: question.not_repeat_prev: expected=True
- X61-JA-039 run=1 turn=4: plan.origin: expected={'label_regex': '酒田|Sakata'}
- X61-JA-042 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-042 run=1 turn=2: plan.values_include: expected='view'
- X61-JA-042 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-JA-042 run=1 turn=3: answer.regex: expected='子ども|お子'
- X61-JA-045 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-048 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-048 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-EN-013 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-016 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-019 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-019 run=1 turn=4: question.not_repeat_prev: expected=True
- X61-EN-019 run=1 turn=4: plan.origin: expected={'label_regex': '酒田|Sakata'}
- X61-EN-022 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-022 run=1 turn=2: question.has_free_text: expected=True
- X61-JA-049 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-025 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
