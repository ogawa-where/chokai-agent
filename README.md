# chokai-agent — 鳥海国定公園 観光AIエージェント

鳥海国定公園のナレッジベース（`chokai_knowledge/` 01〜15編）に**接地した回答だけ**を返し、利用者の条件と嗜好から
**1日のプラン（午前・昼・午後）を組んで提案し、反応（チップ・「外す」・自由文）から嗜好を学ぶ**エージェントです。
商業化が進んでいない自然公園で「自分に合う体験に出会えない」ミスマッチを減らせるかを、汎用 LLM（ChatGPT）との比較で
検証するための研究用の試作で、道の駅での実地実験（参加者のスマホから利用、英語対応）に使います。

- **質問応答（Stage 1）**：LLM が検索ツール（ハイブリッド検索 / grep）を自分で選んで複数回呼ぶ Agentic RAG。出典（編名・見出し）つき。
  本文は照合（名前・数字・URL・言い切り）に通し、根拠の無い文は差し替える
- **プランの提案（Stage 2）**：`plan_day` ツールが発話から条件・嗜好の差分を取り出し、**コードだけの計画エンジン**
  （状態の検査 → 判定規則 103 件 → 採点 → 3枠への割り当て → 再判定）が組む。気象庁の予報・警報・火山情報を反映。
  タップ操作は LLM を通さない `POST /plan`
- **実地実験の機能**：ログイン ID だけの登録、関心のオンボーディング、PostgreSQL への保存（会話・プラン・操作の記録・嗜好）、
  プランの登録と「マイプラン」、元に戻す、出発・終了時刻の聞き取り、計画中の質問・要望・別の日の相談、
  OSRM の道順（道の駅・現在地・地図のタップから）、英語の画面と英語の語句の解釈、記録の CSV 書き出し
- **ローカル完結**：vLLM + Qwen3.8-27B（`cyankiwi/Qwen3.8-27B-AWQ-INT4`、thinking OFF）。外部に出るのは気象庁の予報・警報と国土地理院の地図タイルだけ

構成は compose の 7 サービス：**vLLM（GPU）/ PostgreSQL / FastAPI バックエンド（CPU 埋め込み・計画エンジン）/ OSRM（車・徒歩の 2 つ）/ stt（CPU 文字起こし）/ React + nginx フロント**。
設計の全体は `docs/21_stage2_design.md`、実地実験の設計は `docs/superpowers/specs/`、変更の記録は `CHANGELOG.md`。

---

## Quickstart（Docker、推奨）

前提:

- NVIDIA GPU 24GB（RTX 3090 Ti で確認）、NVIDIA ドライバ + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)
- Docker Engine 24 以降（Compose v2 プラグイン込み）
- **docker を sudo なしで使えること**

```bash
# 一度だけ: docker グループに入る（入った後に再ログイン、または newgrp docker）
sudo usermod -aG docker $USER
newgrp docker

# 前提の診断（docker 権限・GPU・HF キャッシュ・ポートの空きを1つずつ確認）
make doctor

# 音声入力のモデルをホストの HF キャッシュへ先に取得（初回だけ）
huggingface-cli download Systran/faster-whisper-medium

# 起動（初回は vLLM イメージ約9GB の取得あり。ルートも使うなら先に make osrm-build）
make up
```

起動後:

| | URL |
|---|---|
| 画面（登録 → 関心 → チャット、マイプラン） | http://localhost:5173 |
| API ヘルス | http://localhost:8100/health |
| vLLM | http://localhost:8000/v1/models |

停止は `make down`、ログは `make logs`（サービス別は `make logs-vllm` / `make logs-backend`）。

補足:

- モデルの重みは**ホストの HF キャッシュ**（既定 `~/.cache/huggingface`）を共有します。再ダウンロードはしません。
  別の場所にあるときは `make up HF_CACHE_DIR=/path/to/huggingface`。
- 検索インデックスは `backend/.cache/` を再利用します。**キャッシュがあれば約10秒**、無ければ初回だけ構築に約18分かかります。
- ホスト側で vLLM や uvicorn を起動したままだと**ポート 8000 / 8100 が衝突**します（`make doctor` が検出します）。
- GPU は vLLM が専有し、埋め込み（ruri-v3-310m / bge-m3）は CPU で回します（`EMBED_DEVICE=cpu`）。

