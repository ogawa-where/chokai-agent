# 対話評価 p61r0s2

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T13:26:19.693560+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| X61-JA-003 | 1 | ❌ ❌ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-006 | 1 | ✅ ✅ ✅ |  |
| X61-JA-009 | 1 | ❌ ⏭ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-012 | 1 | ❌ ❌ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-015 | 1 | ❌ ❌ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-018 | 1 | ❌ ❌ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-021 | 1 | ✅ ⏭ ✅ |  |
| X61-EN-003 | 1 | ❌ ❌ ⏭ | turn.not_dead_end: expected=True |
| X61-EN-006 | 1 | ❌ ❌ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-023 | 1 | ✅ ✅ |  |
| X61-JA-026 | 1 | ✅ ✅ ✅ |  |
| X61-JA-029 | 1 | ❌ ✅ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-032 | 1 | ❌ ⏭ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-035 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-038 | 1 | ❌ ⏭ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-041 | 1 | ❌ ⏭ ⏭ ⏭ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-044 | 1 | ❌ ⏭ ⏭ ⏭ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-047 | 1 | ❌ ⏭ ⏭ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-009 | 1 | ✅ ✅ ✅ |  |
| X61-EN-012 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-015 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-018 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-021 | 1 | ❌ ✅ ✅ ❌ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-024 | 1 | ❌ ⏭ ❌ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-051 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-026 | 1 | ✅ ⏭ ✅ ✅ |  |

| case | 合格回数 | 判定 |
|---|---:|---|
| X61-JA-003 | 0/1 | ❌ (予備) |
| X61-JA-006 | 1/1 | ✅ (予備) |
| X61-JA-009 | 0/1 | ❌ (予備) |
| X61-JA-012 | 0/1 | ❌ (予備) |
| X61-JA-015 | 0/1 | ❌ (予備) |
| X61-JA-018 | 0/1 | ❌ (予備) |
| X61-JA-021 | 1/1 | ✅ (予備) |
| X61-EN-003 | 0/1 | ❌ (予備) |
| X61-EN-006 | 0/1 | ❌ (予備) |
| X61-JA-023 | 1/1 | ✅ (予備) |
| X61-JA-026 | 1/1 | ✅ (予備) |
| X61-JA-029 | 0/1 | ❌ (予備) |
| X61-JA-032 | 0/1 | ❌ (予備) |
| X61-JA-035 | 0/1 | ❌ (予備) |
| X61-JA-038 | 0/1 | ❌ (予備) |
| X61-JA-041 | 0/1 | ❌ (予備) |
| X61-JA-044 | 0/1 | ❌ (予備) |
| X61-JA-047 | 0/1 | ❌ (予備) |
| X61-EN-009 | 1/1 | ✅ (予備) |
| X61-EN-012 | 0/1 | ❌ (予備) |
| X61-EN-015 | 0/1 | ❌ (予備) |
| X61-EN-018 | 0/1 | ❌ (予備) |
| X61-EN-021 | 0/1 | ❌ (予備) |
| X61-EN-024 | 0/1 | ❌ (予備) |
| X61-JA-051 | 0/1 | ❌ (予備) |
| X61-EN-026 | 1/1 | ✅ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| explore | 6/26 (23.1%) |
| plan61 | 6/26 (23.1%) |

## スキップ（合格数には含めない）

- X61-JA-003 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-009 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-009 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-012 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-015 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-018 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-021 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-003 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-006 run=1 turn=3: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-032 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-035 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-038 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-041 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-041 run=1 turn=3: その設問が出なかった（旧記録では到達処理なし）
- X61-JA-041 run=1 turn=4: 前提の設問が出なかった
- X61-JA-044 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-044 run=1 turn=3: その設問が出なかった（旧記録では到達処理なし）
- X61-JA-044 run=1 turn=4: 前提の設問が出なかった
- X61-JA-047 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-047 run=1 turn=3: その設問が出なかった（旧記録では到達処理なし）
- X61-EN-012 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-015 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-018 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-024 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-JA-051 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要
- X61-EN-026 run=1 turn=2: 旧 runner の tap 不一致で未送信。再実行が必要

## 失敗した手

- X61-JA-003 run=1 turn=1: turn.not_dead_end: expected=True
- X61-JA-003 run=1 turn=1: question.has_free_text: expected=True
- X61-JA-003 run=1 turn=2: turn.not_dead_end: expected=True
- X61-JA-003 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-JA-009 run=1 turn=1: turn.not_dead_end: expected=True
- X61-JA-009 run=1 turn=1: question.has_free_text: expected=True
- X61-JA-009 run=1 turn=1: plan.party.has_car: expected=False
- X61-JA-012 run=1 turn=1: turn.not_dead_end: expected=True
- X61-JA-012 run=1 turn=1: question.not_regex: expected='希望|価値|軸|属性|条件を'
- X61-JA-012 run=1 turn=1: question.has_free_text: expected=True
- X61-JA-012 run=1 turn=2: turn.not_dead_end: expected=True
- X61-JA-012 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-JA-015 run=1 turn=1: turn.not_dead_end: expected=True
- X61-JA-015 run=1 turn=1: question.not_regex: expected='希望|価値|軸|属性|条件を'
- X61-JA-015 run=1 turn=1: question.has_free_text: expected=True
- X61-JA-015 run=1 turn=2: turn.not_dead_end: expected=True
- X61-JA-015 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-JA-018 run=1 turn=1: turn.not_dead_end: expected=True
- X61-JA-018 run=1 turn=1: question.has_free_text: expected=True
- X61-JA-018 run=1 turn=2: turn.not_dead_end: expected=True
- X61-JA-018 run=1 turn=2: question.not_regex: expected='希望|価値|軸|属性|条件を'
- X61-JA-018 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-EN-003 run=1 turn=1: turn.not_dead_end: expected=True
- X61-EN-003 run=1 turn=1: question.has_free_text: expected=True
- X61-EN-003 run=1 turn=2: turn.not_dead_end: expected=True
- X61-EN-003 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-EN-006 run=1 turn=1: turn.not_dead_end: expected=True
- X61-EN-006 run=1 turn=1: question.has_free_text: expected=True
- X61-EN-006 run=1 turn=2: turn.not_dead_end: expected=True
- X61-EN-006 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-JA-029 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-029 run=1 turn=3: plan.date: expected='+2'
- X61-JA-032 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-032 run=1 turn=3: plan.end: expected=900
- X61-JA-035 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-038 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-038 run=1 turn=3: question.not_repeat_prev: expected=True
- X61-JA-038 run=1 turn=3: plan.origin: expected={'label_regex': '酒田|Sakata'}
- X61-JA-041 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-044 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-047 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-012 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-015 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-018 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-021 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-021 run=1 turn=4: question.not_repeat_prev: expected=True
- X61-EN-024 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-024 run=1 turn=3: answer.questions_max: expected=1
- X61-JA-051 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
