import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

const read = (name: string) => readFileSync(path.resolve(__dirname, "../src", name), "utf8");
const plan = read("styles/plan.css");
const rule = (css: string, selector: string) => {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const start = css.search(new RegExp("^ *" + escaped + " \\{", "m"));
  expect(start, selector).toBeGreaterThanOrEqual(0);
  return css.slice(css.indexOf("{", start) + 1, css.indexOf("}", start));
};

it("注意行には左の色線を付けず、案の比較差分だけで使う", () => {
  const stripes = [...plan.matchAll(/([^{}]+)\{[^{}]*border-left:\s*3px[^{}]*\}/g)];
  expect(stripes.map((m) => m[1]!.replace(/\/\*[\s\S]*?\*\//g, "").trim())).toEqual([
    ".proposal-comparison .proposal-line",
    ".proposal-comparison .proposal-changed",
  ]);
  expect(plan).not.toContain('data-slot="lunch"');
  expect(rule(plan, ".slot-layout, .summary-row")).toContain("grid-template-columns: 3.5em minmax(0, 1fr)");
});

it("体験は丸いカード、移動は素の行で示す", () => {
  expect(plan).not.toMatch(/\.itinerary-timeline::before|\.slot-heading::before/);
  expect(rule(plan, ".itinerary-timeline")).toContain("min-width: 0");
  expect(rule(plan, ".itinerary-row")).not.toContain("border-top");
  for (const value of [
    "background: var(--card)",
    "border: 1px solid var(--border-soft)",
    "border-radius: 16px",
    "padding: 14px 16px",
    "margin-block: 5px",
    "box-shadow: none",
  ])
    expect(rule(plan, ".slot-card")).toContain(value);
  expect(rule(plan, ".slot-card.is-active")).toContain("border: 2px solid var(--primary)");
  expect(rule(plan, ".slot-card button:hover .slot-title")).toContain("text-decoration: underline");
});

it("時刻は16pxの太い等幅数字、地図ピンは丸い札を重ねる", () => {
  for (const value of [
    "width: 3.5em",
    "font-size: 1rem",
    "font-weight: 700",
    "font-variant-numeric: tabular-nums",
    "color: var(--foreground)",
  ])
    expect(rule(plan, ".slot-time")).toContain(value);
  for (const value of [
    "width: 24px",
    "height: 24px",
    "border-radius: 9999px",
    "font-size: 0.875rem",
    "font-weight: 700",
    "font-variant-numeric: tabular-nums",
    "color: var(--accent-soft-foreground)",
  ])
    expect(rule(plan, ".summary-no, .slot-no")).toContain(value);
  for (const value of [
    "width: var(--pin-size)",
    "border-radius: 9999px",
    "background: var(--pin-fill)",
    "border: 2px solid var(--pin-border)",
  ])
    expect(rule(plan, ".plan-pin-number")).toContain(value);
  expect(rule(plan, ".plan-pin-number + .plan-pin-number")).toContain("margin-left: calc(-1 * var(--pin-overlap))");
});

it("要約は20pxの白いカード、開く操作は44pxの丸い主ボタン", () => {
  const summary = rule(plan, ".summary-card");
  for (const value of [
    "background: var(--card)",
    "border-radius: 20px",
    "border: 1px solid var(--border-soft)",
    "box-shadow: var(--shadow-card)",
    "padding: 16px",
  ])
    expect(summary).toContain(value);
  for (const value of [
    "min-height: 44px",
    "font-size: 1rem",
    "border: 1px solid var(--primary)",
    "background: var(--primary)",
    "border-radius: 9999px",
    "color: var(--primary-foreground)",
  ])
    expect(rule(plan, ".summary-open")).toContain(value);
});

it("明暗とも確認の札は透明な地と1px罫", () => {
  for (const badge of [
    rule(plan, ".level-check"),
    rule(read("styles/dark.css"), ".level-check"),
    rule(read("styles/theme.css"), ".dark .level-check"),
  ]) {
    expect(badge).toContain("background: transparent");
    expect(badge).toContain("border: 1px solid var(--border)");
    expect(badge).toContain("border-radius: 9999px");
    expect(badge).toContain("color: var(--muted-foreground)");
  }
});

it("明暗とも自由時間の注記は箱も下線もない14pxの補助文字", () => {
  for (const note of [
    rule(plan, ".free-note"),
    rule(read("styles/dark.css"), ".free-note"),
    rule(read("styles/theme.css"), ".dark .free-note"),
  ]) {
    for (const value of [
      "background: transparent",
      "border: none",
      "padding: 0;",
      "font-size: 0.875rem",
      "color: var(--muted-foreground)",
    ])
      expect(note).toContain(value);
    expect(note).not.toMatch(/border-radius|text-decoration|text-underline/);
  }
  expect(read("styles/dark.css")).not.toMatch(/\.free-note,\s*\.level-check\s*\{/);
  expect(read("styles/theme.css")).not.toMatch(/\.dark \.free-note,\s*\.dark \.level-check\s*\{/);
});

it("行程の題は語のまとまりで折り返し、既存のtext-wrapを保つ", () => {
  const title = rule(plan, ".slot-title");
  expect(title).toContain("word-break: auto-phrase");
  expect(title).toContain("text-wrap: pretty");
  expect(title).toContain("text-wrap: balance");
});

it("要約番号は淡い緑の丸い札", () => {
  expect(rule(plan, ".summary-no, .slot-no")).toContain("background: var(--accent-soft)");
  expect(rule(plan, ".summary-no, .slot-no")).toContain("display: inline-flex");
  expect(rule(plan, ".summary-row .slot-time")).toContain("font-size: 0.9375rem");
});

it("ズームは枠なしの縦並びと44px・四隅12pxのボタンにする", () => {
  const selectors = [".plan-map .leaflet-touch .leaflet-bar", ".plan-map .leaflet-control-zoom.leaflet-bar"];
  const block = (selector: string) => {
    const start = plan.indexOf(selector);
    expect(start).toBeGreaterThanOrEqual(0);
    return plan.slice(plan.indexOf("{", start) + 1, plan.indexOf("}", start));
  };
  for (const selector of selectors) {
    for (const value of [
      "border: none;",
      "background: none;",
      "padding: 0;",
      "overflow: visible;",
      "box-shadow: none;",
      "display: flex;",
      "flex-direction: column;",
      "gap: 4px;",
    ])
      expect(block(selector)).toContain(value);
    for (const suffix of [" a,", " a:first-child,", " a:last-child"]) {
      for (const value of [
        "width: 44px;",
        "height: 44px;",
        "line-height: 44px;",
        "border-radius: 12px;",
        "border: 1px solid var(--input-border);",
        "background: var(--card);",
        "color: var(--foreground);",
        "font-size: 1.25rem;",
      ])
        expect(block(selector + suffix)).toContain(value);
    }
    expect(block(selector + " a.leaflet-disabled")).toContain("color: var(--muted-foreground);");
  }
  expect(plan.indexOf(selectors[0]!)).toBeLessThan(plan.indexOf("@layer"));
  const focus = rule(plan, ".composer:has(:focus-visible)");
  expect(focus).toContain("outline: 2px solid var(--ring);");
  expect(focus).toContain("outline-offset: 2px;");
});

it("現在の相談行は選択面、登録プランはカードにする", () => {
  expect(rule(plan, '[data-testid="saved-row"]')).toContain("border: 1px solid var(--border-soft)");
  const current = rule(plan, '[data-testid="sidebar"] .sidebar-current:hover');
  expect(current).toContain("background: var(--accent-soft)");
  expect(current).toContain("color: var(--accent-soft-foreground)");
  expect(current).toContain("border-radius: 12px");
  expect(current).not.toMatch(/border-left|padding-left/);
  expect(rule(plan, '[data-testid="sidebar"] .sidebar-current .text-muted-foreground')).toContain(
    "color: var(--accent-soft-foreground)",
  );
});

it("指の端末でもズームのボタンを隠さず、出典の ⓘ と重ならない左下に置く", () => {
  expect(plan).not.toMatch(/leaflet-control-zoom\.leaflet-bar\s*\{\s*display:\s*none/);
  expect(plan).toContain(".plan-map .leaflet-top.leaflet-left { top: auto; bottom: 0; }");
});
