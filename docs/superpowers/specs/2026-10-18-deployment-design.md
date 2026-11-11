# 計画9：配備の準備（設計書）

作成 2026-10-18。鳥海国定公園の観光エージェント。計画1〜8 は develop に入っている（`docs/21_stage2_design.md` §21.1〜§21.8）。

## 1. 何のために

実地実験は**道の駅おおうち「ぽぽろっこ」**（秋田県由利本荘市岩谷町字西越36、国道105号沿い、JR 羽後岩谷駅に隣接）で行う。
参加者は自分のスマホで、HTTPS の URL を開いて使う。HTTPS と外側のリバースプロキシ（nginx）は利用者（研究者）が
このサーバ（mafu）に自分で用意する——やり方は分かっている。URL を知った人なら誰でも登録できてよい（登録のゲートは入れない。
URL は参加者にしか渡さず、期間も短い）。

この計画は、その公開に向けて**アプリ側で整えておくこと**をまとめる：出発点の候補にぽぽろっこを足す、公開用の設定を1か所に、
外側 nginx に要る設定の見本、バックアップ、当日の手順書。

## 2. ゴール・やらないこと・失敗の定義

**ゴール**

1. ルートの「道の駅から」の既定がぽぽろっこになり、座標の出典が残る。
2. `docker compose -f compose.yaml -f compose.prod.yaml up -d` で、公開用の設定（`COOKIE_SECURE=true`、frontend の
   ポートを `127.0.0.1` だけに束縛）が有効になる。`make doctor` が公開前の確認を出す。
3. 外側 nginx の設定の見本（SSE を通す）を README に置く。
4. `make db-backup` / `make db-restore FILE=` が動く。
5. 当日の手順書（起動 → 確認 → 受付 → トラブル → 終了）が1枚ある。

**やらないこと**

- HTTPS の取得・外側 nginx の設置そのもの（利用者が行う）。ドメイン・DNS。
- 登録のゲート（招待コード）、管理者画面、アンケートの画面、監視基盤（Prometheus など）。
- ぽぽろっこ周辺の体験データの追加（公園外。プランの中身は変えない）。
- プロンプト・ツール定義・API の形の変更。

**失敗の定義**

- 公開用の設定を入れ忘れてもエラーにならず、HTTP のままログインが保たれない／LAN から HTTPS を迂回できる。
- 外側 nginx で SSE がバッファされ、ストリーミングにならない（見本が足りない）。
- バックアップが取れていない、または戻せない。
- 当日、担当者が手順書だけでは復旧できない。

## 3. 出発点の候補にぽぽろっこ（A）

- `chokai_knowledge/data/route_origins.json` に **`ORG-0006` 道の駅おおうち「ぽぽろっこ」**（`kind: michinoeki`）を足し、
  **配列の先頭**に置く（`origin_candidates()` は「先頭が既定＝実験会場」。`RouteOriginItem` の docstring と
  `routes.py` の「先頭が実験会場の道の駅象潟」を更新）。
- 座標は ORG-0002 と同じ流儀：OSM（Nominatim／Overpass で「道の駅おおうち」の地物）と国土地理院の地名検索 API
  （「秋田県由利本荘市岩谷町字西越36」）で照合し、`sources` に両方の `how`／`url` と取得日を残す。差が 300 m を超えたら
  `note` に書く。label は「道の駅おおうち「ぽぽろっこ」」（データの他の道の駅と同じ鉤括弧の書き方）。
- 英語の表示名がある仕組み（計画6 の道の駅の英訳）があればそれも足す：`Michi-no-Eki Ouchi "Popolocco"`（ローマ字の読みは
  利用者が確かめる項目に加える）。
- `validate_data.py` と backend の起動時の検査を通す。`eval/stage2` の既存の数には影響しない。
- 既存の ORG-0001（象潟）は残す（2番目）。画面の「道の駅から」の選択肢は先頭が既定なので、ぽぽろっこが初期値になる。
- OSRM の道路網は東北全体（`make osrm-build`）なので、ぽぽろっこからの経路はそのまま引ける。公園まで 40 km 前後あるので
  移動時間は長めに出る（事実どおり。手順書に一言）。

## 4. 公開用の設定（B）

- **`compose.prod.yaml`**（上書き用）：backend に `COOKIE_SECURE: "true"`、frontend の `ports` を `127.0.0.1:5173:80`。
  他のサービスは変えない（vllm・postgres・backend の公開ポートは既に `127.0.0.1`）。
  使い方：`docker compose -f compose.yaml -f compose.prod.yaml up -d`。Makefile に `PROD=1` で上書きを足す仕組み
  （`make up PROD=1`、`make restart PROD=1`）。
- **`make doctor` に公開前の確認を足す**（`PROD=1` のときだけ）：`COOKIE_SECURE` が true で backend が動いているか
  （`docker compose exec backend env | grep COOKIE_SECURE`）、5173 が `127.0.0.1` だけで待ち受けているか（`ss -ltn`）、
  `/health` が応答するか。NG なら理由を1行。
- **外側 nginx の見本**：README の配備のチェックリストに、`/chat` の SSE に要る設定（`proxy_http_version 1.1`、
  `proxy_set_header Connection ""`、`proxy_buffering off`、`proxy_cache off`、`gzip off`、`proxy_read_timeout 600s`、
  `X-Forwarded-Proto $scheme`、`client_max_body_size 1m`）を含む `server` ブロックの例を置く。
  `frontend/nginx.conf` の設定と同じ値（二重に短いタイムアウトを入れない）。
