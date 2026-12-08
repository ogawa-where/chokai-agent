// @vitest-environment node
// vite の dev プロキシと nginx の中継パスがずれていないかを、設定ファイルを読んで比べる。
// （dev で POST /events が 404 になり、操作の記録が取れなかった不具合の再発防止。）
import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

import config from "../vite.config";

const root = path.resolve(__dirname, "../..");
const NGINX_FILES = [
  "frontend/nginx-shared.conf",
  "deploy/nginx/chokai-agent-http.conf",
  "deploy/nginx/chokai-agent-https.conf",
];

/** location ブロックのうち、バックエンドへ中継するもの（proxy_pass か chokai-proxy を含む）の先頭の 1 区間。 */
function proxiedSegments(conf: string): string[] {
  const found: string[] = [];
  const re = /location\s+(?:=\s+)?(\/\S*)\s*\{/g;
  for (let m = re.exec(conf); m; m = re.exec(conf)) {
    let depth = 1;
    let i = re.lastIndex;
    while (depth > 0 && i < conf.length) {
      if (conf[i] === "{") depth++;
      else if (conf[i] === "}") depth--;
      i++;
    }
    const body = conf.slice(re.lastIndex, i);
    const seg = m[1]!.split("/")[1]!;
    // "location /" は画面の配信（SPA）。中継ではない。
    if (seg && /proxy_pass|chokai-proxy/.test(body)) found.push(seg);
  }
  return found;
}

const nginx = new Set(
  NGINX_FILES.flatMap((f) => proxiedSegments(readFileSync(path.join(root, f), "utf8"))),
);
const vite = new Set(
  Object.keys(config.server?.proxy ?? {}).map((k) => k.replace(/^\^/, "").split("/")[1]!.replace(/\(.*$/, "")),
);

it("nginx が中継するパスは、すべて vite の dev プロキシにもある", () => {
  expect(nginx.size).toBeGreaterThan(8);
  expect([...nginx].filter((s) => !vite.has(s))).toEqual([]);
});

it("vite の dev プロキシにあるパスは、nginx のどれかが中継している", () => {
  expect([...vite].filter((s) => !nginx.has(s))).toEqual([]);
});
