# 計画8：実験データの書き出しと、事実の答えが消える経路の修正（設計書）

作成 2026-10-18。対象は鳥海国定公園の観光エージェント（設計書 `2026-10-17-field-experiment-design.md` の後続）。
計画1〜7 は develop に入っている（`docs/21_stage2_design.md` §21.1〜§21.7）。

## 1. 何のために

論文の問いは「公園の情報を持ち、反応から嗜好を学ぶ特化エージェントは、汎用 LLM（ChatGPT）と比べてミスマッチを減らし
満足度を高めるか」。道の駅で参加者自身のスマホから使ってもらい、最後にアンケートに答えてもらう。

計画1 で参加者の会話・プラン（snapshot）・操作の記録（`events`）・嗜好は PostgreSQL に残るようになったが、
**読み出す手段が psql の生の SQL しかない**（README「配備のチェックリスト」の末尾）。実験後に
「参加者ごとに何を提案し、何を却下し、何を登録したか」をアンケート（受付番号＝ログイン ID）と突き合わせるには、
表計算ソフトで開ける形に書き出す道具が要る。

もう1つ、計画7 の Task 6 で見つかった経路（64問 S044）：LLM が検索して**事実の答え（安全の注意を含む）を書き終えたあと
に `plan_day` を呼び**、日付が無いので `need_date` の定型文（「いつ行きますか？」）で**答え全体が差し替えられる**。
安全の答えが消えうるので、実験の前に直す。

## 2. ゴール・やらないこと・失敗の定義

**ゴール**

1. 研究者がホストで1コマンドを打つと、参加者ごと・ターンごと・プランごと・操作ごとの CSV と、ざっと眺める用の
   Markdown の要約が、ホストのディレクトリに出る。
2. 事実の答えを書いたあとに `plan_day` が日付・時刻の聞き返しだけを返したターンでは、**答えを残したまま**聞き返しを
   添える（答えを消さない）。

**やらないこと**（v1 の非対象を引き継ぐ）

- アンケートの画面、管理者画面、ChatGPT 側の記録、公開（デプロイ）、宿泊・複数日。
- 統計処理（検定・集計の解釈）。書き出すのは数えた値と生の記録までで、分析は R／表計算で行う。
- 匿名化・仮名化以上の処理。表示名（参加者が自分で入れた名前）は既定で出さない（ログイン ID で足りる）。
- プロンプト・ツール定義の変更（6,400 トークンの予算は動かさない）。API の形の変更。

**失敗の定義**（技術的に動いても失敗）

- 数が合わない：CSV の件数が DB と食い違う、同じ操作が二重に数えられる、時刻が UTC のまま。
- 参加者の見たものと違う：プランの行が「参加者に表示された payload」ではなく内部の状態から再計算したもの。
- 修正 2 で、プランの説明文（コードが書く文）が LLM の文に置き換わる、または根拠の無い文が残る。

## 3. 書き出し（A）

### 3.1 使い方

```bash
make export-experiment                       # ./export/<JST の日時>/ に出る
make export-experiment SINCE=2026-11-01      # この日（JST）以降に登録した参加者だけ
make export-experiment IDS=K7M2P9QX,T37CXSVD # ログイン ID で絞る
```

- 中身は `docker compose exec -T backend python -m app.cli.export_experiment --out /tmp/export ...` と
  `docker compose cp backend:/tmp/export/. ./export/<日時>`。ホストから postgres のポートには届かないので
  backend のコンテナの中で動かす（評価の実行と同じ考え方）。compose の変更は不要。
- `export/` は `.gitignore` に入れる（参加者の記録はリポジトリに入れない）。
- オプション：`--since YYYY-MM-DD`・`--until YYYY-MM-DD`（登録日、JST、until はその日を含む）、`--ids A,B`、
  `--with-names`（表示名の列を足す）、`--out DIR`。
