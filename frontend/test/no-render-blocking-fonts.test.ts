import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

const root = join(__dirname, "..");

it("CSS に外部の @import が無い（フォントの読み込みが応答しないと、画面が出るまで待たされる）", () => {
  const dir = join(root, "src/styles");
  for (const file of readdirSync(dir).filter((f) => f.endsWith(".css"))) {
    expect(readFileSync(join(dir, file), "utf8"), file).not.toMatch(/@import\s+(url\()?["']?https?:/);
  }
});

it("index.html の外部スタイルシートは media=print の onload 切り替え（描画を止めない）で、noscript の代替がある", () => {
  const html = readFileSync(join(root, "index.html"), "utf8");
  const links = [...html.replace(/<noscript>[\s\S]*?<\/noscript>/g, "").matchAll(/<link\b[^>]*>/g)]
    .map((m) => m[0])
    .filter((l) => /rel="stylesheet"/.test(l) && /href="https?:/.test(l));
  expect(links.length).toBeGreaterThan(0);
  for (const l of links) {
    expect(l).toMatch(/media="print"/);
    expect(l).toMatch(/onload="this\.media='all'"/);
    expect(l).toMatch(/display=swap/);
  }
  expect(html).toMatch(/<noscript>\s*<link[^>]*rel="stylesheet"[^>]*fonts\.googleapis\.com/);
  expect(html).toMatch(/<link[^>]*rel="preconnect"[^>]*href="https:\/\/fonts\.googleapis\.com"/);
});
