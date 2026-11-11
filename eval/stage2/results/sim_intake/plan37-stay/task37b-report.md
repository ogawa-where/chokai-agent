Task 37b 最終報告

変更したファイル
- backend/app/usecases/planning/stay.py：ほかの日の2番目に「10時から」を追加（全5択）。
  from540〜from900を受け付け、fullと同じ日の入り／day_endを終わりに使う。
  日英の自由文を対応するfrom<h*60>へ。返答は「10時からですね。」等。
- backend/app/usecases/planning/engine.py、backend/app/usecases/plan_day.py：
  渡された日付で今日かを判定し、今日の文の読み取りを保つ（時計読み取り追加なし）。
- backend/tests/test_plan36_origin_stay.py：5択・全ラベル・範囲・自由文・今日・記録／書き出し。
- backend/tests/test_dialogue_predicates.py：10時〜日の入りはfrom600、9時はfullを確認。
- frontend/test/origin-stay.test.tsx：日英5択・flex-wrap・選択時のactionと回答を確認。
- eval/stage2/results/sim_intake/plan37-stay/：240人のpersonas/runs/metrics/reportと本報告。

Ruling: 新しい札は今日以外だけ — 今日の「今から」と既存の読み取りを保つため — cost if wrong: 今日も10時を選びたい人は時刻選択が必要。
Ruling: 終わりはNone（fullと同じ） — contextの既存の日の入り／17時の上限を使うため — cost if wrong: 明示的な終了時刻を期待する連携先はcontextで解決が必要。
Ruling: from系の自由文もhistoryにfrom600等を記録 — タップと同じ選択として測れるため — cost if wrong: この新形式ではchoiceだけから文入力かを区別できない。
Ruling: フロントの実装は変更なし — QuestionCardはflex-wrap、16pxの文字と短い札で既存の形式に収まる設計のため — cost if wrong: 実機での幅確認が追加で必要。
Ruling: 8時の札は追加しない — 9時より前に開始できないため — cost if wrong: 8時開始の人の追加操作は残る。

確認した既存の経路
- engine special actionsとintakeはstay:接頭辞で処理し、個別の列挙は不要。
- conversationsはhistory.targetをchoiceに記録。exportはevent.dataをdetailにそのまま保持。
- dialogue_runnerはapply_stayで全候補の時刻を比較し、新しい札も自動で選ぶ。変更不要。
- intakeAnswer.ts／i18n.ts／useRouteSearch.tsはstayのID／ラベルを列挙しない。
- gates／verify／組み方／固定プロンプト／ツール定義は変更なし。

測定（seed 35、240人。before=plan36/metrics.json、after=plan37-stay/metrics.json）
全Bフローのcustom_picker_rate：0.5875→0.3750（141→90人、−21.25pt）。
全Bフローの滞在質問1タップ：41.25%→62.50%（99→150人、＋51人）。
以下は「質問平均 before→after；違反率 before=after；満足率 before=after」。
- B-any-1：7.383333→7.170833；2.083333%；94.166667%。
- B-any-2：7.291667→7.079167；2.916667%；93.750000%。
- B-any-3：7.250000→7.037500；2.916667%；93.750000%。
- B-feasibility-1/2/3（各々）：7.125000→6.912500；4.166667%；92.916667%。
- A／B35／C：custom picker・質問平均・違反率・満足率すべて変更なし。
- 8時開始＋日の入り終了は16/240人（6.666667%）。8時の札が仮に使えれば助かる層。
  分布上の期待値は15%×60%=9%。実測は上記16人。

試験コマンドと結果
- cd backend && timeout 600 .venv/bin/pytest -q -p no:cacheprovider tests/test_plan36_origin_stay.py tests/test_dialogue_predicates.py tests/test_prompt_budget.py
  最終198 passed（prompt budget含む）。初回stay単独98 passed。
- cd frontend && npx vitest run test/origin-stay.test.tsx && npx tsc --noEmit
  通常起動は共有node_modules/.vite-tempへの書き込みがEROFSで失敗。
  --configLoader runnerのみの再試行は既存設定の__dirnameで失敗。
  同じ設定の__dirnameだけ絶対パスにした一時設定で実行：
  npx vitest run test/origin-stay.test.tsx --config .vitest-plan37.config.ts --configLoader runner && npx tsc --noEmit
  11 passed、tsc成功。一時設定は削除済み。
- backend/.venv/bin/python eval/stage2/sim_intake.py --run-name plan37-stay --n 240：成功。
- git diff --check：成功。

置き換えた既存のassertion
- 今日以外のstayのID列：4択→5択（fullの直後にfrom600）。要求された選択肢追加のため。
- parse否定例「9時から」→「8時から」。9時は新たに対応するため。8時は従来どおり否定。
- その他の既存assertionの緩和・削除なし。

未完了／制限
- 390pxのChrome実描画確認：起動時setsockopt Operation not permitted／SIGTRAPで実行不可。
  VitestはDOMの5択・折り返しクラス・送信を確認するが、実寸や横スクロールは測れない。
- 全スイートと実ネットワーク対話評価は統括側。commit／docker／TestClientの使用なし。
