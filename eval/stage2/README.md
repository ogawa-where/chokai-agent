# 計画エンジンと嗜好学習の評価

模擬利用者による重み・しきい値の評価（E3・E5・E6）と、LLM の引数の取り出しの評価（E1'）の実行手順です。ここでの E 番号は `docs/evaluation.md` の質問集の E 番号とは別です。実行すると結果が `eval/stage2/results/` に出ます（git 管理外）。安全の検査の結果は `docs/evaluation.md` にあります。

## 1. 評価の指標と選び方

値の選び方は、結果を見る前に決めた規則で機械的に行います。

| 記号 | 指標 | 向き |
| --- | --- | --- |
| M1 | 採用までの往復数（模擬利用者が操作した回数。上限10回で採用に届かなければ 11 として平均） | 小さいほど良い |
| M2 | 意図しない変化（操作の対象でない「隠れた好み」の体験が、操作のあとプランから消えた件数／会話） | 小さいほど良い |
| M3 | 採用率（10回以内に採用） | 大きいほど良い |
| R1 | 雨の日版の枠に入った体験のうち W0・W1（屋内・雨でもよい）の割合 | 大きいほど良い |
| R2 | 雨の日版で、午前・午後のどちらかが「自由時間」のプランの割合 | 小さいほど良い |
| F1 | 午前が自由時間で昼・午後に体験があるプランの割合 | 小さいほど良い |

1. **チップの重み {1,2,4} × 推定の重み {0.5,1}**：M1 最小の組を採る。M1 の差が 0.05 以内は同点とし、M2 の小さい方。なお同点なら文献の値（チップ 2）と、そのときの推定の重みに近い方
2. **SECONDARY_MATCH・PAIR_MIN_SCORE・PAIR_WEIGHT・LIKED_MIN**：1 で決めた重みのまま1つずつ動かし、M1 → M2 の順で比べる。M1 の差 0.05 以内かつ M2 の差 0.02 以内は同点とし、**現行の値を残す**（変える根拠が無い変更はしない）
3. **RAIN_OUTDOOR {0.5,0.7,0.85,1.0}**：雨の予報の日で、R2 が 1.0（ペナルティなし）より 2ポイント以上悪くならない値のうち R1 が最大のもの。R1 の差 2ポイント以内は同点とし現行の値
4. **MORNING_TOLERANCE {0,0.02,0.05,0.1}**：F1 が最小値から 1ポイント以内の値のうち最も小さいもの
5. どの値も、安全の不変条件（`-m slow`、43,800 プラン）が違反0件であること
6. E5（保持）は違反0件が合格。E6（反応の誤り 10%・20%）は、採用率の落ち方が「規則表だけの方式（A）」以下なら合格
7. **E1'**：軸ごとの適合率（コードの照合のあと）が 0.8 未満の軸は LLM の経路から外す（チップだけにする）。作り話（根拠の語句が発話に無い項目）がコードの照合のあとに1件でも残れば不合格

## 2. 動かし方

```bash
# 模擬利用者（LLM なし。ホストの backend の venv）
backend/.venv/bin/python eval/stage2/grid.py weights                             # E3: チップ×推定の重み
backend/.venv/bin/python eval/stage2/grid.py engine '{"W_CHIP":1.0,"W_INF":0.5}' # E3: 計画エンジンのしきい値
backend/.venv/bin/python eval/stage2/grid.py shape  '{"W_CHIP":1.0,"W_INF":0.5}' # 雨の日版・午前の空き・2件目
backend/.venv/bin/python eval/stage2/grid.py e6     '{"W_CHIP":1.0,"W_INF":0.5}' # E6: 反応の誤り 10%・20%
backend/.venv/bin/python eval/stage2/e5_retention.py                             # E5: 保持
# → eval/stage2/results/grid.json・e5.json（どれも数分。32コアで grid 全部 約8分）

# E1'（実際の LLM。vLLM はホストの 127.0.0.1:8000 から届かないので、backend のイメージでコンテナの網から）
docker run --rm --network chokai-agent_default --user "$(id -u):$(id -g)" \
  -v "$PWD":/repo -w /repo -e PYTHONPATH=/repo/backend:/repo/backend/tests \
  -e VLLM_BASE_URL=http://vllm:8000/v1 -e HOME=/tmp \
  chokai-backend:local python eval/stage2/extraction_eval.py --run-name e1-full
# → eval/stage2/results/extraction/<run-name>/{raw.jsonl,metrics.json}（100件で約15分）

# 規則・データで決める値（模擬利用者では決められないもの）
backend/.venv/bin/python eval/stage2/hypotheses.py season        # 例年の期間の境目と年度の値のずれの集計
backend/.venv/bin/python eval/stage2/hypotheses.py radius        # 地域内の最大距離
backend/.venv/bin/python eval/stage2/hypotheses.py sensitivity   # 1年×10条件×6嗜好＝21,900プラン×16設定（32コアで約1.5分）
backend/.venv/bin/python eval/stage2/area_mention_eval.py --out results/area_mention_after.json
# 比較したいとき: AREA_MENTION_MODULE=<別の `area_mention` を持つファイル> を付けて --out results/area_mention_before.json
# → results/hypotheses.json・area_mention_{before,after}.json
```

