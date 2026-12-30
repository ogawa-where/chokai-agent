import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

const src = path.resolve(__dirname, "../src");
const read = (name: string) => readFileSync(path.join(src, name), "utf8");
const theme = read("styles/theme.css");
const root = /:root\s*\{([\s\S]*?)\n\}/.exec(theme)![1]!;
const dark = /\.dark\s*\{([\s\S]*?)\n\}/.exec(theme)![1];
const osDark = /:root\s*\{([\s\S]*?)\n {2}\}/.exec(read("styles/dark.css"))![1];
const tokens = (css: string) =>
  Object.fromEntries([...css.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2]!.trim()]));
const luminance = (hex: string) =>
  hex
    .slice(1)
    .match(/../g)!
    .map((v) => parseInt(v, 16) / 255)
    .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i]!, 0);
const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((a, b) => b - a);
  return (hi! + 0.05) / (lo! + 0.05);
};

it.each([root, dark, osDark].map((css, i) => [i, css] as const))("新しい面の文字と入力枠の対比 (%s)", (_i, css) => {
  const t = tokens(css!);
  for (const [ink, surface] of [
    ["--accent-soft-foreground", "--accent-soft"],
    ["--muted-foreground", "--user-bubble"],
    ["--muted-soft", "--user-bubble"],
    ["--muted-soft", "--surface-soft"],
    ["--muted-foreground", "--primary-disabled"],
  ])
    expect(contrast(t[ink!], t[surface!]), `${ink} / ${surface}`).toBeGreaterThanOrEqual(4.5);
  expect(contrast(t["--input-border"], t["--background"])).toBeGreaterThanOrEqual(3);
});

it("Zen Maru Gothic の3ウェイトをswapで読み込み、本文と操作の既定は500", () => {
  expect(readFileSync(path.join(__dirname, "../index.html"), "utf8")).toContain(
    "family=Zen+Maru+Gothic:wght@400;500;700&display=swap",
  );
  expect(tokens(root)["--font-sans"]).toBe(
    '"Zen Maru Gothic", "Hiragino Maru Gothic ProN", "Hiragino Sans", "Noto Sans JP", sans-serif',
  );
  expect(tokens(root)["--font-weight-normal"]).toBe("500");
  expect(tokens(root)["--font-weight-medium"]).toBe("700");
  for (const selector of ["body", "button", "input"]) {
    expect(new RegExp(`\n  ${selector} \\{([^}]+)`).exec(theme)![1]).toContain(
      "font-weight: var(--font-weight-normal)",
    );
  }
  const walk = (dir: string): string[] =>
    readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
      entry.isDirectory() ? walk(path.join(dir, entry.name)) : [path.join(dir, entry.name)],
    );
  for (const file of walk(src).filter((file) => /\.(css|tsx?|jsx?|html)$/.test(file))) {
    expect(readFileSync(file, "utf8"), path.relative(src, file)).not.toMatch(/BIZ(?:\+|\s)*UDPGothic/i);
  }
});

it("用途別角丸とTailwindの段階を固定する", () => {
  const t = tokens(root);
  for (const [key, value] of Object.entries({ chip: 9999, control: 12, card: 16, panel: 20, sheet: 24, composer: 26 }))
    expect(t[`--radius-${key}`]).toBe(`${value}px`);
  const scale = tokens(/@theme inline \{([\s\S]*?)\n\}/.exec(theme)![1]!);
  for (const [key, value] of Object.entries({ xs: 8, sm: 8, md: 12, lg: 12, xl: 16, "2xl": 20, "3xl": 24 }))
    expect(scale[`--radius-${key}`]).toBe(`${value}px`);
  for (const css of [theme, read("styles/plan.css")])
    expect(css.replace(/\.(?:composer-stop|plan-map-attribution-text)\s*\{[^}]*\}/g, "")).not.toMatch(
      /border-radius:\s*[0-6](?:px)?\s*;|rounded-sm\b|rounded-\[[2-6]px\]/,
    );
});

it("影は指定の2種類を用意し、暗では消す", () => {
  expect(tokens(root)["--shadow-composer"]).toBe("0 1px 2px rgb(46 44 41 / .04), 0 4px 16px rgb(46 44 41 / .06)");
  expect(tokens(root)["--shadow-card"]).toBe("0 1px 3px rgb(46 44 41 / .06)");
  for (const css of [dark, osDark])
    for (const token of ["--shadow-composer", "--shadow-card"]) expect(tokens(css!)[token]).toBe("none");
  expect(theme).toContain("--color-accent-soft: var(--accent-soft)");
  expect(theme).toContain("--color-accent-soft-foreground: var(--accent-soft-foreground)");
});

it("停止の印だけは指定の12px角と3pxの角丸にする", () => {
  expect(theme).toMatch(/\.composer-stop\s*\{\s*width: 12px;\s*height: 12px;\s*border-radius: 3px;/);
});
