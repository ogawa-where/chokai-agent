import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";
const css = readFileSync(path.resolve(__dirname, "../src/styles/plan.css"), "utf8");
const rule = (selector: string) => css.slice(css.indexOf(selector + " {")).split("}")[0];
it("条件チップは丸い淡い面と44pxの操作領域を持つ", () => {
  const pill = rule(".condition-pill");
  for (const declaration of [
    "min-height: 44px",
    "border-radius: 9999px",
    "border: none",
    "background: var(--accent-soft)",
    "color: var(--accent-soft-foreground)",
    "font-size: 0.9375rem",
    "max-width: 100%",
    "overflow-wrap: anywhere",
  ])
    expect(pill).toContain(declaration);
  expect(rule(".condition-pill:hover:not(:disabled)")).toContain("background: var(--condition-hover)");
  for (const selector of [".condition-pills, .plan-correction-list"]) {
    expect(rule(selector)).toContain("flex-wrap: wrap");
    expect(rule(selector)).toContain("gap: 8px");
  }
});
it("選択肢と操作は44pxの中立の枠ボタンにする", () => {
  for (const selector of [".plan-chip", ".plan-action"]) {
    const button = rule(selector);
    for (const declaration of [
      "min-height: 44px",
      "border: 1px solid var(--input-border)",
      "background: var(--input-background)",
      "border-radius: 9999px",
      "font-size: 1rem",
      "color: var(--foreground)",
    ])
      expect(button).toContain(declaration);
  }
  for (const match of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (match[1]!.includes(".plan-chip")) expect(match[2]).not.toMatch(/border-style:\s*dashed/);
  }
  expect(rule('.plan-chip[aria-pressed="true"]')).toContain("font-weight: 700");
});

it("UIの翻訳に推定の語を残さない", () => {
  const i18n = readFileSync(path.resolve(__dirname, "../src/app/lib/i18n.ts"), "utf8");
  expect(i18n).not.toMatch(/推定|estimated/i);
  expect(i18n).not.toContain("conditions.lead");
});

it("行程の行に上罫を残さず、注意とタブも丸くする", () => {
  for (const match of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (match[1]!.includes(".itinerary-row")) expect(match[2]).not.toContain("border-top");
  }
  expect(rule(".notice")).toContain("border-radius: 16px");
  expect(rule(".notice")).not.toContain("border-left");
  expect(rule('.plan-tab[aria-selected="true"]')).toContain("border-color: var(--input-border)");
  expect(rule('.plan-tab[aria-selected="true"]')).not.toContain("outline:");
  expect(rule(".plan-tabs")).toContain("border-radius: 9999px");
  expect(rule('.plan-tab[aria-selected="true"]')).toContain("box-shadow: var(--shadow-card)");
  expect(rule(".plan-chip")).toContain("padding: 8px 16px");
  expect(rule(".plan-chip:hover:not(:disabled)")).toContain("background: var(--surface-soft)");
});

it("計画89：条件の要約と一覧の行・案の切り替えは 14px 以上の文字と 44px 以上の当たり判定", () => {
  for (const [selector, declarations] of [
    [".condition-line", ["min-height: 44px", "font-size: 0.875rem", "border: none", "background: transparent"]],
    [".condition-row", ["min-height: 54px", "font-size: 1rem"]],
    [".condition-row-value", ["font-size: 0.9375rem"]],
    [".proposal-nav", ["font-size: 0.875rem"]],
    [".proposal-nav-arrow", ["min-width: 44px", "min-height: 44px", "border: none"]],
    [".plan-text-button", ["min-height: 44px", "font-size: 0.875rem", "border: none", "background: transparent"]],
  ] as const)
    for (const declaration of declarations) expect(rule(selector)).toContain(declaration);
  expect(css).not.toContain(".route-mode-row");
  expect(css).not.toContain(".conditions-heading");
});
