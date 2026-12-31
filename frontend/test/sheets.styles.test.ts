import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

const src = path.resolve(__dirname, "../src");
const read = (name: string) => readFileSync(path.join(src, name), "utf8");
const plan = read("styles/plan.css");
const component = (name: string) => read(`app/components/${name}.tsx`);
const block = (css: string, selector: string) => {
  const found = css.match(new RegExp(selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s*\\{([^}]+)\\}"));
  expect(found, selector).not.toBeNull();
  return found![1];
};

it("三つのCSSに旧い暗色を残さない", () => {
  for (const file of ["theme", "dark", "plan"])
    expect(read(`styles/${file}.css`)).not.toMatch(
      /#(?:1B1F1A|21261F|262B25|33392F|93BB97|ECEBE2|AEB5A8|627561|243329|29271F|403B2D)\b/i,
    );
});

it("シートとプランの題に明朝を使わない", () => {
  const rules = [...plan.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter((m) => /sheet-title-place|\.plan-title/.test(m[1]!));
  expect(rules.length).toBeGreaterThan(0);
  for (const rule of rules) expect(rule[2]).not.toMatch(/font-family:[^;]*(?:font-serif|\bserif\b|Mincho)/i);
});

it("アプリに未指定の影・ぼかし・半透明の面を残さない", () => {
  const walk = (dir: string): string[] =>
    readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
      entry.isDirectory() ? walk(path.join(dir, entry.name)) : [path.join(dir, entry.name)],
    );
  const files = walk(path.join(src, "app")).filter((f) => /\.(tsx?|css)$/.test(f));
  expect(files.length).toBeGreaterThan(10);
  for (const file of files) {
    const text = readFileSync(file, "utf8");
    expect(text, file).not.toMatch(/shadow-|backdrop-blur/);
    expect(text.replace(/bg-black\/30/g, ""), file).not.toMatch(/\bbg-[\w[\]()-]+\/\d+/);
  }
});

it("新しい相談は44pxの枠ボタン、現在行は選択面", () => {
  const rule = block(plan, '[data-testid="sidebar"] .sidebar-new:hover');
  expect(rule).toContain("background: var(--input-background)");
  expect(rule).toContain("border: 1px solid var(--input-border)");
  expect(rule).toContain("min-height: 44px");
  expect(rule).not.toContain("background: var(--primary)");
  expect(component("Sidebar")).not.toContain("bg-primary");
  expect(component("SidebarItem")).toContain("sidebar-current font-bold");
  expect(component("SidebarRows")).toContain("text-left text-base");
});

it("日付と関心は共通の選択ボタン、選択は面・罫・太字で示す", () => {
  expect(component("Calendar")).toContain('className="plan-chip min-h-11 min-w-11 p-0');
  expect(component("OnboardingScreen")).toContain('className="plan-chip px-4');
  const selected = block(plan, '.plan-chip[aria-pressed="true"]');
  for (const declaration of [
    "background: var(--accent-soft)",
    "border: 1.5px solid var(--primary)",
    "font-weight: 700",
  ])
    expect(selected).toContain(declaration);
});

it("シートの題は20px、登録プランは16pxのカード", () => {
  expect(block(plan, ".forest-sheet h2")).toContain("font-size: 1.25rem");
  const saved = block(plan, '[data-testid="saved-row"]');
  for (const declaration of [
    "border: 1px solid var(--border-soft)",
    "background: var(--card)",
    "border-radius: 16px",
    "padding: 16px",
    "margin-bottom: 10px",
  ])
    expect(saved).toContain(declaration);
});

it("認証と導入は主ボタンを各画面一つにする", () => {
  for (const name of ["LoginScreen", "RegisterScreen", "OnboardingScreen"]) {
    expect(component(name).match(/(?:^|\s)bg-primary(?=\s|"|$)/g)).toHaveLength(1);
    expect(component(name)).toMatch(/plan-chip|border border-primary/);
    expect(component(name)).not.toMatch(/rounded-lg|rounded-\[8px\]/);
  }
});

it("外部リンクは緑の下線と44pxの操作領域を持つ", () => {
  const link = block(plan, ".plan-link");
  for (const declaration of [
    "color: var(--primary)",
    "text-decoration: underline",
    "min-height: 44px",
    "font-size: 1rem",
  ])
    expect(link).toContain(declaration);
});
