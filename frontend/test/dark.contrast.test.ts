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
  const n = parseInt(/^#([0-9a-f]{6})$/i.exec(hex.trim())![1]!, 16);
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
  for (const m of block[1]!.matchAll(/(--[\w-]+)\s*:\s*(#[0-9a-f]{6}|var\(--[\w-]+\))\s*;/gi))
    out[m[1]!] = m[2]!;
  // 参照先の色も解決し、部品用トークンのコントラストを検証する。
  for (const key of Object.keys(out)) {
    const ref = /^var\((--[\w-]+)\)$/.exec(out[key]!);
    if (ref) out[key] = out[ref[1]!]!;
  }
  return out;
}

describe.each([DARK_CSS, path.join(SRC, "styles/theme.css")])("暗い配色 %s", (source) => {
  const t = darkTokens(source);

  it("index.css が plan.css の後に読み込む（トークンを上書きできる順）", () => {
    const css = readFileSync(INDEX_CSS, "utf8");
    expect(css.indexOf('"./dark.css"')).toBeGreaterThan(css.indexOf('"./plan.css"'));
  });

  it("現在行の文字は濃い面上で4.5:1、時間軸は地に対して3:1以上", () => {
    expect(contrast(t["--foreground"]!, t["--surface-cream-strong"]!)).toBeGreaterThanOrEqual(4.5);
    for (const surface of ["--background", "--card"])
      expect(contrast(t["--muted-soft"]!, t[surface]!)).toBeGreaterThanOrEqual(3);
    expect(t["--surface-cream-strong"]).not.toBe(t["--surface-soft"]);
  });

  const pairs: [string, string][] = [
    ["--delete-text", "--card"],
    ["--primary-active", "--surface-cream-strong"],
    ["--primary", "--background"],
    ["--primary", "--card"],
    ["--primary-foreground", "--primary"],
    ["--accent-amber-text", "--background"],
    ["--foreground", "--background"],
    ["--foreground", "--card"],
    ["--accent-soft-foreground", "--accent-soft"],
    ["--muted-foreground", "--popover"],
    ["--foreground", "--input-background"],
    ["--foreground", "--surface-soft"],
    ["--foreground", "--user-bubble"],
    ["--foreground", "--surface-cream-strong"],
    ["--body", "--card"],
    ["--body-strong", "--background"],
    ["--muted-foreground", "--background"],
    ["--muted-soft", "--background"],
    ["--muted-soft", "--card"],
    ["--muted-foreground", "--card"],
    ["--muted-foreground", "--surface-soft"],
    ["--on-dark", "--surface-dark"],
    ["--level-stop-ink", "--level-stop-tag-bg"],
    ["--level-caution-ink", "--level-caution-tag-bg"],
    ["--level-check-ink", "--level-check-tag-bg"],
    ["--foreground", "--level-stop-bg"],
    ["--foreground", "--level-caution-bg"],
    ["--destructive", "--background"],
    ["--destructive-foreground", "--destructive"],
  ];

  it.each(pairs)("%s × %s が 4.5:1 以上", (fg, bg) => {
    expect(t[fg]).toBeDefined();
    expect(t[bg]).toBeDefined();
    expect(contrast(t[fg]!, t[bg]!)).toBeGreaterThanOrEqual(4.5);
  });

  it("無効な主ボタンの文字が 4.5:1 以上", () => {
    expect(contrast(t["--primary-disabled-foreground"]!, t["--primary-disabled"]!)).toBeGreaterThanOrEqual(4.5);
  });

  it("主色は補助文字と区別でき、輪郭は背景に対して 3:1 以上", () => {
    expect(t["--primary"]).toBe("#9CCBA8");
    expect(t["--primary-active"]).toBe("#B2D8BC");
    expect(t["--primary-foreground"]).toBe("#1D2620");
    expect(t["--muted-foreground"]).toBe("#B2ACA2");
    expect(t["--ring"]).toBe(t["--primary"]);
    expect(t["--success"]).toBe(t["--primary"]);
    expect(t["--border"]).toBe("#3A3936");
    // 飾りの罫と操作の輪郭を分け、フォーカスは ring で検証。
    expect(contrast(t["--ring"]!, t["--background"]!)).toBeGreaterThanOrEqual(3);
  });

  it("入力と枠ボタンの輪郭は各面に対して3:1以上", () => {
    for (const surface of ["--background", "--surface-soft", "--card", "--input-background"])
      expect(contrast(t["--input-border"]!, t[surface]!)).toBeGreaterThanOrEqual(3);
  });

  it("濃色のボタン（surface-dark）は暗い地の上で地と区別できる", () => {
    expect(contrast(t["--surface-dark"]!, t["--background"]!)).toBeGreaterThanOrEqual(3);
  });
});

// 地図の面のトークンも含め、手動テーマと OS テーマの値を揃える。
it("ダークテーマのトークンが両ファイルで一致する", () => {
  const tokens = (source: string, pattern: RegExp) => {
    const block = pattern.exec(readFileSync(source, "utf8"))![1]!;
    return Object.fromEntries([...block.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map(m => [m[1], m[2]!.trim()]));
  };
  const os = tokens(DARK_CSS, /:root\s*\{([\s\S]*?)\n {2}\}/);
  const manual = tokens(path.join(SRC, "styles/theme.css"), /\.dark\s*\{([\s\S]*?)\n\}/);
  expect(os).toEqual(manual);
  expect(os["--route-label-overlay"]).toBe("var(--card)");
  expect(os["--notice-check-overlay"]).toBe("var(--card)");
});
