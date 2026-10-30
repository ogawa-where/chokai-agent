# 公開の手順（研究室の手順書「NginxでWebアプリを公開する」に沿う）

構成（2026-10-31）：研究室の入口 `https://mafu.cps.akita-pu.ac.jp` が TLS を終端し、このサーバの `http://172.28.208.113:80/` へ転送してくる。
このサーバの nginx が、画面（frontend のビルド `dist`）を `/var/www/chokai-agent/dist` から配り、API は compose の frontend nginx（`127.0.0.1:5173`）経由で backend へ中継する。

## 1. 画面を /var/www に置く（手順書 1.1）

```bash
./deploy/publish-www.sh            # npm run build のあと、コピー用の sudo コマンドを表示する
sudo mkdir -p /var/www/chokai-agent && sudo rm -rf /var/www/chokai-agent/dist && sudo cp -r frontend/dist /var/www/chokai-agent/dist
```

画面を更新したときは、この2行をもう一度実行する。

## 2. nginx の設定（手順書 1.2・2）

```bash
sudo apt install -y nginx
sudo cp deploy/nginx/chokai-limits.conf /etc/nginx/conf.d/chokai-limits.conf
sudo cp deploy/nginx/chokai-proxy.conf  /etc/nginx/snippets/chokai-proxy.conf
sudo cp deploy/nginx/chokai-agent-http.conf /etc/nginx/sites-available/chokai-agent
sudo ln -sf /etc/nginx/sites-available/chokai-agent /etc/nginx/sites-enabled/chokai-agent
sudo rm -f /etc/nginx/sites-enabled/default
```

## 3. 反映（手順書 1.3）

```bash
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl reload nginx
```

ブラウザで `https://mafu.cps.akita-pu.ac.jp/` を開き、登録→相談→プランまで通す。

## 4. compose を公開用に（sudo 不要）

```bash
docker compose -f compose.yaml -f compose.prod.yaml up -d --no-deps backend frontend
PROD=1 make doctor
```

backend は `COOKIE_SECURE=true`（Cookie は HTTPS でしか送られない）、frontend は `127.0.0.1:5173` だけで待ち受ける。

## 確認コマンド

`sudo nginx -t`、`sudo systemctl status nginx`、`sudo tail -f /var/log/nginx/error.log`、`sudo nginx -T`
