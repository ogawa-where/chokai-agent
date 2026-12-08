# 公開（デプロイ）の手順書

2026-10-31 に `https://mafu.cps.akita-pu.ac.jp/` で公開した手順と、公開後に更新するときの手順。
研究室の手順書「NginxでWebアプリを公開する」に沿い、sudo が要る操作と要らない操作を分けて書く。

## 構成

```
参加者のブラウザ ──HTTPS──▶ 研究室の入口 (mafu.cps.akita-pu.ac.jp = gateway.internal、TLS を終端)
                                   │ HTTP
                                   ▼
                      このサーバ (mafu, mafu.internal) の nginx :80
                      ├─ 画面: /var/www/chokai-agent/dist（frontend のビルド）を直接配る
                      └─ API (/chat /auth /plan /conversations …): 127.0.0.1:5173 へ中継
                                   │
                                   ▼
                      docker compose: frontend(nginx) → backend → vllm / postgres / osrm / stt
```

- 証明書はこのサーバには不要（入口が持つ）。ブラウザは HTTPS で開くので「現在地から」と音声入力が使える。
- このサーバの iptables は既定 DROP。入口（gateway.internal）からの 80 番だけを受ける。
- 設定ファイルはこのディレクトリが正本：`nginx/chokai-agent-http.conf`（server）、`nginx/chokai-proxy.conf`（中継の共通設定）、`nginx/chokai-limits.conf`（レート制限）。

## A. 最初のデプロイ（2026-10-31 に実施済み）

### A-1. compose を起動しておく（sudo 不要）

```bash
make osrm-build          # 初回だけ（道路網）
make up                  # 7サービス。モデルは「くわしい（Qwen3.8 27B）」
make doctor
```

### A-2. 画面を /var/www に置く（手順書 1.1）

```bash
./deploy/publish-www.sh                                   # frontend をビルド（sudo 不要）
sudo mkdir -p /var/www/chokai-agent
sudo rm -rf /var/www/chokai-agent/dist && sudo cp -r frontend/dist /var/www/chokai-agent/dist
```

### A-3. nginx を入れて設定を置く（手順書 1.2・2）

```bash
sudo apt install -y nginx
sudo cp deploy/nginx/chokai-limits.conf /etc/nginx/conf.d/chokai-limits.conf
sudo cp deploy/nginx/chokai-proxy.conf  /etc/nginx/snippets/chokai-proxy.conf
sudo cp deploy/nginx/chokai-agent-http.conf /etc/nginx/sites-available/chokai-agent
sudo ln -sf /etc/nginx/sites-available/chokai-agent /etc/nginx/sites-enabled/chokai-agent
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl enable --now nginx && sudo systemctl reload nginx
```

### A-4. ファイアウォールで 80 番を開ける（入口のサーバからだけ）

```bash
sudo iptables -A INPUT -p tcp -s gateway.internal --dport 80 -j ACCEPT      # 即時
sudo sed -i '/^#（以下に、ルールを追加）/a\
## 体験ガイドAI（研究室の入口 gateway.internal からの HTTP だけ受ける。2026-10-31）\
iptables -A INPUT -p tcp -s gateway.internal --dport 80 -j ACCEPT' /etc/init.d/my_iptables_on.sh   # 再起動後も残す
```

### A-5. 確かめる

- サーバ内：`curl -s -H "Host: mafu.cps.akita-pu.ac.jp" http://127.0.0.1/health`（200）、`curl -s -H "Host: mafu.cps.akita-pu.ac.jp" http://127.0.0.1/ | grep -o "<title>[^<]*"`
- 入口から届いているか：`sudo tail -f /var/log/nginx/access.log`（gateway.internal からの行が出る）
- スマホで `https://mafu.cps.akita-pu.ac.jp/` を開き、登録→相談→プラン→「現在地から」→音声入力。

### A-6. compose を公開用に（sudo 不要。A-5 のあと）

```bash
docker compose -f compose.yaml -f compose.prod.yaml up -d --no-deps backend frontend
PROD=1 make doctor
```

backend は `COOKIE_SECURE=true`（Cookie は HTTPS でしか送られない）、frontend は `127.0.0.1:5173` だけで待ち受ける。
**注意**：これ以降、compose の中（`http://frontend`）へ HTTP で入る自動試験はログインが保てない。評価は公開 URL 経由か、`compose.prod.yaml` を重ねない使い捨てコンテナで行う。

## B. 公開後の更新

`deploy/update.sh` で行う。どれも `git pull` のあとに実行する。

```bash
./deploy/update.sh frontend   # 画面を変えた：ビルドして /var/www/chokai-agent/dist を入れ替える
./deploy/update.sh backend    # backend を変えた：compose で作り直し、healthy まで待つ
./deploy/update.sh all        # 両方
./deploy/update.sh check      # 公開状態の確認（画面・API・compose）
./deploy/update.sh nginx      # nginx の設定を変えた（これだけ sudo。差分を表示して置き直し、nginx -t → reload）
```

**sudo を使わずに更新できるようにする（推奨。一度だけ）**：画面の置き場をこの利用者の所有にする。nginx は読めればよい。

