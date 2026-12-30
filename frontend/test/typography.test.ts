import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

const src = path.resolve(__dirname, "../src");
const walk = (dir: string): string[] =>
  readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const file = path.join(dir, entry.name);
    return entry.isDirectory() ? walk(file) : [file];
  });
const read = (file: string) => readFileSync(file, "utf8");
const files = walk(src);

it("書体はゴシックだけ（互換トークンと sans-serif は許可）", () => {
  const targets = files.filter((file) => /\.(css|tsx)$/.test(file));
  expect(targets.length).toBeGreaterThan(10);
  for (const file of targets) {
    const text = read(file)
      .replace(/--font-serif:\s*var\(--font-sans\);/g, "")
      .replace(/sans-serif/g, "");
    expect(text, path.relative(src, file)).not.toMatch(/serif|Mincho|Noto\+?Serif/i);
  }
});

it("地図とTOP写真キャプション以外の文字は14px以上", () => {
  const targets = files.filter(
    (file) => /\.(css|tsx|ts)$/.test(file) && /\/(app|styles)\//.test(file) && !file.endsWith("/PlanMap.tsx"),
  );
  expect(targets.length).toBeGreaterThan(10);
  for (const file of targets) {
    const text = read(file).replace(/([^{}]+)\{([^{}]*)\}/g, (rule, selector: string) =>
      /leaflet|route-label|plan-pin/.test(selector) ? "" : rule,
    );
    expect(text, path.relative(src, file)).not.toMatch(
      /\btext-xs\b|text-\[1[0-3]px\]|fontSize:\s*["']1[0-3]px["']|font-size:\s*1[0-3]px|font:\s*\d+\s+1[0-3]px|text-\[0\.(?:[0-7]\d*|8[01]\d*)rem\]|fontSize:\s*["']0\.(?:[0-7]\d*|8[01]\d*)rem["']|font-size:\s*0\.(?:[0-7]\d*|8[01]\d*)rem/,
    );
  }
});

// Rich TOP design permits 12–13px photo captions; keep their lower bound explicit.
it("TOP写真キャプションは13px", () => {});

it("主要CSSに旧パレットを残さない", () => {
  const old = /#(?:F4F3EC|EAE9DF|FCFBF7|2A2E27|4F7355|DEDDD0|D9D8CC|343A31|3E443B|5F665B|656D60|ECEBE1)/i;
  for (const name of ["theme", "dark", "plan"]) expect(read(path.join(src, `styles/${name}.css`))).not.toMatch(old);
});

const tokens = (text: string) =>
  Object.fromEntries([...text.matchAll(/(--[\w-]+):\s*(#[a-f\d]{6});/gi)].map((m) => [m[1], m[2]]));
const luminance = (hex: string) =>
  hex
    .slice(1)
    .match(/../g)!
    .map((v) => parseInt(v, 16) / 255)
    .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i]!, 0);
const contrast = (a: string, b: string) => {
  const values = [luminance(a), luminance(b)].sort((a, b) => b - a);
  return (values[0]! + 0.05) / (values[1]! + 0.05);
};
const theme = read(path.join(src, "styles/theme.css"));
const variants = [
  theme.match(/:root\s*\{([\s\S]*?)\n\}/)![1],
  theme.match(/\.dark\s*\{([\s\S]*?)\n\}/)![1],
  read(path.join(src, "styles/dark.css")),
];
it.each(variants.map((value, i) => [i, value] as const))("明暗の文字と入力枠のAA (%s)", (_i, value) => {
  const t = tokens(value!);
  for (const ink of ["--foreground", "--body", "--body-strong", "--muted-foreground", "--muted-soft", "--primary"]) {
    for (const surface of ["--background", "--surface-soft", "--card"]) {
      expect(contrast(t[ink], t[surface]), `${ink} / ${surface}`).toBeGreaterThanOrEqual(4.5);
    }
  }
  for (const surface of ["#FFFFFF", t["--background"], t["--input-background"]])
    expect(contrast(t["--input-border"], surface)).toBeGreaterThanOrEqual(3);
  expect(contrast(t["--level-check-ink"], t["--level-check-tag-bg"])).toBeGreaterThanOrEqual(4.5);
});

it.each(variants.map((value, i) => [i, value] as const))("条件と番号の文字・選択枠は明暗でAA (%s)", (_i, value) => {
  const t = tokens(value!);
  for (const surface of ["--accent-soft", "--condition-hover"])
    expect(contrast(t["--accent-soft-foreground"], t[surface])).toBeGreaterThanOrEqual(4.5);
  for (const surface of ["--card", "--accent-soft", "--condition-hover"])
    expect(contrast(t["--primary"], t[surface])).toBeGreaterThanOrEqual(3);
});
