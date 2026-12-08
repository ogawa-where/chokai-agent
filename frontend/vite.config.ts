import path from "node:path";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// dev サーバは nginx（nginx-shared.conf・deploy/nginx/*.conf）が中継するパスと同じものをバックエンド（uvicorn）へ中継する。
// 両者の一覧は test/dev-proxy.test.ts が突き合わせる。パスを足すときは nginx 側と一緒に直す。
// 同一オリジンになるので CORS 設定が要らず、VITE_API_BASE も空のままで動く。
// SSE を握り潰さないよう、プロキシ側のバッファリングは Vite 既定（無効）のまま。
const BACKEND = process.env.VITE_BACKEND_ORIGIN ?? "http://localhost:8100";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    proxy: {
      "/areas": { target: BACKEND, changeOrigin: true },
      "/stt": { target: BACKEND, changeOrigin: true },
      "/chat": { target: BACKEND, changeOrigin: true },
      "/model": { target: BACKEND, changeOrigin: true },
      "/health": { target: BACKEND, changeOrigin: true },
      "/plan": { target: BACKEND, changeOrigin: true },
      "^/admin/": { target: BACKEND, changeOrigin: true },
      "/auth": { target: BACKEND, changeOrigin: true },
      "/conversations": { target: BACKEND, changeOrigin: true },
      "/events": { target: BACKEND, changeOrigin: true },
      "/saved-plans": { target: BACKEND, changeOrigin: true },
      "/plans/saved": { target: BACKEND, changeOrigin: true },
      // POST /route と /route/origins だけ（"/route" の前方一致だと将来の画面のパス /routes… も奪う）
      "^/route(/|$)": { target: BACKEND, changeOrigin: true },
    },
  },
});