### 音声入力と HTTPS

音声入力はブラウザで録音し、研究室のサーバーの `stt`（CPU・faster-whisper medium、int8・12 スレッド）で文字にして、入力欄のカーソル位置へ入れます。自動送信はしません。音声はメモリだけで扱い、保存も外部サービスへの送信もしません。文字も、利用者が送信したときだけ会話として保存します。

- `stt` はポートを公開しません。モデルは上のコマンドでホストの HF キャッシュに先に取得し、コンテナは共有したキャッシュをオフラインで読みます（`HF_HUB_OFFLINE=1`）。`STT_MODEL` で別のモデルに差し替えられます。そのモデルも先に取得してください。
- マイクの `getUserMedia` は **HTTPS か localhost** でしか使えません。研究室の LAN でスマホから `http://<LAN IP>:5173` を開くと、マイクのボタンは出ません。

```bash
make cert
# 証明書がある場合だけ frontend の HTTPS を有効にするので再作成する
docker compose up -d --force-recreate frontend
# スマホから https://<LAN IP>:5443 を開く
```

端末に `data/certs/server.crt` を取り込み、証明書を信頼してください。iOS はプロファイルをインストールしたあと「設定 > 一般 > 情報 > 証明書信頼設定」で信頼を有効にします。Android は設定の証明書のインストール（CA 証明書。項目名は端末による）から取り込みます。マイクの使用許可も必要です。`make cert ARGS="追加のIP ホスト名"` で接続先を追加できます。

mkcert で LAN IP を含む証明書を作っても構いません。その場合は `server.crt`・`server.key` を `data/certs/` に置き、mkcert のルート CA を端末で信頼します。`data/certs/` の鍵・証明書は git に入れません（追跡するのは `.gitkeep` だけ）。実地実験の本番は下の「配備のチェックリスト」の**外側 HTTPS nginx** をそのまま使えます（公開用は 5443 を公開しません）。

## make ターゲット

`make` だけ実行すると一覧が出ます。

| ターゲット | 内容 |
|---|---|
| `make up` | 7サービスをビルド＋起動し、ヘルシーになるまで待つ（`PROD=1` で公開用の上書き） |
| `make cert` | LAN の音声入力用 HTTPS 証明書を作る（追加の DNS/IP は `ARGS=`） |
| `make down` | 停止・削除 |
| `make restart` | `down` → `up` |
| `make build` | backend / frontend / stt のイメージだけビルド |
| `make ps` | コンテナの状態 |
| `make logs` / `logs-vllm` / `logs-backend` / `logs-frontend` | ログ追尾 |
| `make doctor` | 前提診断（docker 権限・nvidia-ctk・GPU コンテナ疎通・HF キャッシュ・ポート・postgres・osrm。`PROD=1` で公開用の確認も） |
| `make test` | backend pytest（fast）＋ frontend vitest（ホストの venv / node_modules で実行） |
| `make validate` | `chokai_knowledge/data` をスキーマと参照で検証（鮮度の警告つき） |
| `make eval RUN=<名前>` | 46問 E2E 評価（ホストの `backend/.venv`、vLLM はコンテナのものを使う） |
| `make index` | ナレッジ更新後に検索インデックスを GPU で作り直す（vLLM を一時停止→数分で構築→再開。CPU だと約20分）。`FORCE=1` で強制再構築 |
| `make osrm-build` | ルート検索用に東北の道路網（OSM）を取得し OSRM で前処理する（`data/osrm/`。`PROFILE=car\|foot\|all`、既定 all。済んだ段は飛ばす。`FORCE=1` で選んだ手段をやり直し） |
| `make db-shell` | postgres に psql で入る |
| `make export-experiment` | 実験の記録を CSV に書き出す（`./export/<日時>/`。`SINCE=`・`UNTIL=`・`IDS=`・`WITH_NAMES=1`） |
| `make db-backup` / `db-restore FILE=` / `db-reset` / `day-end` | バックアップ・復元・実験前の初期化・日末（バックアップ → 書き出し） |
| `make dev-vllm` / `dev-backend` / `dev-frontend` | Docker を使わないホスト起動（開発用） |

## ルート検索（OSRM）

