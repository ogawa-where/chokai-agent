import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";
const css = readFileSync(path.resolve(__dirname, "../src/styles/plan.css"), "utf8");
const rule = (selector: string) => css.slice(css.indexOf(`${selector} {`)).split("}")[0];
it("稜線は中央の160pxで淡く表示する", () => {
  for (const declaration of ["width: min(160px, 100%)", "height: auto", "margin: 12px auto 0", "opacity: .35"])
    expect(rule(".empty-ridge")).toContain(declaration);
});
it("質問は2列の丸いカードで64pxの高さを保つ", () => {
  expect(rule(".starters")).toContain("grid-template-columns: repeat(2, minmax(0, 1fr))");
  for (const declaration of [
    "min-height: 64px",
    "border: 1px solid var(--border)",
    "border-radius: 16px",
    "background: var(--card)",
    "font-size: 1rem",
    "text-align: left",
  ])
    expect(rule(".starter")).toContain(declaration);
  expect(css).toContain(".starter:active { background: var(--surface-soft); }");
});
it("低い画面では木と稜線を隠して候補を詰める", () => {
  const landscape = css.slice(css.indexOf("@media (max-height: 480px)"));
  expect(landscape).toContain(".empty-tree,");
  expect(landscape).toContain('[data-testid="empty-ridge"],');
  expect(landscape).toContain("margin-top: 8px");
});

// スマホの行程は時刻をカードの上に置く。PC（既定）は時刻の列のまま。
it("行程は既定で時刻の列つき、419px以下では1列で時刻がカードの上", () => {
  expect(rule(".timeline-row")).toContain("grid-template-columns: 3.5rem minmax(0, 1fr)");
  const narrow = css.slice(css.indexOf("@media (max-width: 419px) {\n  .timeline-row"));
  const block = narrow.slice(0, narrow.indexOf("\n}\n"));
  expect(block).toContain(".timeline-row:not(.timeline-terminal) { grid-template-columns: minmax(0, 1fr); gap: 0; }");
  expect(block).toContain("> time { padding: 8px 0 0 12px; }");
  expect(block).not.toContain(".timeline-terminal { grid-template-columns");
  expect(rule(".timeline-terminal")).toContain("grid-template-columns: 3.5rem max-content minmax(0, 1fr)");
});

// 地図の出典カード（開いたときの文字）も14px。ほかのCSSに14px未満は残っていない（地図の札・縮んだ表示を除く）。
it("出典カードは14px、地図の札と縮小表示以外に14px未満の文字を残さない", () => {
  expect(rule(".plan-map.leaflet-container .plan-map-attribution .leaflet-control-attribution")).toContain(
    "font-size: 0.875rem",
  );
  const small = [...css.matchAll(/([^{}]+)\{([^{}]*font-size:\s*(?:[0-9]|1[0-3])px[^{}]*)\}/g)].map((m) =>
    m[1]!.trim(),
  );
  for (const selector of small) expect(selector).toMatch(/leaflet-control-attribution/);
});

it("390pxでは入口を縦に積み、説明は14pxにする", () => {
  expect(css).toContain("@media (max-width: 639px) { .starters { grid-template-columns: minmax(0, 1fr); } }");
  expect(rule(".entry-description")).toContain("font-size: 0.875rem");
});