- 空の結果（参加者 0 人）でもヘッダだけの CSV と要約を出し、終了コードは 0。DB に届かなければ 1 行のエラーで終了コード 2。
- 書き出しは「その時点の記録」。利用中に走らせてもよいが、表どうしの厳密な同時刻の一貫性（1つの読み取りトランザクション）は
  求めない。実験では参加者が終わったあと（その日の終わり）に走らせる前提で、README にそう書く（私の判断）。

### 3.2 出すファイル

すべて UTF-8（BOM 付き。Windows の Excel で日本語が化けない）、時刻は JST の `YYYY-MM-DD HH:MM:SS`、
区切りはカンマ、複数の値を1セルに入れるときは `;` 区切り。

**`participants.csv`**（参加者1人＝1行）

| 列 | 中身 |
| --- | --- |
| `login_id` | ログイン ID（アンケートの受付番号） |
| `lang` | `ja`／`en` |
| `registered_at` | 登録日時 |
| `first_seen` / `last_seen` | 最初の発話と最後の発話・操作の時刻 |
| `active_minutes` | `last_seen − first_seen`（分、小数1桁） |
| `conversations` | 会話の数 |
| `user_turns` | 利用者の発話の数（`/plan` の操作の記録の行は除く。答えが保存されなかった発話も含む） |
| `unanswered_turns` | 答え（assistant の行）が無い発話の数（切断・障害。`plan_turns`／`question_turns` には入れない） |
| `plan_turns` | プランを組んだ・聞き返したターンの数（assistant の `meta.plan` が真） |
| `question_turns` | それ以外のターン（検索で答えたターン） |
| `turns_to_first_plan` | 参加者の全会話を時刻順に並べ、最初に `status = ok` の snapshot（`/chat` でも `/plan` の操作でもよい）が出るまでの利用者の発話の数（出なければ空） |
| `snapshots` | プラン（snapshot）の数 |
| `ev_plan` `ev_chip` `ev_remove` `ev_set_condition` `ev_recompute` `ev_pin` `ev_unpin` `ev_restore` `ev_undo` `ev_save` `ev_unsave` `ev_route` | 操作の種類ごとの件数（`events.kind`） |
| `remove_not_interested` `remove_too_hard` `remove_visited` `remove_none` | 却下**操作**の累計を理由ごとに数える（`events.data` には対象と理由が無いので、`events.snapshot_id` で結んだ snapshot の `action`（`kind = remove`）から取る。undo で戻した・同じ体験をもう一度却下したものもそれぞれ1件。「今も却下されている体験」は `plans.csv` の最後の行の `dismissed` で分かる） |
| `proposed_activities` | 表示したプランの枠に入った体験 id の種類数（重複なし） |
| `proposed_ids` | その id（`;` 区切り） |
| `dismissed_ids` | 却下した体験 id（`;` 区切り） |
| `saved_plans` | 登録したプランの数（削除済みを除く） |
| `saved_activity_ids` | 登録したプランの体験 id（`;` 区切り、重複なし） |
| `last_plan_status` / `last_plan_date` | 最後の snapshot の `status` と日付 |
| `interests_initial` | オンボーディングで選んだ関心（嗜好の `interests` のうち `status = confirmed` で `n` が初期値のもの。取り方は実装で決める） |
| `interests_final` | 書き出し時点の嗜好の `interests`（`tag:mean` を `;` 区切り、小数2桁） |

**`turns.csv`**（利用者の発話1件＝1行。会話の順）

`login_id, conversation_id, turn_no, asked_at, user_text, answered_at, assistant_text, plan, plan_status, snapshot_id, tools, citations, replace_reasons, lang`

- `tools` は assistant の `meta.tools[].tool` を `;` 区切り、`citations` は出典の数、`replace_reasons` は `meta.replace_reasons`。
- `/plan` の操作の記録の行（`meta.kind` が操作の記録）は `turns.csv` に入れず `events.csv` に出る。
- 発話と答えの対応は「同じ会話で、その発話の次の assistant の行」。答えが無い発話は assistant の列を空にして出す。
- 本文は改行をそのまま入れる（CSV の引用で扱う）。切り詰めない。