プランの「ルートを出す」は、compose の `osrm` サービス（`ghcr.io/project-osrm/osrm-backend:v5.27.1`、車・MLD）で道順を引きます。
**ルートは地図に表示するだけ**で、プランの組み立て（時刻・移動時間の見積もり）には使いません。OSRM が落ちていても backend は起動し、ルートが出ないだけです。

```bash
# 一度だけ: 東北の pbf（Geofabrik、約300MB）を取得し、extract → partition → customize
make osrm-build                  # 車と徒歩の両方（PROFILE=car / PROFILE=foot で片方だけ）
# 起動（make up でも一緒に上がる）と疎通確認
docker compose up -d osrm osrm-foot
make doctor          # 「osrm (/nearest …)」「osrm-foot (/nearest …)」の行が OK
```

- 徒歩は `osrm-foot` サービス（`127.0.0.1:5001`、`/data/foot/tohoku-latest.osrm`）。同じ pbf を `foot.lua` で前処理し、`data/osrm/foot/` に置きます（pbf はハードリンク、だめならコピー）。
  `make osrm-build PROFILE=foot` で徒歩だけ作れます。backend は `osrm-foot` に起動依存せず、徒歩が無くても起動します（徒歩の線が出ないだけ）。
  車だけで使う場合は `make osrm-build PROFILE=car` の後に `docker compose up -d` で起動します。
  未構築の `osrm-foot` は徒歩データを構築するまで再起動を繰り返します。
- 前処理の出力は `data/osrm/`（バインドマウント、`.gitignore` 済み）。済んだ段は飛ばすので再実行は一瞬です。
  地図データを新しくするときは `make osrm-build FORCE=1`（pbf から取り直す）。
- `make osrm-build` より前に `make up` すると `osrm` が再起動を繰り返し、`up --wait` が失敗します。先に前処理を済ませてください。
- 実測（2026-10-18、32コア・125GB）:

  | 項目 | 値 |
  |---|---|
  | 所要時間（全体） | 約2分32秒（うち pbf 取得 約1分47秒、前処理 約45秒: extract 17秒・partition 12秒・customize 7秒前後） |
  | 最大メモリ（前処理） | extract 約2.1GiB（`docker stats` の1〜2秒ごとの標本）、OSRM 自己申告 2.34GB。partition 1.7GB、customize 1.4GB |
  | 常駐メモリ（`osrm-routed`） | 起動直後 約0.8GiB |
  | ディスク | `data/osrm/` 計 1.5GB（pbf 296MB を含む） |
  | 徒歩（`PROFILE=foot`、2026-10-20、pbf は取得済み） | 所要時間 約1分4秒（extract・partition・customize の合計）。最大メモリ 約3.0GiB（`docker stats` の1秒ごとの標本。OSRM 自己申告は customize で 1.43GB）。ディスク `data/osrm/foot/` 1.8GB（pbf のハードリンクを含む）。常駐メモリ（`osrm-foot`）起動直後 約0.9GiB |

- ホストから公開ポート（127.0.0.1:5000）に届かない環境があるため、疎通は compose のネットワークから確かめます:
  `docker run --rm --network chokai-agent_default curlimages/curl:8.10.1 -s 'http://osrm:5000/route/v1/driving/139.9,39.1;139.95,39.15?overview=false'` → `"code":"Ok"`（徒歩は `http://osrm-foot:5000/route/v1/foot/…`）。
- backend は `OSRM_BASE_URL`（compose では `http://osrm:5000`）・`OSRM_FOOT_BASE_URL`（徒歩。`http://osrm-foot:5000`）・`OSRM_TIMEOUT_S`（既定5秒）・`OSRM_ENABLED`（既定 true）で設定します。

## 管理画面とモデルの切り替え（計画42）

管理者は `/admin`（サイドバーの「管理」）で、登録者の一覧（呼び名・登録日・最終利用・会話数・ロール）を見て Admin／Member を変え、モデル（くわしく／はやい）を切り替えられます。

**設定（`.env`、コミットしない。例は `.env.example`）**

| 変数 | 既定 | 内容 |
|---|---|---|
| `ADMIN_NAMES` | `haruka` | 起動時と登録時に Admin にする呼び名（カンマ区切り）。降格はしない |
| `ADMIN_PASSPHRASE` | （空） | 管理者のパスワード（全管理者で共通）。**空なら管理機能は無効**（backend のログに1行）で、Admin の人も一般の利用者として入る |

