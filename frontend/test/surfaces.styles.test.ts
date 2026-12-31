import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";
const src = path.resolve(__dirname, "../src");
const read = (file: string) => readFileSync(path.join(src, file), "utf8");
const css = read("styles/plan.css");
const block = (selector: string) => css.slice(css.indexOf(selector + " {")).split("}")[0];
const walk = (dir: string): string[] =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)],
  );
it("アプリの角丸は設計のスケールを使う", () => {
  for (const file of [...walk(path.join(src, "app")), ...walk(path.join(src, "styles"))].filter((f) =>
    /\.(tsx|css)$/.test(f),
  )) {
    // 停止記号・要点マーカーの3pxと地図出典バッジの6pxは用途別の例外。
    const text = readFileSync(file, "utf8").replace(
      /\.(?:composer-stop|answer-mark|plan-map-attribution-text)\s*\{[^}]*\}/g,
      "",
    );
    expect(text, file).not.toMatch(
      /\brounded-sm\b|\brounded(?=[\s"]|$)|rounded-\[(?:2|4|6)px\]|border-radius:\s*(?:0|[2-6]px)\s*;/,
    );
  }
});
it("ヘッダーの題と利用者名は一行で省略する", () => {
  for (const value of ["white-space: nowrap", "overflow: hidden", "text-overflow: ellipsis", "min-width: 0"])
    expect(block(".chat-header-title")).toContain(value);
  const chat = read("app/components/ChatScreen.tsx");
  const header = read("app/components/chat/ChatHeader.tsx");
  expect(header).toContain("chat-header-title truncate whitespace-nowrap");
  expect(read("app/components/UserMenu.tsx")).toContain("max-w-[min(30vw,12rem)] truncate whitespace-nowrap");
  expect(chat + header).not.toContain("bg-background border-b border-border");
});
it("シート上端24px・つまみ36×4px・写真16pxを保つ", () => {
  expect(block(".forest-sheet")).toContain("border-radius: 24px 24px 0 0");
  expect(css).toContain(".forest-sheet { border-radius: 24px; }");
  expect(read("app/components/BottomSheet.tsx")).toContain("h-1 w-9 rounded-full bg-border");
  expect(css).toContain(".activity-hero { border-radius: 16px; }");
  expect(css).toContain(".dark .forest-sheet { box-shadow: none; }");
  expect(css).toContain("@media (prefers-color-scheme: dark) { .forest-sheet { box-shadow: none; } }");
});
it("保存カードは16px、地図の札は丸くする", () => {
  expect(block('[data-testid="saved-row"]')).toContain("border-radius: 16px");
  expect(block(".plan-map .route-label")).toContain("border-radius: 9999px");
});
it("挨拶は改行を含まない日英の会話への誘い", () => {
  const text = read("app/lib/i18n.ts");
  const greeting = text.slice(text.indexOf('"chat.greeting":'), text.indexOf('"chat.starter1":'));
  expect(greeting).toContain("行きたい場所や、やってみたいことから、鳥海国定公園での一日をいっしょに考えます。");
  expect(greeting).toContain(
    "Tell me where you'd like to go or what you'd like to do. I'll help you plan a day in Chokai Quasi-National Park.",
  );
  expect(greeting).not.toContain("\\n");
});
