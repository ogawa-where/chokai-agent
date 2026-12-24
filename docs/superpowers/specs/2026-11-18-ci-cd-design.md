# CI/CD の設計（2026-11-18）

## 目的

研究用の試作から、実務のチーム開発と同じ進め方に寄せる。開発するのは研究者一人だが、
「誰が変更しても同じ確認を通ってから main に入り、同じ手順で公開される」形にする。

- 今：テストは手元の `make test`。公開は研究者がサーバーで `git pull` → `./deploy/update.sh frontend|backend|nginx` を手で実行する。
- これから：PR を作るとテストが走り、通らなければマージできない。main にマージすると自動で公開される。

## 目標・非目標・避けること

- 目標
  - PR（作業ブランチ → develop、develop → main）ごとに CI が走り、通らないとマージできない
  - main へのマージで、画面・backend・nginx の設定が自動で公開され、失敗したら一つ前の版に戻る
  - 費用は無料の範囲（GitHub Pro の Actions 無料枠と self-hosted runner）
- 非目標
  - vLLM・vllm-fast・model-switcher・postgres・OSRM・stt の自動更新（変更がまれ。今までどおり手で行う）
  - 2 台目の AI サーバ（qilin）への配布
  - 実験中の公開の停止の仕組み（研究者は実験中にマージしない。研究者の判断）
  - レジストリ（GHCR）へのイメージの保存（backend のイメージが約 4.1GB あり、Pro の保存枠 2GB に入らない）
- 避けること
  - マージ前のコードが本番サーバーで動くこと
  - runner の利用者に何でもできる sudo を渡すこと
  - 正常な公開を「失敗」と判定して戻してしまうこと（ナレッジの変更で起動が長くなる場合）
  - 公開のたびに研究者の手作業（sudo やコマンド）が要ること

## 全体の流れ

```
作業ブランチ ──PR──▶ develop ──PR──▶ main ──push──▶ 公開
               │                │                │
          CI（GitHub のクラウド）               CD（サーバーの self-hosted runner）
```

| | 実行場所 | 起動のきっかけ | 費用 |
|---|---|---|---|
| CI | GitHub のクラウド（ubuntu） | develop・main への PR（作成・push） | Pro の無料枠（月 3,000 分）内 |
| CD | 公開サーバー（172.28.208.113）の self-hosted runner | main への push（＝PR のマージ）と手動実行 | 無料 |

研究者の判断：CI はクラウド（毎回まっさらな環境で、本番に負荷も危険も持ち込まない）。CD は学内ネットワークの内側にあるため
サーバーの runner（外向きの通信だけで GitHub から仕事を取る。外から入る口は増えない）。

## CI

`.github/workflows/ci.yml`。develop・main への `pull_request` で走る。

- 仕事を 2 つ、同時に走らせる
  - backend：Python 3.12・uv（`backend/uv.lock` のとおり `uv sync --frozen`）→ `pytest -q`（`pyproject.toml` の既定で slow を除く。
    `db` は `DATABASE_URL_TEST` が無いので skip。トークナイザーが無いテストは自動で skip）。環境変数 `HF_HUB_OFFLINE=1`・`TRANSFORMERS_OFFLINE=1`
  - frontend：Node 22（`frontend/.nvmrc`）→ `npm ci` → `npm run typecheck` → `npm run lint` → `npm test` → `npm run build`
- uv と npm のキャッシュを使う
- 変更したパスで絞る：`docs/**`・`*.md` だけの変更では走らせない。ただし必須の確認が「走らずに保留」でマージできなくならないようにする
  （例：常に走る小さな集約の仕事 `ci-ok` を必須にし、絞りはその中で行う）
- ブランチの保護（ruleset）：develop と main は、`ci-ok` が通らないとマージできない。直接の push を禁じる。承認者は求めない（一人のため）
- 失敗は GitHub のメールで知らせる

## CD

`.github/workflows/deploy.yml`。main への `push` と `workflow_dispatch`（手動。版を指定して戻すときにも使う）で走る。
`runs-on: [self-hosted, chokai-prod]`、`concurrency: deploy`（同時に 1 つ、途中で取り消さない）、`environment: production`（公開の履歴を GitHub に残す）。

### 公開専用の場所と利用者

- 公開専用の場所 `/srv/chokai-agent` を作り、本番の compose をここから動かす。今の本番は開発の作業場所 `/home/haruka/apps/chokai-agent` から動いており、
  CD がそこを切り替えると開発とぶつかるため
- 引き継ぐもの：`.env`、`backend/.cache`（検索インデックス。無いと起動に約 18 分）、`data/osrm`（約 2.9GB）、`data/certs`。
  HF キャッシュは今の場所（`/home/haruka/.cache/huggingface`、約 172GB）を `HF_CACHE_DIR` で指し、読み取りだけ許す