- ログイン：呼び名だけで入れるのは今までどおり。**Admin のアカウントの呼び名を入れるとパスワード欄が出て、正しいパスワードが無いと入れない**（研究者の決定）。失敗は IP ごと・呼び名ごとに 15 分で 5 回まで（超えると 429）。`admin_login`・`role_changed`・`model_changed` を events に記録
- 既知の危険（研究室の試作として受け入れている）：呼び名を打てば Admin のアカウントだと分かる。研究室では `ADMIN_PASSPHRASE=haruka` の弱いパスワードを使っている。**外に公開する前に長い乱数に変えること**
- 管理者を 0 人にする変更（最後の管理者の降格）はできない

**モデルの切り替え（GPU 1枚なので、動くのはどちらか1つ）**

```bash
make fast-create                                    # 一度だけ：「はやい」の vLLM コンテナを作る（起動はしない）
docker compose up -d --build model-switcher backend frontend
```

- くわしく＝`vllm`（`cyankiwi/Qwen3.8-27B-AWQ-INT4`、既定・実地実験はこれに固定）、はやい＝`vllm-fast`（`cyankiwi/Qwen3.5-9B-AWQ-4bit`、profile `fast`）。重みはホストの HF キャッシュ（`hf download cyankiwi/Qwen3.5-9B-AWQ-4bit`、約 8.5GB）
- 管理画面の「切り替える」→ 内部の `model-switcher`（ポート公開なし、Docker ソケットを使う。危険と理由は `docs/superpowers/specs/2026-10-27-model-switch-design.md` §8.1）が片方を止めて片方を起こし、`/health` と `/v1/models` を待つ。**この間（実測：2回目以降は約40秒、コンテナを作った直後の初回はコンパイルで約2分）は全員の会話が止まり**、チャットは「いまモデルを切り替えています。少し待ってからもう一度送ってください。」を返す
- **「はやい」が動いている間に全体の `docker compose up -d`（`make up`）をしない**（27B も起きて GPU を取り合う）。サービス名を指定する。戻すときは管理画面で「くわしく」へ
- 各 assistant の発話の meta と実験の書き出し（turns.csv）に `llm_profile`・`llm_model` が入る

## 配備のチェックリスト（実地実験）

**2026-10-31 の公開（研究室の入口の後ろで HTTP:80、画面は /var/www）の手順と、公開後の更新のしかたは `deploy/README.md`。** 以下は自前で TLS を終端する場合の一般的な見本。

実地実験（参加者のスマホから使う）の前に確かめること。TLS はアプリに入れず、配備の設定で用意します（21編 §21.5・§21.6）。

1. **`make up PROD=1`** で起動する（`!override` のため docker compose v2.24.4 以降。`docker compose version` で確認）（`compose.prod.yaml`：backend は `COOKIE_SECURE=true`、frontend は `127.0.0.1:5173` だけで待ち受ける）。
   公開時は `COOKIE_SECURE=true` にする（`Secure` 付きの Cookie は HTTPS でしか送られない。HTTP のままだとログインが保たれない）。`false` のまま公開すると Cookie が HTTP でも送られる。`false` で起動すると backend のログに警告が出る。`make doctor PROD=1` で確かめる
2. **外側 nginx は HTTPS で待ち受け、`http://127.0.0.1:5173` へ中継**する。参加者のブラウザが開くのは HTTPS の URL だけにする（見本は下）

外側 nginx の見本（`example.jp` は実際のホスト名に替える）：

