// ダークテーマ（styles/dark.css）の字の読みやすさ。暗い地の上の字が AA(4.5:1) を満たすこと。
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const SRC = path.resolve(__dirname, "../src");
const DARK_CSS = path.join(SRC, "styles/dark.css");
const INDEX_CSS = path.join(SRC, "styles/index.css");

function channel(v: number): number {
  const c = v / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function luminance(hex: string): number {
  const n = parseInt(/^#([0-9a-f]{6})$/i.exec(hex.trim())![1], 16);
  return (
    0.2126 * channel((n >> 16) & 0xff) +
    0.7152 * channel((n >> 8) & 0xff) +
    0.0722 * channel(n & 0xff)
  );
}

function contrast(a: string, b: string): number {
  const [la, lb] = [luminance(a), luminance(b)];
  const [hi, lo] = la > lb ? [la, lb] : [lb, la];
  return (hi + 0.05) / (lo + 0.05);
}

function darkTokens(source = DARK_CSS): Record<string, string> {
  const css = readFileSync(source, "utf8");
  const block =
    source === DARK_CSS
      ? /prefers-color-scheme:\s*dark\)\s*\{\s*:root\s*\{([\s\S]*?)\n {2}\}/.exec(css)
      : /\.dark\s*\{([\s\S]*?)\n\}/.exec(css);
  if (!block) throw new Error("dark.css に :root が見つからない");
  const out: Record<string, string> = {};
  for (const m of block[1].matchAll(/(--[\w-]+)\s*:\s*(#[0-9a-f]{6})\s*;/gi))
    out[m[1]] = m[2];
  return out;
}

describe.each([DARK_CSS, path.join(SRC, "styles/theme.css")])("森の夜 %s", (source) => {
  const t = darkTokens(source);

  it("index.css が plan.css の後に読み込む（トークンを上書きできる順）", () => {
    const css = readFileSync(INDEX_CSS, "utf8");
    expect(css.indexOf('"./dark.css"')).toBeGreaterThan(css.indexOf('"./plan.css"'));
  });

  const pairs: [string, string][] = [
    ["--primary", "--background"],
    ["--primary", "--card"],
    ["--primary-foreground", "--primary"],
    ["--accent-amber-text", "--background"],
    ["--foreground", "--background"],
    ["--foreground", "--card"],
    ["--foreground", "--surface-soft"],
    ["--foreground", "--user-bubble"],
    ["--foreground", "--surface-cream-strong"],
    ["--body", "--card"],
    ["--body-strong", "--background"],
    ["--muted-foreground", "--background"],
    ["--muted-foreground", "--card"],
    ["--muted-foreground", "--surface-soft"],
    ["--on-dark", "--surface-dark"],
    ["--level-stop-ink", "--level-stop-tag-bg"],
    ["--level-caution-ink", "--level-caution-tag-bg"],
    ["--level-check-ink", "--level-check-tag-bg"],
    ["--foreground", "--level-stop-bg"],
    ["--foreground", "--level-caution-bg"],
    ["--destructive", "--background"],
  ];

  it.each(pairs)("%s × %s が 4.5:1 以上", (fg, bg) => {
    expect(t[fg]).toBeDefined();
    expect(t[bg]).toBeDefined();
    expect(contrast(t[fg], t[bg])).toBeGreaterThanOrEqual(4.5);
  });

  it("濃色のボタン（surface-dark）は暗い地の上で地と区別できる", () => {
    expect(contrast(t["--surface-dark"], t["--background"])).toBeGreaterThanOrEqual(3);
  });
});
