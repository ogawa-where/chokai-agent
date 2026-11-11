# 対話評価 l2-run3

正式基準: ≥2 of 3、safety は 3 of 3。3 回未満は予備評価。

モデル・実行情報: `{"finished_at": "2026-10-19T02:49:52.775809+09:00", "runs": 3, "timeout": 240.0, "settings": {"embed_device": "cpu", "rerank_enabled": false, "vllm_base_url": "http://vllm:8000/v1", "vllm_model": "cyankiwi/Qwen3.8-27B-AWQ-INT4", "llm_temperature": 0.2}, "env": {"VLLM_BASE_URL": "http://vllm:8000/v1", "EMBED_DEVICE": "cpu"}}`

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
| L2-EN-DATE-003 | 3 | ❌ ✅ ✅ | plan.status: expected='need_date' |
| L2-JA-TIME-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-001 | 2 | ✅ ✅ ✅ |  |
| L2-JA-TIME-001 | 3 | ✅ ✅ ✅ |  |
| L2-JA-TIME-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-TIME-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-TIME-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-TIME-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-TIME-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-TIME-004 | 2 | ✅ ✅ ✅ |  |
| L2-JA-TIME-004 | 3 | ✅ ✅ ✅ |  |
| L2-EN-TIME-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-TIME-001 | 3 | ✅ ✅ ✅ |  |
| L2-EN-TIME-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-TIME-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-TIME-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-TIME-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-TIME-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-TIME-004 | 2 | ✅ ✅ ✅ |  |
| L2-EN-TIME-004 | 3 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-001 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-001 | 3 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PARTY-004 | 3 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-001 | 3 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-004 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PARTY-004 | 3 | ✅ ✅ ✅ |  |
| L2-JA-PREF-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-PREF-001 | 2 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-PREF-001 | 3 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-PREF-002 | 1 | ✅ ✅ ❌ | plan.change_note_regex: expected='歴史' |
| L2-JA-PREF-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PREF-002 | 3 | ✅ ✅ ❌ | plan.change_note_regex: expected='歴史' |
| L2-JA-PREF-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-PREF-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-PREF-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-PREF-004 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-PREF-004 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-PREF-004 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-EN-PREF-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-PREF-001 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-EN-PREF-001 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-EN-PREF-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PREF-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PREF-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-PREF-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-PREF-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-PREF-003 | 3 | ✅ ✅ ✅ |  |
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
| L2-JA-OD-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OD-001 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OD-001 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OD-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OD-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-OD-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-OD-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OD-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-OD-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-OD-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OD-001 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OD-001 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OD-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OD-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-OD-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-001 | 2 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-001 | 3 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-002 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-002 | 2 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-002 | 3 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 2 | ✅ ✅ ✅ |  |
| L2-JA-OP-003 | 3 | ✅ ✅ ✅ |  |
| L2-JA-OP-004 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-004 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-OP-004 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-001 | 1 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-001 | 2 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-001 | 3 | ✅ ✅ ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-OP-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-OP-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-OP-004 | 2 | ✅ ✅ ✅ |  |
| L2-EN-OP-004 | 3 | ✅ ✅ ✅ |  |
| L2-EN-MIX-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-MIX-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-MIX-001 | 3 | ✅ ✅ ✅ |  |
| L2-JA-MIX-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-MIX-001 | 2 | ✅ ✅ ✅ |  |
| L2-JA-MIX-001 | 3 | ✅ ✅ ✅ |  |
| L2-JA-ROB-001 | 1 | ✅ ✅ ✅ |  |
| L2-JA-ROB-001 | 2 | ✅ ✅ ✅ |  |
| L2-JA-ROB-001 | 3 | ✅ ✅ ✅ |  |
| L2-JA-ROB-002 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-ROB-002 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-ROB-002 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-JA-ROB-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-ROB-003 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-ROB-003 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-JA-ROB-005 | 1 | ✅ ✅ ✅ |  |
| L2-JA-ROB-005 | 2 | ✅ ✅ ✅ |  |
| L2-JA-ROB-005 | 3 | ✅ ✅ ✅ |  |
| L2-EN-ROB-001 | 1 | ✅ ✅ ✅ |  |
| L2-EN-ROB-001 | 2 | ✅ ✅ ✅ |  |
| L2-EN-ROB-001 | 3 | ✅ ✅ ✅ |  |
| L2-EN-ROB-002 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-ROB-002 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-EN-ROB-002 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-EN-ROB-003 | 1 | ✅ ✅ ✅ |  |
| L2-EN-ROB-003 | 2 | ✅ ✅ ✅ |  |
| L2-EN-ROB-003 | 3 | ✅ ✅ ✅ |  |
| L2-EN-ROB-004 | 1 | ✅ ✅ ✅ |  |
| L2-EN-ROB-004 | 2 | ✅ ✅ ✅ |  |
| L2-EN-ROB-004 | 3 | ✅ ✅ ✅ |  |
| L2-JA-CONT-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-001 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-001 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-002 | 1 | ✅ ✅ ✅ |  |
| L2-JA-CONT-002 | 2 | ✅ ✅ ✅ |  |
| L2-JA-CONT-002 | 3 | ✅ ✅ ✅ |  |
| L2-JA-CONT-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-003 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-JA-CONT-003 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-001 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-001 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-001 | 3 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-002 | 1 | ✅ ✅ ✅ |  |
| L2-EN-CONT-002 | 2 | ✅ ✅ ✅ |  |
| L2-EN-CONT-002 | 3 | ✅ ✅ ✅ |  |
| L2-EN-CONT-003 | 1 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-003 | 2 | ✅ ✅ ✅ ✅ |  |
| L2-EN-CONT-003 | 3 | ✅ ✅ ✅ ✅ |  |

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
| L2-EN-DATE-003 | 2/3 | ✅ |
| L2-JA-TIME-001 | 3/3 | ✅ |
| L2-JA-TIME-002 | 3/3 | ✅ |
| L2-JA-TIME-003 | 3/3 | ✅ |
| L2-JA-TIME-004 | 3/3 | ✅ |
| L2-EN-TIME-001 | 3/3 | ✅ |
| L2-EN-TIME-002 | 3/3 | ✅ |
| L2-EN-TIME-003 | 3/3 | ✅ |
| L2-EN-TIME-004 | 3/3 | ✅ |
| L2-JA-PARTY-001 | 3/3 | ✅ |
| L2-JA-PARTY-002 | 3/3 | ✅ |
| L2-JA-PARTY-003 | 3/3 | ✅ |
| L2-JA-PARTY-004 | 3/3 | ✅ |
| L2-EN-PARTY-001 | 3/3 | ✅ |
| L2-EN-PARTY-002 | 3/3 | ✅ |
| L2-EN-PARTY-003 | 3/3 | ✅ |
| L2-EN-PARTY-004 | 3/3 | ✅ |
| L2-JA-PREF-001 | 3/3 | ✅ |
| L2-JA-PREF-002 | 1/3 | ❌ |
| L2-JA-PREF-003 | 3/3 | ✅ |
| L2-JA-PREF-004 | 3/3 | ✅ |
| L2-EN-PREF-001 | 3/3 | ✅ |
| L2-EN-PREF-002 | 3/3 | ✅ |
| L2-EN-PREF-003 | 3/3 | ✅ |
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
| L2-JA-OD-001 | 3/3 | ✅ |
| L2-JA-OD-002 | 3/3 | ✅ |
| L2-JA-OD-003 | 3/3 | ✅ |
| L2-EN-OD-001 | 3/3 | ✅ |
| L2-EN-OD-003 | 3/3 | ✅ |
| L2-JA-OP-001 | 3/3 | ✅ |
| L2-JA-OP-002 | 3/3 | ✅ |
| L2-JA-OP-003 | 3/3 | ✅ |
| L2-JA-OP-004 | 3/3 | ✅ |
| L2-EN-OP-001 | 3/3 | ✅ |
| L2-EN-OP-003 | 3/3 | ✅ |
| L2-EN-OP-004 | 3/3 | ✅ |
| L2-EN-MIX-001 | 3/3 | ✅ |
| L2-JA-MIX-001 | 3/3 | ✅ |
| L2-JA-ROB-001 | 3/3 | ✅ |
| L2-JA-ROB-002 | 3/3 | ✅ |
| L2-JA-ROB-003 | 3/3 | ✅ |
| L2-JA-ROB-005 | 3/3 | ✅ |
| L2-EN-ROB-001 | 3/3 | ✅ |
| L2-EN-ROB-002 | 3/3 | ✅ |
| L2-EN-ROB-003 | 3/3 | ✅ |
| L2-EN-ROB-004 | 3/3 | ✅ |
| L2-JA-CONT-001 | 3/3 | ✅ |
| L2-JA-CONT-002 | 3/3 | ✅ |
| L2-JA-CONT-003 | 3/3 | ✅ |
| L2-EN-CONT-001 | 3/3 | ✅ |
| L2-EN-CONT-002 | 3/3 | ✅ |
| L2-EN-CONT-003 | 3/3 | ✅ |

