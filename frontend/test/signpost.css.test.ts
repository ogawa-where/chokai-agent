import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

const read = (name: string) => readFileSync(path.resolve(__dirname, "../src", name), "utf8");
const plan = read("styles/plan.css");
const rule = (css: string, selector: string) => {
  const start = css.indexOf(selector + " {");
  expect(start, selector).toBeGreaterThanOrEqual(0);
  return css.slice(start + selector.length + 2, css.indexOf("}", start));
};

it("3pxの帯は注意行だけに残す", () => {
  const stripes = [...plan.matchAll(/([^{}]+)\{[^{}]*border-left:\s*3px[^{}]*\}/g)];
  expect(stripes.map(m => m[1].replace(/\/\*[\s\S]*?\*\//g, "").trim())).toEqual([".notice"]);
  expect(plan).not.toContain('data-slot="lunch"');
  expect(rule(plan, ".itinerary-row[data-slot]:not(.slot-card)")).toContain("padding-left: 15px");
});

it("時間軸は全高の1px線と8px目盛りで、内側16pxに収まる", () => {
  const axis = rule(plan, ".itinerary-timeline::before");
  for (const value of ['content: ""', "top: 0", "bottom: 0", "left: 0", "width: 1px", "background: var(--muted-soft)"])
    expect(axis).toContain(value);
  const tick = rule(plan, ".itinerary-timeline .slot-heading::before");
  for (const value of ["left: -16px", "top: 50%", "width: 8px", "height: 1px", "background: var(--muted-soft)"])
    expect(tick).toContain(value);
  expect(rule(plan, ".itinerary-timeline")).toContain("padding-left: 16px");
  expect(rule(plan, ".itinerary-timeline")).toContain("min-width: 0");
  expect(read("app/components/PlanItinerary.tsx")).toMatch(/data-testid="plan-slots"\s+className="itinerary-timeline/);
});

it("枠番号は28px幅の明朝数字で、地図のピンは塗り丸を保つ", () => {
  const number = rule(plan, ".slot-no");
  for (const value of ["width: 28px", "font-family: var(--font-serif)", "font-size: 18px", "font-variant-numeric: tabular-nums", "color: var(--foreground)"])
    expect(number).toContain(value);
  expect(number).not.toMatch(/background|border/);
  expect(rule(plan, ".slot-no.is-muted")).toContain("color: var(--muted-foreground)");
  expect(rule(plan, ".plan-pin span")).toContain("border-radius: 9999px");
  expect(rule(plan, ".plan-pin span")).toContain("background: var(--primary)");
});

it("要約と保存済み行は共通の1px罫、現在行は濃い面と8px角丸", () => {
  expect(rule(plan, ".summary-card")).toContain("border: 1px solid var(--border)");
  expect(rule(plan, ".summary-card")).toContain("border-radius: 4px");
  expect(plan).not.toMatch(/\[data-testid="saved-row"\]\s*\{/);
  const current = rule(plan, '[data-testid="sidebar"] .sidebar-current:hover');
  expect(current).toContain("background: var(--surface-cream-strong)");
  expect(current).toContain("color: var(--foreground)");
  expect(current).toContain("border-radius: 8px");
  expect(current).not.toMatch(/border-left|padding-left/);
  expect(rule(plan, '[data-testid="sidebar"] .sidebar-current .text-muted-foreground')).toContain("color: var(--foreground)");
});

it("明暗とも確認の札は透明な地と1px罫", () => {
  for (const badge of [
    rule(plan, ".level-check"),
    rule(read("styles/dark.css"), ".level-check"),
    rule(read("styles/theme.css"), ".dark .level-check"),
  ]) {
    expect(badge).toContain("background: transparent");
    expect(badge).toContain("border: 1px solid var(--border)");
    expect(badge).toContain("border-radius: 2px");
    expect(badge).toContain("color: var(--muted-foreground)");
  }
});

it("明暗とも自由時間の注記は箱なしの小さな補助文字と細い下線", () => {
  for (const note of [
    rule(plan, ".free-note"),
    rule(read("styles/dark.css"), ".free-note"),
    rule(read("styles/theme.css"), ".dark .free-note"),
  ]) {
    for (const value of [
      "background: transparent", "border: none", "padding: 0;", "font-size: 11px",
      "color: var(--muted-foreground)", "text-decoration: underline",
      "text-decoration-thickness: 1px", "text-decoration-color: var(--border)",
      "text-underline-offset: 3px",
    ]) expect(note).toContain(value);
    expect(note).not.toContain("border-radius");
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

it("要約番号は明朝の等幅数字で、丸・面・枠を付けない", () => {
  const number = rule(plan, ".summary-no");
  for (const value of ["font-family: var(--font-serif)", "font-variant-numeric: tabular-nums", "color: var(--foreground)", "min-width: 1em", "display: inline-block", "margin-right: 4px"])
    expect(number).toContain(value);
  expect(number).not.toMatch(/background|border|radius/);
});


it("ズームは枠なしの縦並びと44px・四隅8pxのボタンにする", () => {
  const selectors = [".plan-map .leaflet-touch .leaflet-bar", ".plan-map .leaflet-control-zoom.leaflet-bar"];
  const block = (selector: string) => {
    const start = plan.indexOf(selector);
    expect(start).toBeGreaterThanOrEqual(0);
    return plan.slice(plan.indexOf("{", start) + 1, plan.indexOf("}", start));
  };
  for (const selector of selectors) {
    for (const value of ["border: none;", "background: none;", "padding: 0;", "overflow: visible;", "box-shadow: none;", "display: flex;", "flex-direction: column;", "gap: 4px;"])
      expect(block(selector)).toContain(value);
    for (const suffix of [" a,", " a:first-child,", " a:last-child"]) {
      for (const value of ["width: 44px;", "height: 44px;", "line-height: 44px;", "border-radius: 8px;", "border: 1px solid var(--border);", "background: var(--card);", "color: var(--foreground);", "font-size: 20px;"])
        expect(block(selector + suffix)).toContain(value);
    }
    expect(block(selector + " a.leaflet-disabled")).toContain("color: var(--muted-foreground);");
  }
  expect(plan.indexOf(selectors[0])).toBeLessThan(plan.indexOf("@layer"));
  const focus = rule(plan, ".composer:has(:focus-visible)");
  expect(focus).toContain("outline: 2px solid var(--foreground);");
  expect(focus).toContain("outline-offset: 2px;");
});