```nginx
# 以下の2行は http コンテキスト内（server の外）に置く。
limit_req_zone $binary_remote_addr zone=auth:10m rate=10r/m;
limit_req_zone $binary_remote_addr zone=chat:10m rate=30r/m;

server {
    listen 443 ssl http2;
    server_name example.jp;              # 実際のホスト名
    ssl_certificate     /etc/letsencrypt/live/example.jp/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/example.jp/privkey.pem;
    client_max_body_size 1m;

    location /auth/ {
        limit_req zone=auth burst=20 nodelay;
        proxy_pass http://127.0.0.1:5173;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location = /chat {
        limit_req zone=chat burst=20 nodelay;
        proxy_pass http://127.0.0.1:5173;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # /chat は SSE（frontend/nginx.conf と同じ値。ここでバッファすると token がまとまって届く）
        proxy_buffering off;
        proxy_cache off;
        proxy_request_buffering off;
        gzip off;
        proxy_read_timeout 600s;
        proxy_send_timeout 600s;
        send_timeout 600s;
    }

    location / {
        proxy_pass http://127.0.0.1:5173;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # /chat は SSE（frontend/nginx.conf と同じ値。ここでバッファすると token がまとまって届く）
        proxy_buffering off;
        proxy_cache off;
        proxy_request_buffering off;
        gzip off;
        proxy_read_timeout 600s;
        proxy_send_timeout 600s;
        send_timeout 600s;
    }
}
server { listen 80; server_name example.jp; return 301 https://$host$request_uri; }
```

会場では参加者が1つの公開 IP を共有する場合があるため、burst は大きめにしてあり、必要に応じて引き上げられる。

`frontend/nginx.conf` の `/chat` と同じ設定一式。外側で短い `proxy_read_timeout` を入れると長い生成が切れる。

3. **現在地（「現在地から」）は安全な origin（HTTPS か localhost）でしか取れない**。HTTP で開くと地図のタップに切り替わる
4. **`make osrm-build` を `make up` より先に**済ませる（前処理の無いまま `osrm`／`osrm-foot` を起動すると再起動を繰り返し、`up --wait` が失敗する）
5. **`data/osrm/` の所有者**を make を動かす利用者にしておく（`make osrm-build` のコンテナはその uid・gid で書く。
   Makefile の `DOCKER_UID`／`DOCKER_GID`）。先に `make up` すると docker がバインドマウントのために `data/osrm/` を root で
   作り、前処理が書けなくなる。そのときは `sudo chown -R $(id -u):$(id -g) data/osrm`
6. **`backend/.cache/`**（検索インデックス）を残しておく。無いと backend の初回起動で約18分かけて作り直す。compose は
   `./backend/.cache` を書き込みでマウントし、backend のイメージはビルド時の `DOCKER_UID`／`DOCKER_GID` で動くので、
   所有者をそれにそろえる
7. PostgreSQL のデータは compose のボリュームにある。`make down` は消さない（`docker compose down -v` は消す）
8. 確かめること（利用者）：出発点の候補 ORG-0002 道の駅鳥海「ふらっと」の座標（OSM と国土地理院の住所検索で約300m 差。
   `chokai_knowledge/data/route_origins.json`）、ORG-0006 道の駅おおうち「ぽぽろっこ」の座標（OSM の駐車場の点。地理院は町丁目まで）とローマ字（Ouchi／Popolocco）、判定規則の英訳のローマ字の読み（手代 ほか。
   `eval/stage2/gate_rules_en_review.md` の冒頭）

バックアップは `PROD=1 make db-backup`（`backups/<DB>-<JST日時>.sql.gz`）。
終了時は `PROD=1 make day-end` で全員の記録の書き出しとバックアップを続けて行う。
復元は `PROD=1 make db-restore FILE=backups/戻すファイル.sql.gz`（既存データを消す。`y` の確認あり）。
復元後は `PROD=1 make restart`。初日前だけ `PROD=1 make db-reset` で試用データを消す（バックアップと確認あり）。
`backups/` は Git の対象外。2日目以降はリセットせず、参加者数は累計で照合する。

当日の手順：[docs/22_field_runbook.md](docs/22_field_runbook.md)

研究者が記録を読むときは `make export-experiment` でホストの `./export/<日時>/` に書き出す。
backend のコンテナが動いているときに使う（コンテナの中で書き出し、`docker compose cp` で取り出す）。
参加者が終わったあとに走らせる。その時点の記録であり、表どうしの厳密な同時刻の一貫性は保証しない。

```bash
make export-experiment
make export-experiment SINCE=2026-11-01 UNTIL=2026-11-03
make export-experiment IDS=K7M2P9QX,T37CXSVD
make export-experiment WITH_NAMES=1
```