| ファイル | 中身 |
| --- | --- |
| `extraction_set.jsonl` | E1' の発話の集合（最初の依頼・表示中のプランへの直し・体験価値の取り出し V001〜V020）と正解。`gold` は発話から取り出すべき値、`optional` はどちらでもよい値（取り出しても誤りに数えない）。`youngest: child_any` は「子ども」だけで年齢の無い発話（未就学〜中学のどれでも正解） |
| `extraction_eval.py` | E1' の実行器。アプリと同じ LLM の呼び方（`build_llm`・ツール・`tool_choice=required`・システムプロンプト＋「現在のプラン」）の最初の1手の `plan_day` の引数を、そのまま（before）と、コードの照合 `apply_args`（`backend/app/usecases/planning/apply/apply_args.py`）のあと（after）で採点。gold に `values` がある項目は、before＝plan_day の引数 values、after＝apply_args（キーワード ∪ 照合した LLM）のあとの state.values の向きで採点し（`value_like`・`value_dislike`）、作り話は `values_no_evidence_*` に別に数える |
| `sim.py` | 規則の模擬利用者（18型）と、プランの形の指標 |
| `grid.py` | 値のグリッド |
| `e5_retention.py` | E5 |
| `hypotheses.py` | 例年の期間の境目・地域内の距離・季節タグ無し／タクシーだけの感度の集計 |
| `area_mention_eval.py`・`area_mention_set.jsonl` | 発話の地名 → 地域（`area_mention`。`backend/app/usecases/planning/read/area_mentions.py`）の正解率。かな・混ぜ書き・誤記、駅、道の駅、登山口、見どころ、道路、出発地、並べた地名、地域にまたがる語・一般語・ふつうの言葉を含む |
| `value_coverage.py` | 体験価値の被覆率（§4） |
| `value_answer_eval.py`・`value_keyword_eval.py`・`value_set_plan35.jsonl` | 体験価値の取り出し（保留中の問いの扱い → キーワード → 分類器の流れ、キーワードだけ）の評価 |
| `sim_intake.py`・`writer_live.py` | 聞き取りの模擬利用者による比較（LLM なし）と、問いを選び言う LLM を実モデルで試す評価 |
| `results/` | 実験の出力の置き場（実行時に作る。git 管理外） |

## 3. 模擬利用者（E3・E6）

- 1年の毎日（365日）× 18型 = 1設定あたり 6,570 会話。今は固定の時刻（テストと同じ）、天気は作り物（晴れ／雨）
- 型（隠れた嗜好。+1 好き／−1 要らない）: 寺社（チップ）／チップは湿原・実は寺社／チップは滝・実は食（外すだけの人）／滝（推定）／推定を誤った（「自然」→湿原、実は滝）／湿原＋寺社（足し算）／食・山は要らない／未就学の子と温泉・滝／車なし・寺社／しっかり・山／らく・湿原（F3 以上は「きつそう」）／ドライブ・温泉は要らない／小学生と雪／最初に何も言わない食／好きな関心の中でも体験を個別に外す人4型（滝・湿原はチップ、寺社・滝＋食は推定）
- 反応（1回に1つ）: きつそうな体験を外す → 要らない体験を「興味がない」で外す → 好みの体験が足りなければ、まだ押していない好みのチップ（チップを使う人）か、好きでない体験を理由なしで外す → 無ければ採用。上限10回
- 採用の条件はデータだけで決める（設定によらない）: 地域ごとに、判定を通る「好みが主タグの体験」の種類と数（2まで）を数え、最も多い地域の値
- 意図しない変化（M2）: 操作の対象でない「好みの体験」が、操作のあとに消えた件数
- E6: 反応の 10%・20% を誤らせる（外す対象を好みの体験にする／チップの関心を取り違える）。方式 A（規則表だけ）は「興味がない」で即 avoid、チップで即 mean=+2
- E5（保持）: 6つの最初の条件×73日×晴れ・雨×2系列の会話で、外す（行った・理由なし・好みでない関心の「興味がない」）・固定・固定を外す・ほかの地域で・雨／晴れの日版・別の関心のチップ・自由文の経路で LLM の誤った引数（根拠の無い「ペットなし」・発話に無い evidence・否定の語の無い「嫌い」）を入れ、V1 条件・V2 確定の関心・V3 avoid と外した体験・V4 判定・V5 固定の違反が0件かを検査する

## 4. 体験価値の被覆率（目的のミスマッチの代理指標）

```bash
cd backend && .venv/bin/python ../eval/stage2/value_coverage.py --run-name <名前>
# → eval/stage2/results/value_coverage/<run-name>/{metrics.json,report.md}（LLM なし。1,376 プランで数秒〜1分）
# 小さい確認: .venv/bin/pytest -q tests/test_value_coverage_eval.py（1日×2つの価値）
```

- 日付は 2026-11〜2027-10 の毎月15日（12日）＋盛りの4日（2027-05-03 GW・雪の回廊、07-24 高山植物、08-14 お盆・祭り・海、10-09 紅葉）。now＝前日 20:00 JST、天気 None（晴れ扱い）。大人2人・体力ふつう・出発 9:00・終了は既定、車あり／車なし。地域は全部
- 訪問者は価値1つ（6）と2つの組（15）。値の問いと同じ `apply_action(set_condition values)` で選ぶ（重みは backend のまま）
- A＝価値なし、B＝価値を選んだ（採点だけ）、C＝B＋`experience.decide` の最初の札を選んだ（`set_condition focus`）
- 被覆率＝組めたプランのうち、どれかの枠の体験がその価値にタグ 2（中心）を持つ割合（組は any＝どちらか・all＝両方）。≥1 も出す。天井＝判定を通る（組める）体験のどれかがタグ 2 を持つ日の割合。判定に止められた体験が置かれた件数は 0 であることを assert する
- タグは `experience_tags.json` の値を使う。タグが変われば再実行する