- compose のプロジェクト名とコンテナ名は今と同じ（`chokai-*`）。`/srv/chokai-agent` の中身と引き継いだデータは `chokai-deploy` の所有にし、
  `.env` に `DOCKER_UID`・`DOCKER_GID` を `chokai-deploy` の uid・gid で書く（`compose.yaml` の `APP_UID`/`APP_GID` に渡り、backend が `backend/.cache` に書ける）。移す作業は一度だけで、研究者の立ち会いで行う（下の「一度だけの準備」）
- runner は専用の利用者 `chokai-deploy` で、systemd のサービスとして常駐させる（サーバーの再起動後も動く）。このリポジトリ専用に登録し、ラベル `chokai-prod`
- `chokai-deploy` は docker グループに入れる（backend の作り直しに必要）。docker が使える時点で管理者に近い権限を持つことは承知のうえで、
  専用の利用者に分けるのは、スクリプトの書き間違いで壊せる範囲を狭め、研究者の認証情報（GitHub のトークン・SSH 鍵ほか）を runner から切り離すため
- sudo は sudoers で次だけをパスワードなしで許す：`nginx -t`、`systemctl reload nginx`、決まった 3 つの設定ファイルの配置
  （`deploy/update.sh` の `nginx_apply` と同じ置き先。`/etc/nginx/conf.d/chokai-limits.conf`、`/etc/nginx/snippets/chokai-proxy.conf`、
  `/etc/nginx/sites-available/chokai-agent`）。配置は root 所有の固定のスクリプト 1 本にまとめ、引数を取らない
- 画面の置き場 `/var/www/chokai-agent` は `chokai-deploy` の所有にし、画面の配置に sudo を使わない

### 公開の手順

1. `/srv/chokai-agent` で、push された main のコミットに切り替える（作業ツリーの未コミットの変更は無い前提。あれば止める）
2. 前回公開したコミットとの差分から、何を公開するかを決める
   - `frontend/**` → 画面、`backend/**`・`chokai_knowledge/**`・`compose*.yaml` → backend、`deploy/nginx/**` → nginx
   - `frontend/Dockerfile`・`frontend/nginx*.conf`・`frontend/*.sh` → frontend コンテナ（API を中継する compose の nginx。127.0.0.1:5173）も作り直す
   - 手動実行のときは全部
   - frontend コンテナを作り直すときは、土台の nginx のイメージを取り直す（`docker compose build --pull frontend`）。
     土台は `nginx:alpine` で版を固定していないので、作り直すたびに修正版が入る
3. backend を公開するときは、先に DB をバックアップする（`make db-backup PROD=1` と同じ。`backups/` に置き、直近 10 個を残す）
4. backend：イメージを作り、コミットの札（例 `chokai-backend:6fd4429`）を付けて差し替える。札は `compose.yaml` の
   `image: chokai-backend:${BACKEND_TAG:-local}` で渡す（既定は今と同じ `local`）。
   `chokai_knowledge/` に変更があると起動時に検索インデックスを作り直す（最大約 18 分）。このときは待つ上限を 30 分にし、
   その間 API は止まることを受け入れる（研究者は実験中にマージしない。ナレッジの変更はまれ）。
   ヘルスチェックの上限（`compose.yaml` の start_period・retries で約 8 分）を超えるので、CD 側の待ちは compose の healthy ではなく `/health` の応答で見る
5. 画面：`npm ci` → `npm run build` → `/var/www/chokai-agent/dist.new` に置き、`dist` と入れ替える（途中の状態を見せない。`dist.old` を 1 つ残す）
6. nginx：設定を置く → `nginx -t` → reload
7. 確かめる：backend が healthy、`http://127.0.0.1/health`（Host: mafu.cps.akita-pu.ac.jp）が 200、画面の `index.html` が返る
8. 失敗したら戻す：`/srv/chokai-agent` の作業ツリーを前回公開したコミットに戻す（ナレッジ・compose の設定はここからマウントされるため、
   イメージだけ戻しても古い版にならない）。backend は一つ前の札、画面は `dist.old`、nginx は置く前の設定。戻したうえで失敗として終える（GitHub のメールで知らせる）
9. 成功したら、公開したコミットを記録する（`/srv/chokai-agent/.deployed`）。backend のイメージは直近 3 世代だけ残し、古いものを消す

### DB の移行についての約束

backend は起動時に `alembic upgrade head` を流す。一つ前の札に戻しても DB は戻らないので、DB の形の変更は
一つ前の版でも動く形にする（列・表の追加だけにする。消す・名前を変えるのは、使わなくなった版を公開した後の別の変更で行う）。
戻せない移行で困ったときは、手順 3 のバックアップから戻す（`make db-restore`。研究者が判断する）。