`participants.csv`（参加者）、`turns.csv`（発話）、`plans.csv`（提示したプラン）、
`events.csv`（操作）、`summary.md`（要約）の5ファイルが出る。
CSV は BOM 付き UTF-8、時刻は JST。空でもヘッダと要約を出す。
Excel で開くときは「データ → テキストまたは CSV から」で読み込む（自由記述が `=`・`+`・`-`・`@` で始まることがあり、ダブルクリックで開くと数式として解釈されうる。R で読む場合は問題ない）。
`SINCE`・`UNTIL` は登録日の JST 日付（UNTIL の当日を含む）、`IDS` はカンマ区切りのログイン ID。
表示名は既定では含まず、`WITH_NAMES=1` で追加する。`export/` は Git の対象外。
列の定義は 21編 §21.8（`interests_initial` は最初のプランの時点の関心で、オンボーディングの選択の近似）。

生で見たいとき（読むだけ。`docker exec` で compose の postgres に入る）：

```bash
# 操作の記録（G1。プランを組むたび・登録・ルートで1件）
docker exec chokai-postgres psql -U chokai -d chokai -c \
  "select u.login_id, e.conversation_id, e.kind, e.data, e.created_at
     from events e join users u on u.id = e.user_id order by e.id;"
# 提示したプラン（snapshot。payload が参加者の見たもの、state が条件・嗜好）
docker exec chokai-postgres psql -U chokai -d chokai -c \
  "select u.login_id, s.conversation_id, s.seq, s.trigger, s.payload->>'date' as date, s.created_at
     from plan_snapshots s join conversations c on c.id = s.conversation_id join users u on u.id = c.user_id
    order by s.id;"
```

## 手動起動（Docker を使わない）

venv を直接叩く従来手順は **[docs/08_eval_report.md §7](docs/08_eval_report.md#7-起動手順運用の最小手順)** にあります
（`make dev-vllm` / `make dev-backend` / `make dev-frontend` はその手順をそのまま呼ぶだけです）。

## 評価

| 評価 | 内容 | 場所 |
|---|---|---|
| 46問 E2E | 質問応答の正確さ・出典・言い切りの検査（E1〜E5）。`make eval RUN=<名前>` | `eval/e2e_runner.py`、結果は `eval/e2e_results/` |
| 64問 | 獅子ヶ鼻湿原の現地案内（安全の注意を含む） | `eval/shishigahana_qa.jsonl`・`eval/shishigahana_eval.py`、結果は `eval/results/` |
| Stage 2 | 条件の取り出し・地域の言及・判定規則・データ監査・嗜好の保持 | `eval/stage2/` |
| 安全の不変条件 | 43,800 プランで違反 0（`pytest -m slow tests/test_planning_invariants.py`） | `backend/tests/` |

自動テストは backend 2,279 件・frontend 317 件（`make test`）。固定のプロンプト＋ツール定義は 6,400 トークン以内（`tests/test_prompt_budget.py`）。

## ドキュメント

| 種別 | 場所 |
|---|---|
| Stage 1（質問応答）の設計・要件・API・評価 | `docs/00_design_overview.md` 〜 `docs/08_eval_report.md`（`04_api.md` が API、`05_llm.md` が LLM 選定） |
| 調査（検索・旅行 AI サービス・嗜好学習・地図・自然公園） | `docs/09_…` 〜 `docs/20b_…` |
| Stage 2（プランの提案）の要件と詳細設計 | `docs/12_stage2_requirements.md`、`docs/21_stage2_design.md`（§21 が実地実験に向けた変更の記録） |
| 実地実験・当日の手順書 | `docs/22_field_runbook.md` |
| 実地実験の設計書と実装計画（計画 1〜9） | `docs/superpowers/specs/`、`docs/superpowers/plans/` |
| 変更の記録 | `CHANGELOG.md` |
| ナレッジ本体（01〜15編、構造化データは `data/`） | `chokai_knowledge/`（整備計画と進捗は `chokai_knowledge/HANDOVER_ナレッジ整備計画.md`） |

場所検索のデータ（`chokai_knowledge/data/places_osm.json`）は [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) によるもので、[ODbL](https://opendatacommons.org/licenses/odbl/1-0/) に従います。鳥海国定公園周辺の抽出手順は `scripts/extract_osm_places.py`、検索用の別名は `place_aliases.json` を参照してください。
