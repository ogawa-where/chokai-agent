# 変更の記録

詳しい設計と判断は `docs/21_stage2_design.md`（Stage 2）と `docs/superpowers/specs/`・`docs/superpowers/plans/`。

## 2026-10-19 体験データの鮮度の更新と対話のテスト台本（21編 §21.11）

- 体験4件とお知らせ6件を出典つきで更新し、翌季未公表18件を明記。鮮度の警告は28件から22件へ
- クマダスをブラウザで確認し、NTC-0004 の2市の目撃件数・期間・確認日を更新
- 決定的なL1台本220件と実LLMのL2台本80件を整備。通常は3回中2回、安全ケースは3回すべての合格を要求
- 否定・英語の安全条件・「日曜も」・空の計画引数での質問・英語の相対日付を修正
- 宿泊・複数日の要望に日英の日帰り案内を追加し、案内の重複を抑制。要望の後の「なぜ」質問の検索制限を記録
- L1は220/220ケース（pytest 221 passed）、L2初回71/80→最終×3は79/80（98.8%）、安全8ケースはすべて3/3。backend 2772 passed、プロンプト6,393トークン。64問・46問は評価中。残る関心抽出のLLM限界と、重複ツール呼出し・1バッチ内の plan_day の制限を記録

## 2026-10-18 リポジトリ全体のレビュー（21編 §21.10）

- 同時生成を利用者ごとに1件・全体で既定4件に制限し、混雑時の案内を日本語・英語で表示
- 発話2,000字・履歴6,000字・操作の文字列200字の上限を設け、ツール結果の予算を履歴の分だけ減らす
- セキュリティヘッダと API の no-store、外側 nginx の auth／chat 回数制限の見本を追加
- 発話に無い時刻を LLM が補っても確定条件に採らない
- プランの操作中はチャットを送らないよう、入力と操作の busy を共有
- エンジンの固定と「避ける」の矛盾、営業時間と所要時間の判定、ハイフンの無い電話番号の照合を修正

## 2026-10-18 配備の準備（計画9、21編 §21.9）

- 出発点の既定を道の駅おおうち「ぽぽろっこ」（ORG-0006）に変更し、座標の出典を記録
- `compose.prod.yaml` と `PROD=1`、doctor の公開用3項目、外側 nginx の見本を追加
- `db-backup`・`db-restore`・`db-reset`・`day-end`、当日の手順書（22編）を追加。実験の記録は reset 以降の全員、終了時は累計受付数と照合

## 2026-10-18 実験データの書き出しと事実の答えの保持（計画8、21編 §21.8）

- `make export-experiment`：参加者・発話・提示したプラン・操作の CSV（BOM 付き UTF-8、JST）と要約の Markdown を
  ホストの `./export/<日時>/` に書き出す（`SINCE=`・`UNTIL=`・`IDS=`・`WITH_NAMES=1` で絞る）。backend のコンテナの中で動く
- 事実の答えを書いたあとに LLM が `plan_day` を呼び、日付・時刻の聞き返しだけが返ったターンでは、検索を経た答えを
  聞き返しの下に残す（64問 S044 の経路。照合で根拠が無ければ付けない）
- `interests_initial` は最初のプランの `plan_state` の関心から取る（オンボーディングの選択の近似）
- プロンプト・ツール定義・API のイベントの形は変えていない。`answer_replace` の `reasons` に `place_name`・`internal_id` を足した（追加だけ。
  英語の地名の照合でターンが止まる既存の不具合の修正）

## 2026-10-18 英語フローの補強（計画7、21編 §21.7）

- 英語の日付（tomorrow・next Saturday・Oct 25・in 3 days・late October）と時刻（from 2 pm・by 4 pm・this afternoon・
  from noon・until sunset）の語句をコードが解く。日本語の解釈は変えていない
- 英語の事実の質問（What time does … close?・parking・toilet など）、別の日の合図（a plan for Sunday as well）、
  日付の提案（how about tomorrow?）を日本語と同じ分岐にした
- 解けない日付・時刻の語句（"the 25th"、聞き返しへの裸の "2"）は、そのことを1行で伝える（ja・en）
- 時刻の聞き返しへの裸の数字に LLM が補った時刻は採らない
- 最終レビューの修正：解けなかったことの1行は質問の後ろ（吹き出しと重複しない）、"2 o'clock"・"early afternoon"・
  "1 to 2 hours"・文中の "too"・"the sun." などの誤読を直した
- プロンプト・ツール定義・API のイベントの形は変えていない。`answer_replace` の `reasons` に `place_name`・`internal_id` を足した（追加だけ。
  英語の地名の照合でターンが止まる既存の不具合の修正）

## 2026-10-18 実地実験に向けた変更（21編 §21）

設計書 `docs/superpowers/specs/2026-10-17-field-experiment-design.md`、計画 `docs/superpowers/plans/2026-10-17-00-index.md` の6つ。

- **保存**（計画1、§21.1）：PostgreSQL（SQLAlchemy・Alembic）に利用者・セッション・会話・発話・プランの snapshot・
  嗜好・登録したプラン・操作の記録（`events`）を保存する。`/chat` は `{conversation_id, message}` だけを受け、履歴と状態は
  サーバが読む。ログインはサーバが発行するログイン ID だけ（パスワード・個人情報なし）
- **登録・ログイン・関心のオンボーディング**（計画2、§21.2）：`/register`・`/login-id`・`/onboarding`・`/login` の画面
- **プランの登録・マイプラン・元に戻す**（計画3、§21.3）：`/plans/saved`、`/my-plans` の画面、`PlanAction.kind = "undo"`
- **出発・終了時刻と計画中の対話**（計画4、§21.4）：今日・明日は出発時刻を聞いてから組む（`need_time`）、終了は 17:00 と
  日の入りの早い方まで。表示中のプランへの質問では組み直さない。要望＋質問には両方に応える。「別の日のプランも」で
  新しい相談を勧める
- **ルート検索**（計画5、§21.5）：OSRM（compose の `osrm`）、`POST /route`・`GET /route/origins`。移動時間は表示だけ
- **英語対応**（計画6、§21.6）：判定規則 103 件・確認先 31 件の英訳（`text_en`・`label_en`）、画面とコードが作る文の
  ja／en の辞書、`users.lang` と `PUT /auth/lang`、画面右上の JA | EN

互換性：`/chat` の要求の形が変わった（履歴と `plan_state` を送らない）。`/chat`・`/plan`・`/conversations`・`/plans/saved`・
`/route` はログイン必須。設定 `MAX_REQUEST_MESSAGES`・`PLAN_LOG_PATH` は廃止、`DATABASE_URL`・`COOKIE_SECURE`・
`OSRM_BASE_URL`・`OSRM_TIMEOUT_S`・`OSRM_ENABLED` を追加（04編 §4）。配備の前に README「配備のチェックリスト」を見る。
