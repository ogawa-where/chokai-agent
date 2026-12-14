# 運用の細部

音声入力と HTTPS、ルート検索（OSRM）、管理画面とモデルの切り替え、自前で TLS を終端する場合の配備、バックアップと復元、記録の書き出し、DB の直接確認をまとめた文書です。
公開の手順は `deploy/README.md`、当日の手順は `docs/22_field_runbook.md` にあり、ここには重ねて書いていません。

## 音声入力と HTTPS

音声入力はブラウザで録音し、研究室のサーバーの `stt`（CPU・faster-whisper medium、int8・12 スレッド）で文字にして、入力欄のカーソル位置へ入れます。自動送信はしません。音声はメモリだけで扱い、保存も外部サービスへの送信もしません。文字も、利用者が送信したときだけ会話として保存します。

- `stt` はポートを公開しません。モデルは `huggingface-cli download Systran/faster-whisper-medium` でホストの HF キャッシュに先に取得し、コンテナは共有したキャッシュをオフラインで読みます（`HF_HUB_OFFLINE=1`）。`STT_MODEL` で別のモデルに差し替えられます。そのモデルも先に取得してください。
- マイクの `getUserMedia` は **HTTPS か localhost** でしか使えません。研究室の LAN でスマホから `http://<LAN IP>:5173` を開くと、マイクのボタンは出ません。

```bash
make cert
# 証明書がある場合だけ frontend の HTTPS を有効にするので再作成する
docker compose up -d --force-recreate frontend
# スマホから https://<LAN IP>:5443 を開く
```

端末に `data/certs/server.crt` を取り込み、証明書を信頼してください。iOS はプロファイルをインストールしたあと「設定 > 一般 > 情報 > 証明書信頼設定」で信頼を有効にします。Android は設定の証明書のインストール（CA 証明書。項目名は端末による）から取り込みます。マイクの使用許可も必要です。`make cert ARGS="追加のIP ホスト名"` で接続先を追加できます。

mkcert で LAN IP を含む証明書を作っても構いません。その場合は `server.crt`・`server.key` を `data/certs/` に置き、mkcert のルート CA を端末で信頼します。`data/certs/` の鍵・証明書は git に入れません（追跡するのは `.gitkeep` だけ）。実地実験の本番は下の「自前で TLS を終端する場合」の外側 HTTPS nginx をそのまま使えます（公開用は 5443 を公開しません）。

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

## 管理画面とモデルの切り替え

管理者は `/admin`（サイドバーの「管理」）で、登録者の一覧（呼び名・登録日・最終利用・会話数・ロール）を見て Admin／Member を変え、モデル（くわしく／はやい）を切り替えられます。

### 設定（`.env`、コミットしない。例は `.env.example`）

| 変数 | 既定 | 内容 |
|---|---|---|
| `ADMIN_NAMES` | `haruka` | 起動時に Admin にする呼び名（カンマ区切り）。降格はしない。登録時は `ADMIN_PASSPHRASE` が設定されていれば合言葉が要る（usecase の `register(password=)`。`/auth/register` はまだ合言葉を受けないので、新しい環境では管理者名を API からは登録できない） |
| `ADMIN_PASSPHRASE` | （空） | 管理者のパスワード（全管理者で共通）。**空なら管理機能は無効**（backend のログに1行）で、Admin の人も一般の利用者として入る |

- ログイン：呼び名だけで入れるのは今までどおり。**Admin のアカウントの呼び名を入れるとパスワード欄が出て、正しいパスワードが無いと入れない**（研究者の決定）。失敗は IP ごと・呼び名ごとに 15 分で 5 回まで（超えると 429）。`admin_login`・`role_changed`・`model_changed` を events に記録
- 既知の危険（研究室の試作として受け入れている）：呼び名を打てば Admin のアカウントだと分かる。弱いパスワードのままにしないこと。**外に公開する前に長い乱数に変える**
- 管理者を 0 人にする変更（最後の管理者の降格）はできない

### モデルの切り替え（GPU 1枚なので、動くのはどちらか1つ）

```bash
make fast-create                                    # 一度だけ：「はやい」の vLLM コンテナを作る（起動はしない）
docker compose up -d --build model-switcher backend frontend
```

- くわしく＝`vllm`（`cyankiwi/Qwen3.8-27B-AWQ-INT4`、既定・実地実験はこれに固定）、はやい＝`vllm-fast`（`cyankiwi/Qwen3.5-9B-AWQ-4bit`、profile `fast`）。重みはホストの HF キャッシュ（`hf download cyankiwi/Qwen3.5-9B-AWQ-4bit`、約 8.5GB）
- 管理画面の「切り替える」→ 内部の `model-switcher`（ポート公開なし、Docker ソケットを使う。危険と理由は `docs/superpowers/specs/2026-10-27-model-switch-design.md` §8.1）が片方を止めて片方を起こし、`/health` と `/v1/models` を待つ。**この間（実測：2回目以降は約40秒、コンテナを作った直後の初回はコンパイルで約2分）は全員の会話が止まり**、チャットは「いまモデルを切り替えています。少し待ってからもう一度送ってください。」を返す
- **「はやい」が動いている間に全体の `docker compose up -d`（`make up`）をしない**（27B も起きて GPU を取り合う）。サービス名を指定する。戻すときは管理画面で「くわしく」へ
- 各 assistant の発話の meta と実験の書き出し（turns.csv）に `llm_profile`・`llm_model` が入る