## ブランチの運用

- 作業は作業ブランチで行い、develop へ PR を出す。CI が通ったら自動でマージする（`gh pr merge --auto --merge`）
- develop → main も PR。マージすると公開される。研究者は実験中にマージしない
- PR・コミットに Claude の署名を付けない（研究者の指示）
- エージェントへの指示（develop に直接マージして push していた手順）を、PR を作って自動マージに変える。README の「ブランチ」と
  `deploy/README.md`（公開後の更新）を書き換える。`deploy/update.sh` は手で更新するときのために残す

## 一度だけの準備（研究者が行う。sudo を使う）

1. ディスクを空ける：今の空きは約 4.4GB（使用率 99%）。docker のビルドキャッシュが約 35GB、使っていないイメージが約 9GB 解放できる。
   公開には backend のイメージ（約 4.1GB）を数世代置くので、先に片付ける
2. 利用者 `chokai-deploy` を作り、docker グループに入れる。sudoers の設定、nginx 用の固定スクリプトを置く
3. `/srv/chokai-agent` を作り、本番の compose をそこへ移す（引き継ぐものは上のとおり）。`/var/www/chokai-agent` の所有を移す
4. GitHub で runner を登録し、systemd のサービスにする
5. GitHub でブランチの保護（ruleset）を設定する

作る人は、上の各手順をコマンドつきの手順書（`deploy/README.md`）にし、研究者がそのまま貼って実行できるようにする。

## nginx の版の見張り（2026-11-19 追加）

2026-11-18 に nginx の脆弱性（CVE-2026-123007 ほか）が公表された。影響する機能は外から届く所で使っていなかったが、
修正版が出たことにこちらが気づく仕組みが無かった。

- 週に 1 回（`schedule`）、サーバーの runner で次を確かめる：frontend コンテナの nginx の版と `nginx:alpine` の最新の版の差、
  サーバーの nginx に apt の更新があるか（`apt list --upgradable` で読むだけ。更新はしない）
- 差があれば失敗として終える（GitHub のメールで知らせる）。frontend コンテナは手動実行の公開で作り直せる。
  サーバーの nginx の更新（`sudo apt upgrade nginx`）は研究者が行う
- 研究室の入口の nginx は管理の外なので見張らない

## 研究者が決めたこと

- PR でテスト、main へのマージで自動で公開まで
- CI はクラウド、CD はサーバーの self-hosted runner。費用は無料の範囲
- nginx の反映も自動にし、sudo は必要な分だけ渡す
- 実験中はマージしないので、公開を止める仕組みは作らない

## 私（設計者）の判断

- 公開後の確かめが通らなければ自動で一つ前に戻す（研究者の明示の答えはまだ無い）
- develop への取り込みも PR にして CI を通す
- vLLM ほかの重いサービスは自動の対象外
- イメージは札付きで 3 世代残す。レジストリは使わない
- backend を公開するたびに DB をバックアップする（直近 10 個）
- frontend コンテナ（API の中継）も、その設定が変わったときは自動で作り直す
- `/srv/chokai-agent` は `chokai-deploy` の所有にし、コンテナの uid もそれに合わせる
- `compose.yaml` の backend の `image:` に札の変数を足す（既定は今と同じ）
- ナレッジの変更を含む公開では、インデックスの作り直しの間（最大約 18 分）API が止まることを受け入れる。先にインデックスを作る仕組みは作らない
- 戻すときは、作業ツリーも前回公開したコミットに戻す
- frontend コンテナの作り直しでは常に土台のイメージを取り直す。nginx の版は週に 1 回見張り、差があれば知らせる（研究者が 2026-11-19 に承知）

## 作る人に任せること

- ワークフローの細かい書き方（キャッシュの鍵、使う actions の版。actions はコミットで固定する）
- 公開の手順をワークフローに直接書くか、`deploy/` のスクリプトにして呼ぶか（手で実行しても同じ結果になることを優先する）
- 公開の各段階の待ち時間（ナレッジの変更があるときは長くとる）

## 確かめ方

- CI：わざと失敗するテストを含む PR でマージできないこと、通る PR でマージできること。backend・frontend の所要時間を記録する（無料枠の見積もり）
- CD：画面だけ・backend だけ・nginx だけ・何もない変更をそれぞれ公開し、公開側が変わることと、変えない部分が再起動されないこと
- 戻す：起動しない backend を公開して、一つ前の札と前回のコミットに戻り、公開側が動き続けること
- 公開中の停止時間を測る（backend の差し替えの間）
