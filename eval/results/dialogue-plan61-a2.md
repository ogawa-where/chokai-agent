# 計画61-A2 再採点結果

アプリのコードは変更していない。runner・述語・探索台本・その試験と検証のみ変更。

関連試験: 227 passed。台本検証: 78 scripts / 244 turns。`git diff --check` 成功。

| 記録 | 失敗なし台本（スキップ可） | 全ターン実測で合格 | 合格ターン / 採点対象 | スキップ |
|---|---:|---:|---:|---:|
| p61r0s0 | 8/26 | 8/26 | 32/60 | 22 |
| p61r0s1 | 7/26 | 6/26 | 27/50 | 30 |
| p61r0s2 | 6/26 | 4/26 | 25/56 | 26 |

元の transcripts.jsonl は保持し、各ディレクトリの rescored.jsonl に採点結果を保存した。個別結果は dialogue-p61r0s0.md〜2.md に記載。

測り方に起因する失敗: answer.lang 99→0、question.key 87→0、transport 66→0。

旧 runner が tap key 不一致で送信しなかった操作は、後続の実モデル応答が存在しない。transport 失敗として再計上せず、tap_mismatch と「再実行が必要」を記録して採点対象外とした。until_key の対象設問を旧記録で確認できない回答と、その前提に依存する後続回答もスキップした。スキップはターン合格数に含めていない。失敗なし台本数はスキップを許した集計なので、全ターン実測での合格数も別に示す。

残存失敗（述語別。1ターンに複数の失敗あり）: turn.not_dead_end=31、question.has_free_text=20、question.not_repeat_prev=18、answer.questions_max=3、plan.party.has_car=2、answer.regex=39、answer.max_sentences=2、plan.origin=3、question.key_not=1、question.not_regex=3、plan.date=1、plan.end=1。

再現コマンド:

```sh
backend/.venv/bin/python -m pytest backend/tests/test_dialogue_explore61.py backend/tests/test_dialogue_predicates.py backend/tests/test_intake_runner.py backend/tests/test_e2e_runner.py -q
backend/.venv/bin/python eval/dialogue/validate_explore61.py
for n in 0 1 2; do
  backend/.venv/bin/python eval/dialogue_runner.py --cases eval/dialogue/explore61.jsonl --rescore eval/e2e_results/dialogue-p61r0s$n
done
```

追加で実施した test_dialogue_l1.py を含む広い試験は終盤で進行が止まったため中断した。上記の関連試験227件は独立して再実行し完了。