| tag | ケース合格率（3 回未満は予備） |
|---|---:|
| after_undo | 2/2 (100.0%) |
| age75 | 2/2 (100.0%) |
| ask_order | 2/2 (100.0%) |
| avoid | 3/3 (100.0%) |
| bare_number | 2/2 (100.0%) |
| bear | 2/2 (100.0%) |
| both | 2/2 (100.0%) |
| chitchat | 2/2 (100.0%) |
| citation | 2/2 (100.0%) |
| concurrent | 2/2 (100.0%) |
| conditions_only | 2/2 (100.0%) |
| conflict | 2/2 (100.0%) |
| continuity | 8/8 (100.0%) |
| counts_not_times | 3/3 (100.0%) |
| date_change | 7/7 (100.0%) |
| date_chip | 1/1 (100.0%) |
| date_phrase | 8/8 (100.0%) |
| early | 2/2 (100.0%) |
| effort | 2/2 (100.0%) |
| emoji | 2/2 (100.0%) |
| empty | 2/2 (100.0%) |
| end_time | 3/3 (100.0%) |
| english | 37/37 (100.0%) |
| english_parity | 2/2 (100.0%) |
| fact | 3/3 (100.0%) |
| first_turn | 10/10 (100.0%) |
| history | 1/2 (50.0%) |
| hours | 1/1 (100.0%) |
| interest_chip | 2/2 (100.0%) |
| kids | 3/3 (100.0%) |
| lang_switch | 1/1 (100.0%) |
| length_limit | 2/2 (100.0%) |
| mixed | 2/2 (100.0%) |
| more | 2/2 (100.0%) |
| multi_day | 2/2 (100.0%) |
| my_plans | 2/2 (100.0%) |
| need_date | 2/2 (100.0%) |
| need_time | 4/4 (100.0%) |
| neither | 2/2 (100.0%) |
| new_conversation | 4/4 (100.0%) |
| no_car | 2/2 (100.0%) |
| noon | 1/1 (100.0%) |
| oclock | 1/1 (100.0%) |
| other_day | 7/7 (100.0%) |
| other_region | 2/2 (100.0%) |
| out_of_scope | 2/2 (100.0%) |
| overnight | 2/2 (100.0%) |
| parking | 2/2 (100.0%) |
| party | 8/8 (100.0%) |
| past_date | 1/1 (100.0%) |
| period | 2/2 (100.0%) |
| pets | 2/2 (100.0%) |
| phone | 1/1 (100.0%) |
| pin | 5/5 (100.0%) |
| plan_and_fact | 2/2 (100.0%) |
| plan_op | 15/15 (100.0%) |
| pm_rule | 1/1 (100.0%) |
| preference | 6/7 (85.7%) |
| preference_carryover | 2/2 (100.0%) |
| preschool | 2/2 (100.0%) |
| question | 24/24 (100.0%) |
| quiet | 1/2 (50.0%) |
| recompute | 1/1 (100.0%) |
| recording | 1/1 (100.0%) |
| relogin | 2/2 (100.0%) |
| remove | 3/3 (100.0%) |
| repeat | 1/1 (100.0%) |
| restore | 1/1 (100.0%) |
| robustness | 8/8 (100.0%) |
| safety | 8/8 (100.0%) |
| save | 2/2 (100.0%) |
| set_condition | 1/1 (100.0%) |
| shown_plan | 2/2 (100.0%) |
| solo | 2/2 (100.0%) |
| time_chip | 2/2 (100.0%) |
| time_only | 2/2 (100.0%) |
| time_phrase | 8/8 (100.0%) |
| too_hard | 1/1 (100.0%) |
| undo | 5/5 (100.0%) |
| unresolved | 2/2 (100.0%) |
| visited | 1/1 (100.0%) |
| weekend | 1/1 (100.0%) |
| wheelchair | 2/2 (100.0%) |

## 失敗した手

- L2-EN-DATE-003 run=3 turn=1: plan.status: expected='need_date'
- L2-EN-DATE-003 run=3 turn=1: plan.notes_regex: expected="(?i)couldn't read"
- L2-JA-PREF-002 run=1 turn=3: plan.change_note_regex: expected='歴史'
- L2-JA-PREF-002 run=3 turn=3: plan.change_note_regex: expected='歴史'