```bash
sudo chown -R "$USER":"$USER" /var/www/chokai-agent
```

これをしていないと、`frontend` の更新だけ sudo の `cp` を使う（スクリプトは固定のパスにしか sudo を使わず、入力をコマンドに混ぜない）。

backend のイメージを作り直すときの依存は `backend/uv.lock` の版で固定されている（`backend/Dockerfile` が `uv export --frozen` で書き出す）。
依存を変えたら、`cd backend && uv lock`（`uv lock --check` が通ること）で lock を更新して一緒にコミットし、`./deploy/update.sh backend` で作り直す。
lock を更新しなければ、作り直しても依存の版は変わらない。

変えたものごとの対応：

| 変えたもの | やること | sudo |
|---|---|---|
| qilin を足す・外す | `.env` の `VLLM_EXTRA_BASE_URLS` に `http://qilin.internal:8000/v1` を設定／空にし、`docker compose up -d backend` で反映する。詳細モデルだけが対象 | 不要 |
| 画面（frontend/） | `./deploy/update.sh frontend` | 不要（chown 済みなら） |
| backend（backend/、ナレッジの読み込み含む） | `./deploy/update.sh backend` | 不要 |
| 画面と backend の両方 | `./deploy/update.sh all` | 不要 |
| ナレッジ（chokai_knowledge/）の文章・体験データ | backend を作り直し、検索の索引も作り直す：`make index`（vLLM を一時停止して数分） | 不要 |
| 音声認識（stt/） | `./deploy/update.sh stt` | 不要 |
| nginx の設定（deploy/nginx/） | `./deploy/update.sh nginx` | 要 |
| .env（ADMIN_PASSPHRASE 等） | `docker compose -f compose.yaml -f compose.prod.yaml up -d --no-deps backend` | 不要 |
| モデルの切り替え | 管理画面（/admin）か README「管理画面とモデルの切り替え」。実験中は「くわしい」に固定 | 不要 |

- compose の中の frontend イメージも `up -d --build` で更新されるが、参加者が見るのは /var/www の方。**画面を変えたら必ず /var/www へコピーする**（コピーを忘れると API だけ新しくなる）。
- `index.html` は `Cache-Control: no-store` で配っているので、コピーすれば次の読み込みから新しくなる。`assets/` はファイル名にハッシュが付くので古いキャッシュと衝突しない。
- `make up` / `make restart` は全サービス（vLLM 含む）を作り直して数分止まる。実験中は避け、上の `--no-deps` の形で必要なものだけ作り直す。

### 更新後の確認

```bash
curl -s -H "Host: mafu.cps.akita-pu.ac.jp" http://127.0.0.1/health        # backend
curl -s -H "Host: mafu.cps.akita-pu.ac.jp" http://127.0.0.1/ | grep -o 'assets/index-[^"]*'   # 画面のビルド名が変わっている
docker compose ps                                                           # すべて healthy
```

スマホでも一度開いて、登録→相談まで通す。

### 戻すとき

- 画面：`git checkout <前のコミット> -- frontend` → ビルド → コピー（または直前の `frontend/dist` を取っておく）。
- backend：`git checkout <前のコミット>` → `docker compose -f compose.yaml -f compose.prod.yaml up -d --build --no-deps backend`。
- データ：`make db-backup` / `make db-restore FILE=`（README）。

## C. 実験の当日

`docs/22_field_runbook.md`（前日の確認、初日前の `make db-reset`、日末の `make day-end`）。

## D. 困ったとき

| 症状 | 見るところ |
|---|---|
| 504 Gateway Time-out（入口から） | このサーバの nginx に届いていない：`sudo iptables -S INPUT \| grep 80`、`systemctl status nginx`、`sudo tail /var/log/nginx/access.log` に gateway.internal の行があるか |
| 「混み合っています」が出る | 順番待ちは最長180秒。qilin が止まっていないか、backend の死活確認と `VLLM_EXTRA_BASE_URLS` を確認。枠は健全なサーバ数 × 4（詳細2台=8、はやいモデル=4）。`CHAT_MAX_CONCURRENT` を明示しているとその値が優先されるので、古い4固定が残っていないか確認 |
| 画面は出るが相談で止まる | `docker compose ps`（backend・vllm が healthy か）、`docker compose logs --tail 100 backend` |
| ログインが保てない | compose を公開用にしたか（COOKIE_SECURE）。HTTP で開いていないか |
| 返事が途中で切れる／まとめて届く | nginx の `/chat`・`/plan` の `proxy_buffering off` と `proxy_read_timeout 600s` が残っているか（`sudo nginx -T \| grep -A12 "location = /chat"`） |
| 地図が地理院の淡色地図になる（OpenFreeMap の色つきの地図が出ない） | `.mjs` の MIME。`./deploy/update.sh check` で `content-type: text/javascript` か。`application/octet-stream` なら `./deploy/update.sh nginx` で `chokai-agent-http.conf` の `.mjs` の location を置く（2026-11-03 に追加） |
| nginx の設定を変えたのに効かない | `sudo nginx -t` → `sudo systemctl reload nginx`。`sudo nginx -T` で実際に読まれている設定を見る |