**`plans.csv`**（snapshot 1件＝1行）

`login_id, conversation_id, seq, snapshot_id, created_at, trigger, kind, status, date, mode, area, morning, afternoon, slots_other, excluded, dismissed, saved, undo_of`

- `morning`／`afternoon`／`slots_other` は枠の体験 id（複数は `;`）。枠の名前はデータの `SlotName` に従う。
- `saved` はその snapshot を登録したか（削除済みを除く）。`excluded`／`dismissed` は件数。
- 参加者が**見た**ものを出す：`payload` から読む。`state` からの再計算はしない。

**`events.csv`**（`events` 1件＝1行）

`login_id, conversation_id, event_id, created_at, kind, snapshot_id, trigger, action_kind, target, reason, detail`

- `target`・`reason` は、`data.action_kind` がある操作の記録（plan・chip・remove・set_condition など）だけ、`snapshot_id` で結んだ snapshot の `action` から取る：`target` は `activity_id`／`chip_id`／`key` の最初にあるもの、`reason` は `action.reason`。`save`・`unsave`・`route` は（結んだ snapshot に `action` があっても）どちらも空。`detail` は `data` の残り（`snapshot_id`・`trigger`・`action_kind`・`undo_of` を除く）を JSON のまま。
  `route` は `origin_mode` と候補の id を `detail` に残す。

**`summary.md`**

- 書き出した日時・絞り込み・参加者数・会話数・発話数・snapshot 数・登録数の合計。
- 参加者ごとの1行の表（`login_id`、言語、発話、プラン、却下、登録、所要分）。
- 列の説明（上の表の短縮版）。研究者がこの1枚で中身を思い出せるように。

### 3.3 置き場所と層

- 集計は `app/usecases/experiment_export.py`：行（dataclass）の列から上の表を作る**純粋な関数**。DB を知らない。
  メモリの Repos（`repos_memory.py`）で単体テストできる。
- 読み出しは `Repos` の追加（`list_users(since, until, ids)`、`list_events(user_id)`、`list_user_snapshots(user_id)`、
  `list_user_saved(user_id)` など、必要な最小限）。`repos_pg.py` と `repos_memory.py` の両方に実装し、既存の
  Protocol のテストに並べる。
- 入口は `app/cli/export_experiment.py`（引数の解釈・ファイルの書き出し・終了コード）。`app/cli` は routers と同じ
  「薄い入口」として扱い、`app.crud` を直接 import しない（Repos は `app.core.startup.get_repos` 相当の作り方で得る）。
  `tests/test_layering.py` に `cli` の規則（routers と同じ禁止）を足す。
- Makefile に `export-experiment` を足し、README の「研究者が記録を読むとき」の SQL の例をこのコマンドの説明に置き換える
  （SQL の例は「生で見たいとき」として残してよい）。

### 3.4 テスト

- 純粋な集計：メモリ Repos に参加者2人（ja・en）、会話・発話・snapshot（ok／need_date）・却下（理由つき）・登録・
  ルートの記録を入れ、`participants.csv` の各列の値を固定して確かめる。空（0 人）のとき。`--since`／`--ids` の絞り込み。
- CSV の形：BOM・改行入りの本文・`;` 区切り・JST。
- `turns.csv` の順序と、`/plan` の操作の記録の行が入らないこと。
- pg の読み出しは既存の pg テストの流儀に従う（DB が無ければ skip）。

## 4. 事実の答えが消えない（B）

### 4.1 今の挙動（`chat_turn.py`）

ターンの中で `plan_day` が呼ばれると `plan_mode` になり、LLM の本文は捨ててコードが書く説明文（`plan_answer_text`）に
差し替える。`plan_day` の前に流れてしまった前置き（`preamble_leaked`）も同じく差し替える。例外は
`asks_fact_beyond_plan(user_text)` が真のとき（発話が「プランと一緒に事実も聞いている」形）で、このときだけ LLM の
文を `_fact_paragraph`（通常のターンと同じ照合）に通して説明文の後ろに付ける。

