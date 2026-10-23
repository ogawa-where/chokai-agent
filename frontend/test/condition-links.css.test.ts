import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";
const css = readFileSync(path.resolve(__dirname, "../src/styles/plan.css"), "utf8");
const rule = (selector: string) => css.slice(css.indexOf(selector + " {")).split("}")[0];
it("条件リンクは下線と44pxの操作領域を持つ", () => {
  const link = rule(".condition-link");
  for (const declaration of ["min-height: 44px", "text-decoration: underline", "text-underline-offset: 0.2em", "text-decoration-thickness: 1px", "font-size: 16px", "max-width: 100%", "overflow-wrap: anywhere"])
    expect(link).toContain(declaration);
  expect(rule(".condition-link:hover")).toContain("text-decoration-thickness: 2px");
  expect(rule(".conditions-paragraph")).toContain("line-height: 1.9");
});
it("選択肢と操作は44pxの中立の枠ボタンにする", () => {
  for (const selector of [".plan-chip", ".plan-action"]) {
    const button = rule(selector);
    for (const declaration of ["min-height: 44px", "border: 1px solid var(--input-border)", "background: var(--input-background)", "border-radius: 12px", "font-size: 16px", "color: var(--foreground)"])
      expect(button).toContain(declaration);
  }
  for (const match of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (match[1].includes(".plan-chip")) expect(match[2]).not.toMatch(/border-style:\s*dashed/);
  }
  expect(rule('.plan-chip[aria-pressed="true"]')).toContain("font-weight: 700");
});
