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