### ログイン失敗の接続元（X-Real-IP の引き継ぎ）

管理者の呼び名のログイン・登録は、誤った合言葉を **同じ接続元から 5 回**、または **同じ呼び名に 20 回** 失敗すると 15 分止まる（`usecases/accounts.py`）。
接続元は backend が `X-Real-IP` から読む。経路は 研究室の入口（TLS 終端）→ 外側 nginx（ホスト、`chokai-proxy.conf` が `X-Real-IP $remote_addr`）→ compose の frontend nginx（`frontend/nginx-shared.conf`）→ backend。

- 内側の nginx は `set_real_ip_from`（docker の橋・ホストの私的アドレス）＋ `real_ip_header X-Real-IP` で、外側が付けた値を引き継ぐ（以前は内側が自分の `$remote_addr` で上書きし、全員が同じ値になっていた）。`compose.prod.yaml` は frontend を `127.0.0.1:5173` にしか公開しないので、信頼する送り手は外側 nginx だけ。`compose.yaml` のままだと 5173 が全インターフェースに開き、直接届いた接続は X-Real-IP を偽装できる（接続元の枠を逃れられるだけで、呼び名の枠 20 回は逃れられない）。
- 外側 nginx の `$remote_addr` が研究室の入口の IP のままなら、全員が 1 つの内部アドレスに見える。その場合に備え、backend は **内部のアドレス（私的・ループバック・リンクローカル）の接続元は接続元の枠に数えない**（呼び名の枠だけ）。誰でも 5 回で管理者を止められる状態には戻らない。
- 残る危険：接続元が区別できない環境では、誤った合言葉を 20 回送ると管理者の呼び名のログイン・登録を 15 分止められる（総当たりを許さないため、止まっている間は正しい合言葉も通さない）。合言葉は強いものにし、止められたら 15 分待つ。外側 nginx で入口の IP から実クライアントを取り出すには、`set_real_ip_from <入口の IP>; real_ip_header X-Forwarded-For;` を外側に足す（入口が XFF を付けるかは未確認）。
- 手元で確かめたのは `nginx -t`（nginx:alpine）の構文だけ。本番の二段 nginx で backend が受ける `X-Real-IP` の実値は未確認。確認は backend のログか `docker compose exec backend` から、ログイン失敗を 1 回送って接続元を出して見る。

## 自前で TLS を終端する場合の配備（nginx の見本とチェックリスト）

研究室の入口の後ろで公開する手順と公開後の更新のしかたは `deploy/README.md`。以下は自前で TLS を終端する場合の一般的な見本です。同じ内容のファイルが `deploy/nginx/chokai-agent-https.conf`（レート制限は `deploy/nginx/chokai-limits.conf`）にあります。

実地実験（参加者のスマホから使う）の前に確かめること。TLS はアプリに入れず、配備の設定で用意します。

1. **`make up PROD=1`** で起動する（`!override` のため docker compose v2.24.4 以降。`docker compose version` で確認）（`compose.prod.yaml`：backend は `COOKIE_SECURE=true`、frontend は `127.0.0.1:5173` だけで待ち受ける）。
   公開時は `COOKIE_SECURE=true` にする（`Secure` 付きの Cookie は HTTPS でしか送られない。HTTP のままだとログインが保たれない）。`false` のまま公開すると Cookie が HTTP でも送られる。`false` で起動すると backend のログに警告が出る。`make doctor PROD=1` で確かめる
2. **外側 nginx は HTTPS で待ち受け、`http://127.0.0.1:5173` へ中継**する。参加者のブラウザが開くのは HTTPS の URL だけにする（見本は下）

外側 nginx の見本（`example.jp` は実際のホスト名に替える）：

```nginx
# 以下は http コンテキスト内（server の外）に置く。
limit_req_zone $binary_remote_addr zone=auth:10m rate=10r/m;
# chat・plan・route・events は セッションの cookie の値（無ければ接続元）で数える。入口の後ろで全参加者が同じ接続元に見えても枠を分け合わない（map と各 zone は chokai-limits.conf）
# cookie が無い・無効な要求は backend が 401 にして LLM に届かない。有効な cookie ごとの同時実行は backend が 409 で止める
# chat の枠（zone=chat、30r/m・burst 20）と 429 の JSON 応答は deploy/nginx/chokai-limits.conf・chokai-agent-https.conf を見る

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

## バックアップと復元

バックアップは `PROD=1 make db-backup`（`backups/<DB>-<JST日時>.sql.gz`）。
終了時は `PROD=1 make day-end` で全員の記録の書き出しとバックアップを続けて行う。
復元は `PROD=1 make db-restore FILE=backups/戻すファイル.sql.gz`（既存データを消す。`y` の確認あり）。
復元後は `PROD=1 make restart`。初日前だけ `PROD=1 make db-reset` で試用データを消す（バックアップと確認あり）。
`backups/` は Git の対象外。2日目以降はリセットせず、参加者数は累計で照合する。

当日の手順は [22_field_runbook.md](22_field_runbook.md)。

## 記録の書き出し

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
列の定義は `docs/21_stage2_design.md` の §21.8（`interests_initial` は最初のプランの時点の関心で、オンボーディングの選択の近似）。

## DB を直接見る

読むだけです。`docker exec` で compose の postgres に入ります。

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
