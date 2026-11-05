import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";
const css = readFileSync(path.resolve(__dirname, "../src/styles/plan.css"), "utf8");
const rule = (selector: string) => css.slice(css.indexOf(`${selector} {`)).split("}")[0];
it("稜線は中央の160pxで淡く表示する", () => {
  for (const declaration of ["width: min(160px, 100%)", "height: auto", "margin: 12px auto 0", "opacity: .35"]) expect(rule(".empty-ridge")).toContain(declaration);
});
it("質問は2列の丸いカードで64pxの高さを保つ", () => {
  expect(rule(".starters")).toContain("grid-template-columns: repeat(2, minmax(0, 1fr))");
  for (const declaration of ["min-height: 64px", "border: 1px solid var(--border)", "border-radius: 16px", "background: var(--card)", "font-size: 15px", "text-align: left"]) expect(rule(".starter")).toContain(declaration);
  expect(css).toContain(".starter:active { background: var(--surface-soft); }");
});
it("低い画面では木と稜線を隠して候補を詰める", () => {
  const landscape = css.slice(css.indexOf("@media (max-height: 480px)"));
  expect(landscape).toContain(".empty-tree,");
  expect(landscape).toContain('[data-testid="empty-ridge"],');
  expect(landscape).toContain("margin-top: 8px");
});

// 2026-11-06 B8：スマホの行程は時刻をカードの上に置く。PC（既定）は時刻の列のまま。
it("行程は既定で時刻の列つき、419px以下では1列で時刻がカードの上", () => {
  expect(rule(".timeline-row")).toContain("grid-template-columns: 3.5rem minmax(0, 1fr)");
  const narrow = css.slice(css.indexOf("@media (max-width: 419px) {\n  .timeline-row"));
  const block = narrow.slice(0, narrow.indexOf("\n}\n"));
  expect(block).toContain(".timeline-row:not(.timeline-terminal) { grid-template-columns: minmax(0, 1fr); gap: 0; }");
  expect(block).toContain("> time { padding: 8px 0 0 12px; }");
  expect(block).toContain(".timeline-terminal { grid-template-columns: 3.5rem minmax(0, 1fr)");
});
