# 計画36 Task 4 評価ツール報告

変更ファイル:
- `eval/stage2/sim_intake.py`: 出発地の seeded 生成、stay の最寄り札／custom、origin、start_past、B35、真の時間帯・出発地による往復移動判定、質問別集計、比較レポート。
- `eval/dialogue_runner.py`: stay は answers の時刻に合う札（なければ custom、時刻指定なしは full）、origin は既定 ORG-0006（指定値・here も対応）、start_past は time:now。need_time は指定された時刻を送る。
- `backend/tests/test_sim_intake.py`: 直列／並列の決定性を維持、新フロー・今日の stay・custom の正確な時刻・移動違反を確認。
- `backend/tests/test_dialogue_predicates.py`: 新質問の自動回答をオフライン検証。
- `eval/stage2/results/sim_intake/plan36/{personas.jsonl,runs.jsonl,metrics.json,report.md,task4-report.md}`
- `eval/stage2/results/value_coverage/plan36/{metrics.json,report.md}`

240人、seed=35。既存 plan35/personas.jsonl と出発地以外の全項目が一致することを確認。出発地には別 RNG を使用。日時は訪問前日20時 JST、天気なし、LLM・ネットワークなし。

| 評価 | 問数平均 | 初回違反率 | 初回満足率 | 修正平均 |
|---|---:|---:|---:|---:|
| 保存済み計画35 B-any-1（旧指標） | 5.81 | 2.5% | 96.3% | 0.04 |
| B35 再現（新指標） | 5.81 | 93.8% | 6.3% | 1.14 |
| 計画36 B-any-1（新指標） | 7.40 | 2.9% | 87.9% | 0.20 |
| 計画36 A（新指標） | 7.33 | 93.8% | 6.3% | 1.10 |
| 計画36 C（新指標） | 3.00 | 95.4% | 4.6% | 2.19 |

全 B パラメーター、旧結果との表、質問別件数、属性別集計は隣の report.md / metrics.json を参照。B35 は VOI any/1、asked=['voi','stay_custom','origin'] で旧 picker・出発地なしを再現。質問別件数は保存済み B-any-1 と完全一致。

計画36 B は各240件の stay / origin、custom picker 141件（58.75%）、start_past 0件。A/C/B35 の stay / origin / start_past は0件。今日の札・数値時間の選択は単体テストで別途確認した。

旧指標は往復移動を含まないため保存済み違反率・満足率を新値と直接比較できない。新指標では A/C/B35 の出発地未考慮が大半の違反の原因。B-any-1 の問数増加は stay と origin の追加、custom picker の併用、および移動を考慮した後の VOI 質問の差による。

B-any-1 の違反7人は、未申告条件等で体験が使えない6人と、30分以内の stay 近似による帰着超過1人（persona 166、希望16時までを日の入りまでの札で回答）。後者は評価ルールの許容差に起因する。違反なしで価値が合わない22人も満足に数えない。出発地の移動を入れることで選べる体験が減る。4人は no_plan。価値の天井は従来どおり体験単位の利用可能性で、往復込みの行程の成立を保証しないため、これも満足率の限界となる。backend/app の新しい確定バグとして報告すべき事象は確認していない。backend/app の変更なし。

value_coverage は intake を駆動せず、既に確定した条件から直接 plan するため変更不要。通常実行で1376プラン全件 ok、判定で禁止された体験の配置0、体験0件の ok 0。計画35の metrics.json と seconds 以外の全フィールドが一致した。単一価値の B は learn 87.5%、他5価値100%、C は全価値100%。2価値の平均 any は A 71% / B 100% / C 100%、all は A 16% / B 68% / C 51%（表示丸め）、いずれも前回と同じ。

実行:
- `backend/.venv/bin/python eval/stage2/sim_intake.py --run-name plan36 --n 240`（既定8 workers）
- `backend/.venv/bin/python eval/stage2/value_coverage.py --help`
- `backend/.venv/bin/python eval/stage2/value_coverage.py --run-name plan36`
- `cd backend && .venv/bin/pytest -q -p no:cacheprovider tests/test_sim_intake.py tests/test_dialogue_predicates.py tests/test_value_coverage_eval.py tests/test_plan36_origin_stay.py` — 153 passed。
- `git diff --check` — 通過。

対話スイートは指示どおり未実行。eval/dialogue/ の台本変更なし。docs/・CHANGELOG・backend/app の変更なし、コミットなし。

指定の `.superpowers/sdd/2026-10-27-36-origin-stay/task1-fullreport.md` はこの worktree に存在せず参照できなかった。計画本文・現行実装・計画36テストを確認して作業した。