- backend は `X-Forwarded-Proto` を見てリダイレクト等をしない（今もしていない）ので、追加の設定は要らない。
  セッション Cookie は `SameSite=Lax`・`HttpOnly`・7日のまま。
- 公開用の設定の入れ忘れは、起動を拒否する仕組みまでは入れない（アプリは自分が公開されているかを知らない）。
  `make doctor PROD=1` の NG と手順書の「前日」の確認で検出する。backend は `COOKIE_SECURE=false` のとき起動ログに
  警告を出す（今もそう）。私の判断。

## 5. バックアップ（C）

- `make db-backup`：`docker compose exec -T postgres pg_dump -U chokai -d chokai | gzip > backups/chokai-<JST の日時>.sql.gz`。
  `backups/` は `.gitignore`。終わったらファイル名とサイズを出す。
- `make db-restore FILE=backups/….sql.gz`：**既存のデータを消して**戻す（`dropdb`/`createdb` → `psql`）。実行前に
  「y」を求める（`CONFIRM=1` で飛ばせる）。戻したあと backend を再起動（alembic は head のまま）。
- `make export-experiment` と `make db-backup` を続けて走らせる `make day-end`（一日の終わり）。
- **`make db-reset`**（実験の前に一度）：バックアップを取ってから、利用者のデータ（users・sessions・preferences・
  conversations・messages・plan_snapshots・saved_plans・events）を全部消す（表は残す。alembic の版も残す）。実行前に「y」を
  求める（`CONFIRM=1` で飛ばせる）。試用で作った 39 人の記録を実験の記録に混ぜないため。私の判断：実験の記録は
  「`db-reset` 以降の全員」とし、`export-experiment` は無指定で全員を出す。複数日に同じログイン ID で参加するのはそのままで
  よい（アカウントは残り、記録はその人の行に積み上がる）。日末の照合は「当日の受付数」ではなく「累計の受付数」と行数を比べる。
- 検証：バックアップ → `chokai_test` 相当の別 DB に戻して件数が一致（手順書に載せる確認コマンド）。自動テストは Makefile の
  展開（`make -n`）まで。

## 6. 当日の手順書（D）

`docs/22_field_runbook.md`（1枚。日本語。研究者が当日スマホ片手に読む前提で、コマンドは全部コピーできる形）：

1. **前日**：`git pull`・`make up PROD=1`（または `make restart PROD=1`）・`make doctor PROD=1`・スマホで HTTPS の URL から
   登録 → 相談 → ルート（道の駅から＝ぽぽろっこ）→ 登録 → マイプラン → ログアウト → ログイン の一通し。
   そのあと **`make db-reset`**（試用の記録を消す。初日の前だけ。2日目以降は消さない）。
2. **受付**：声かけ → 自分のスマホで URL → 登録（ユーザー名は任意）→ **ログイン ID をアンケート用紙に書いてもらう**
   （受付番号）。英語の参加者は右上の JA | EN。所要の目安。
3. **トラブル**：
   - 「しばらくしてからもう一度」が続く → `make logs-vllm` で vLLM、`docker compose restart vllm`（起動 1〜2 分）。
   - ルートが出ない → OSRM は任意機能。`docker compose restart osrm`。参加者には「地図の線だけ出ません」。
   - ログインが保たれない → HTTPS で開いているか、`COOKIE_SECURE` が true か（`make doctor PROD=1`）。
   - 画面が真っ白／読み込み中のまま → 外側 nginx のログ、`make logs-backend`。
   - 現在地が取れない → HTTPS でしか取れない。地図のタップに切り替わる（想定どおり）。
4. **終了**：`make day-end`（書き出し＋バックアップ）。`export/<日時>/participants.csv` の行数が累計の受付数（用紙の枚数）と
   合うか。足りなければ登録しなかった人、多ければ試し登録。
5. **翌日以降**：`make db-restore` の手順（事故のとき）、`export` の読み方（§21.8）。

## 7. 文書

- README：配備のチェックリストを「公開用の設定（compose.prod.yaml）」「外側 nginx の見本」「バックアップ」「手順書へのリンク」
  の順に整理。既存の項目 1〜8 は残す（8 の「確かめること」にぽぽろっこの座標とローマ字を足す）。
- `docs/21_stage2_design.md` §21.9：作ったもの、ぽぽろっこの座標と出典、設定の一覧、判断。CHANGELOG に1項目。

## 8. 制約（全計画に共通）

層構成、プロンプト 6,393/6,400、`plan()` 純粋、日本語の出力は変えない、既存テスト（backend 2,279・frontend 317）を通す、
コミットのトレーラー、日本語のコメント。

## 9. 作り手に任せること

（§4 の「起動拒否はしない」、§5 の `db-reset` と「記録は reset 以降の全員」「日末は累計で照合」は、作り手の確認を受けて
私が決めた。）

- ぽぽろっこの座標の最終値（OSM／地理院の照合の結果）。差が大きければ `note` に残し、利用者の確認項目にする。
- `compose.prod.yaml` の書き方の細部、Makefile の `PROD` の実装（`COMPOSE_FILES` 変数など）。
- 手順書の体裁。