S044「獅子ヶ鼻湿原を一人で早朝に散策したいのですが」はこの形に当たらず、LLM が検索（grep）で正しい答えを書き終えた
あとに `plan_day` を呼び、`need_date` の聞き返しだけが残った。

### 4.2 直し方（規則）

次の**3つが全部**成り立つターンは、LLM が `plan_day` の前に書いた本文を「事実の段落」として残す：

1. `plan_day` の結果が**聞き返しだけ**（`status` が `need_date` か `need_time`、枠が無い）。
2. そのターンで `plan_day` の**前に**検索系のツール（`plan_day` 以外）が走った（`tools_used` の順序で判定）。
3. `plan_day` の前に LLM が書いた本文が空でない（流れた前置き、または猶予窓に残っていた文）。

このとき本文は `説明文（聞き返し） + "\n\n" + 事実の段落`。事実の段落は既存の `_fact_paragraph` に通す（照合で
根拠の無い数字・名前を落とす）。**照合の結果が「根拠が無い」の定型文になったときは段落を付けない**（聞き返しの下に
「確認できませんでした」を出さない。この経路だけの扱い）。順序を「聞き返しが先」にするのは、画面が吹き出しの先頭の
聞き返しを区画との重複として隠し、残りの段落だけを吹き出しに出すため（§21.6 の仕組みをそのまま使う）。

成り立たないときは今のまま（プランが組めたターンの LLM の文は捨てる。`test_llm_text_after_plan_day_is_never_shown`
などの既存テストは変えない）。

### 4.3 テスト

- `tests/test_chat_plan.py` の流儀（偽の LLM とツール）で：grep → 本文 → `plan_day`（日付なし）の順に動くターンで、
  最終の本文が「聞き返し + 空行 + 事実の段落」になり、`answer_replace` の理由に `plan_updated` が入る。
  照合で根拠無しになる本文のときは聞き返しだけ。`plan_day` の前に検索が無いときは今までどおり聞き返しだけ。
  `status = ok` のときは今までどおり説明文だけ。英語（`lang = en`）でも同じ形。
- 64問の S044 を3回（`eval/shishigahana_eval.py --ids S044`）：3/3。64問・46問の全体を1回（基準：64/64 または
  計画7 の 63/64 の S044 分が戻ること、46問は §21.7 の値）。プロンプトは変えない。

## 5. 文書

- `docs/21_stage2_design.md` §21.8：作ったもの、列の定義（§3.2 を写す）、修正 B の規則、テスト数、評価の数、残る制限。
  §21.7 の残る制限から S044 の行を外す。
- README：`make export-experiment` の説明（配備のチェックリストの末尾）。
- `docs/04_api.md`：API は変わらないので触らない。CHANGELOG に1項目。

## 6. 制約（全計画に共通。索引 `2026-10-17-00-index.md` と同じ）

層構成（`tests/test_layering.py`）、固定のプロンプト＋ツール定義 6,393/6,400 のまま、`plan()` は純粋、
日本語の出力は変えない、既存テストを通す（backend 2,235 件・frontend 317 件）、コミットの末尾のトレーラー、
日本語のコメント・docstring。

## 7. 作り手に任せること

（§3.2 の却下の数え方・答えの無い発話・`turns_to_first_plan` の定義・同時刻の一貫性は、作り手の確認を受けて私が決めた。
変えたければこの文書を直す。）

- CSV のライブラリ（標準の `csv` で足りる）、dataclass の分け方、`Repos` の追加メソッドの正確な名前。
- `interests_initial` の取り方（嗜好の `history` か、オンボーディング直後の値の見分け方。無理なら列を空にして
  §21.8 に書く）。
- 修正 B で「`plan_day` の前に LLM が書いた本文」をどこから取るか（`answer` に流れた文、猶予窓の `streamer`、
  `held` のいずれか。`preamble_leaked` の分岐の近くで判定するのが自然）。
- 要約 Markdown の体裁。
