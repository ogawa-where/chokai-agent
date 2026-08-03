// vitest/config は vite の defineConfig を `test` キー付きで再エクスポートする。
// vite.config.ts とは別ファイルにして、テスト実行に不要な tailwind プラグインや
// dev プロキシを噛ませない。
import path from "node:path";

import react from "@vitejs/plugin-react";
import { coverageConfigDefaults, defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: "./test/setup.ts",
    include: ["test/**/*.test.{ts,tsx}", "src/**/*.test.{ts,tsx}"],
    exclude: ["**/node_modules/**", "dist/**"],
    // Opt-in: `npm run test:cov`. v8 provider (no instrumentation, fast).
    coverage: {
      provider: "v8",
      reporter: ["text", "html"],
      // 設定・ビルド生成物・型のみのファイルは対象外。
      exclude: [
        "**/*.config.*",
        "dist/**",
        "**/*.d.ts",
        ...coverageConfigDefaults.exclude,
      ],
    },
  },
});
