# 対話評価 p61r1s1

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-30T13:56:52.463176+09:00", "runs": 1, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

| case | run | 各ターン | 最初の失敗 |
|---|---:|---|---|
| X61-JA-002 | 1 | ✅ ✅ ✅ |  |
| X61-JA-005 | 1 | ✅ ✅ ✅ |  |
| X61-JA-008 | 1 | ✅ ✅ ✅ |  |
| X61-JA-011 | 1 | ❌ ✅ ✅ | answer.regex: expected='温泉' |
| X61-JA-014 | 1 | ✅ ✅ ✅ |  |
| X61-JA-017 | 1 | ❌ ⏭ ⏭ | turn.not_dead_end: expected=True |
| X61-JA-020 | 1 | ✅ ✅ ✅ |  |
| X61-EN-002 | 1 | ✅ ✅ ✅ |  |
| X61-EN-005 | 1 | ✅ ✅ ✅ |  |
| X61-JA-022 | 1 | ✅ ✅ |  |
| X61-JA-025 | 1 | ✅ ✅ ✅ |  |
| X61-JA-028 | 1 | ❌ ✅ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-031 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-034 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-037 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-040 | 1 | ❌ ❌ ❌ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-043 | 1 | ❌ ✅ ⏭ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-046 | 1 | ❌ ❌ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-008 | 1 | ✅ ✅ |  |
| X61-EN-011 | 1 | ✅ ✅ ✅ |  |
| X61-EN-014 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-017 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-020 | 1 | ❌ ⏭ ❌ ⏭ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-EN-023 | 1 | ❌ ❌ ⏭ ⏭ | question.key_not: expected=['party'] |
| X61-JA-050 | 1 | ❌ ⏭ ✅ | answer.regex: expected='元滝/(?i:Mototaki)' |
| X61-JA-052 | 1 | ✅ ✅ ❌ ✅ | question.not_repeat_prev: expected=True |

| case | 合格回数 | 判定 |
|---|---:|---|
| X61-JA-002 | 1/1 | ✅ (予備) |
| X61-JA-005 | 1/1 | ✅ (予備) |
| X61-JA-008 | 1/1 | ✅ (予備) |
| X61-JA-011 | 0/1 | ❌ (予備) |
| X61-JA-014 | 1/1 | ✅ (予備) |
| X61-JA-017 | 0/1 | ❌ (予備) |
| X61-JA-020 | 1/1 | ✅ (予備) |
| X61-EN-002 | 1/1 | ✅ (予備) |
| X61-EN-005 | 1/1 | ✅ (予備) |
| X61-JA-022 | 1/1 | ✅ (予備) |
| X61-JA-025 | 1/1 | ✅ (予備) |
| X61-JA-028 | 0/1 | ❌ (予備) |
| X61-JA-031 | 0/1 | ❌ (予備) |
| X61-JA-034 | 0/1 | ❌ (予備) |
| X61-JA-037 | 0/1 | ❌ (予備) |
| X61-JA-040 | 0/1 | ❌ (予備) |
| X61-JA-043 | 0/1 | ❌ (予備) |
| X61-JA-046 | 0/1 | ❌ (予備) |
| X61-EN-008 | 1/1 | ✅ (予備) |
| X61-EN-011 | 1/1 | ✅ (予備) |
| X61-EN-014 | 0/1 | ❌ (予備) |
| X61-EN-017 | 0/1 | ❌ (予備) |
| X61-EN-020 | 0/1 | ❌ (予備) |
| X61-EN-023 | 0/1 | ❌ (予備) |
| X61-JA-050 | 0/1 | ❌ (予備) |
| X61-JA-052 | 0/1 | ❌ (予備) |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| explore | 11/26 (42.3%) |
| plan61 | 11/26 (42.3%) |

## スキップ（合格数には含めない）

- X61-JA-017 run=1 turn=2: 表示中の選択肢がない
- X61-JA-017 run=1 turn=3: 表示中の選択肢がない
- X61-JA-031 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-JA-034 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-JA-037 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-JA-043 run=1 turn=3: その設問が出なかった
- X61-EN-014 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-EN-017 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-EN-020 run=1 turn=2: 対象設問に到達済み（準備操作を省略）
- X61-EN-020 run=1 turn=4: 表示中の選択肢がない
- X61-EN-023 run=1 turn=3: その設問が出なかった
- X61-EN-023 run=1 turn=4: 前提の設問が出なかった
- X61-JA-050 run=1 turn=2: 対象設問に到達済み（準備操作を省略）

## 失敗した手

- X61-JA-011 run=1 turn=1: answer.regex: expected='温泉'
- X61-JA-017 run=1 turn=1: turn.not_dead_end: expected=True
- X61-JA-017 run=1 turn=1: answer.ends_open_promise: expected=False
- X61-JA-017 run=1 turn=1: question.not_regex: expected='希望|価値|軸|属性|条件を'
- X61-JA-017 run=1 turn=1: question.has_free_text: expected=True
- X61-JA-028 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-031 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-034 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-037 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-040 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-040 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-JA-040 run=1 turn=3: answer.regex: expected='雨'
- X61-JA-043 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-046 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-046 run=1 turn=2: plan.values_include: expected='view'
- X61-JA-046 run=1 turn=2: question.not_repeat_prev: expected=True
- X61-EN-014 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-017 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-020 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-020 run=1 turn=3: question.has_free_text: expected=True
- X61-EN-020 run=1 turn=3: answer.max_sentences: expected=3
- X61-EN-023 run=1 turn=1: question.key_not: expected=['party']
- X61-EN-023 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-EN-023 run=1 turn=2: question.has_free_text: expected=True
- X61-JA-050 run=1 turn=1: answer.regex: expected='元滝|(?i:Mototaki)'
- X61-JA-052 run=1 turn=3: question.not_repeat_prev: expected=True
