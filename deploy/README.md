# 公開の手順（外側 nginx）

研究室の手順書（「NginxでWebアプリを公開する」）に沿う。この構成では **静的ファイルを /var/www に置かず**、
compose の frontend（nginx、`127.0.0.1:5173`）へ全部を中継する（frontend 側の nginx が `/chat` 等を backend へ配る）。

## 1. このサーバ（TLS は研究室の入口が終端し、http://172.28.208.113:80/ へ転送してくる）

```bash
sudo apt install -y nginx
sudo cp deploy/nginx/chokai-limits.conf /etc/nginx/conf.d/chokai-limits.conf
sudo cp deploy/nginx/chokai-agent-http.conf /etc/nginx/sites-available/chokai-agent
sudo ln -sf /etc/nginx/sites-available/chokai-agent /etc/nginx/sites-enabled/chokai-agent
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx && sudo systemctl enable --now nginx
```

ブラウザで `https://mafu.cps.akita-pu.ac.jp/` を開き、登録→相談→プランまで通す。そのあと compose を公開用に切り替える（sudo 不要）：

```bash
docker compose -f compose.yaml -f compose.prod.yaml up -d --no-deps backend frontend
PROD=1 make doctor
```

## 2. このサーバ自身で TLS を終端する場合（今回は使わない）

証明書を用意する（どれか）。
- Let's Encrypt（ホストがインターネットから届く場合）：`sudo apt install certbot python3-certbot-nginx && sudo certbot --nginx -d <ホスト名>`
- 学内 CA の証明書：`/etc/nginx/certs/server.crt` と `server.key` に置く
- 自己署名（mkcert。研究室の端末だけで使う場合）：`make cert ARGS="<ホスト名>"` で `data/certs/` に作り、`sudo mkdir -p /etc/nginx/certs && sudo cp data/certs/server.crt data/certs/server.key /etc/nginx/certs/`。端末に mkcert のルート CA を入れる

```bash
sudo cp deploy/nginx/chokai-agent-https.conf /etc/nginx/sites-available/chokai-agent
sudo sed -i 's/mafu.cps.akita-pu.ac.jp/<実際のホスト名>/' /etc/nginx/sites-available/chokai-agent
sudo nginx -t && sudo systemctl reload nginx
# compose を公開用に（COOKIE_SECURE=true、frontend は 127.0.0.1:5173 だけ）。sudo は不要
docker compose -f compose.yaml -f compose.prod.yaml up -d --no-deps backend frontend
PROD=1 make doctor
```

HTTPS に切り替えたあとは、HTTP の `http://<ホスト名>/` は 301 で HTTPS へ送られる。

## 3. 確認コマンド

`sudo nginx -t`、`sudo systemctl status nginx`、`sudo tail -f /var/log/nginx/error.log`、`sudo nginx -T`
