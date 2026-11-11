# 対話評価 p61r0s0

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T13:26:19.764321+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| X61-JA-001 | 1 | ✅ ✅ ✅ |  |
| X61-JA-004 | 1 | ❌ ❌ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-007 | 1 | ✅ ✅ ✅ |  |
| X61-JA-010 | 1 | ❌ ❌ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-013 | 1 | ❌ ⏭ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-016 | 1 | ✅ ✅ ✅ |  |
| X61-JA-019 | 1 | ✅ ✅ ✅ |  |
| X61-EN-001 | 1 | ✅ ✅ ✅ |  |
| X61-EN-004 | 1 | ❌ ❌ ⏭ | turn.not_dead_end: expected=True |
| X61-EN-007 | 1 | ❌ ❌ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-024 | 1 | ✅ ✅ ✅ |  |
| X61-JA-027 | 1 | ✅ ✅ ✅ |  |
| X61-JA-030 | 1 | ❌ ✅ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-033 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-036 | 1 | ❌ ⏭ ❌ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-039 | 1 | ❌ ⏭ ❌ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-042 | 1 | ❌ ⏭ ⏭ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-045 | 1 | ❌ ✅ ⏭ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-048 | 1 | ❌ ⏭ ⏭ ⏭ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-010 | 1 | ✅ ✅ ✅ |  |
| X61-EN-013 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-016 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-019 | 1 | ❌ ⏭ ❌ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-022 | 1 | ❌ ⏭ ⏭ | question.has_free_text: expected=True |
| X61-JA-049 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-025 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |

| case | 合格回数 | 判定 |
|---|---:|---|
| X61-JA-001 | 1/1 | ✅ (予備) |
| X61-JA-004 | 0/1 | ❌ (予備) |
| X61-JA-007 | 1/1 | ✅ (予備) |
| X61-JA-010 | 0/1 | ❌ (予備) |
| X61-JA-013 | 0/1 | ❌ (予備) |
| X61-JA-016 | 1/1 | ✅ (予備) |
| X61-JA-019 | 1/1 | ✅ (予備) |
| X61-EN-001 | 1/1 | ✅ (予備) |
| X61-EN-004 | 0/1 | ❌ (予備) |
| X61-EN-007 | 0/1 | ❌ (予備) |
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
| explore | 8/26 (30.8%) |
| plan61 | 8/26 (30.8%) |

## スキップ（合格数には含めない）

- X61-JA-004 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-010 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-013 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-013 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-004 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-007 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-033 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-036 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-039 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-042 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-042 run=1 turn=3: その設問が出なかった（旧記録では到達処理なし）
- X61-JA-045 run=1 turn=3: その設問が出なかった（旧記録では到達処理なし）
- X61-JA-048 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-048 run=1 turn=3: その設問が出なかった（旧記録では到達処理なし）
- X61-JA-048 run=1 turn=4: 前提の設問が出なかった
- X61-EN-013 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-016 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-019 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-022 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-022 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-049 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-025 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要

## 失敗した手

- X61-JA-004 run=1 turn=1: turn.not_dead_end: expected=True
- X61-JA-004 run=1 turn=1: question.has_free_text: expected=True
- X61-JA-004 run=1 turn=2: turn.not_dead_end: expected=True
- X61-JA-004 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-JA-010 run=1 turn=1: turn.not_dead_end: expected=True
- X61-JA-010 run=1 turn=1: question.has_free_text: expected=True
- X61-JA-010 run=1 turn=2: turn.not_dead_end: expected=True
- X61-JA-010 run=1 turn=2: answer.questions_max: expected=1
- X61-JA-010 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-JA-013 run=1 turn=1: turn.not_dead_end: expected=True
- X61-JA-013 run=1 turn=1: question.has_free_text: expected=True
- X61-EN-004 run=1 turn=1: turn.not_dead_end: expected=True
- X61-EN-004 run=1 turn=1: question.has_free_text: expected=True
- X61-EN-004 run=1 turn=1: plan.party.has_car: expected=False
- X61-EN-004 run=1 turn=2: turn.not_dead_end: expected=True
- X61-EN-004 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-EN-007 run=1 turn=1: turn.not_dead_end: expected=True
- X61-EN-007 run=1 turn=1: question.has_free_text: expected=True
- X61-EN-007 run=1 turn=2: turn.not_dead_end: expected=True
- X61-EN-007 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-JA-030 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-030 run=1 turn=3: question.not_repeat_prev: expected=True
- X61-JA-033 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-036 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-036 run=1 turn=3: answer.max_sentences: expected=3
- X61-JA-039 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-039 run=1 turn=3: answer.regex: expected='出発|駅|移動'
- X61-JA-039 run=1 turn=4: question.not_repeat_prev: expected=True
- X61-JA-039 run=1 turn=4: plan.origin: expected={'label_regex': '酒田|Sakata'}
- X61-JA-042 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-045 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-048 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-013 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-016 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-019 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-019 run=1 turn=3: answer.questions_max: expected=1
- X61-EN-019 run=1 turn=4: question.not_repeat_prev: expected=True
- X61-EN-019 run=1 turn=4: plan.origin: expected={'label_regex': '酒田|Sakata'}
- X61-EN-022 run=1 turn=1: question.has_free_text: expected=True
- X61-JA-049 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-025 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
