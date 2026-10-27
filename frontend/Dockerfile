# 鳥海国定公園 観光AIエージェント — フロントエンド（Vite ビルド → nginx 配信）
#
# dev（vite）と同じく /chat・/health は同一オリジンで受けてバックエンドへ中継する。
# VITE_API_BASE は未設定のまま＝相対パス（src/app/lib/api.ts）なので、
# ビルド時に API のオリジンを埋め込む必要はない。
FROM node:22-bookworm-slim AS build
WORKDIR /app

# 依存のインストールだけ先に済ませてレイヤをキャッシュする
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx-shared.conf /etc/nginx/snippets/chokai-shared.conf
COPY nginx-https.conf /etc/nginx/templates-off/https.conf
COPY --chmod=755 40-chokai-https.sh /docker-entrypoint.d/40-chokai-https.sh
EXPOSE 80 443
