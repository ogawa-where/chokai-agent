// デザイントークンの機械的ガード（oc2026 test/theme.tokens.test.ts の流用）。
// 移植時に色を据え置いた事実を固定する。旧・和/緑パレットの混入も 0 件で強制する。
import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const SRC = path.resolve(__dirname, "../src");
const THEME_CSS = path.join(SRC, "styles/theme.css");
const FONTS_CSS = path.join(SRC, "styles/fonts.css");

/** 移植元（oc2026）から据え置いたトークンの値。 */
const CLAUDE_TOKENS: Record<string, string> = {
  "--background": "#faf9f5", // colors.canvas
  "--foreground": "#141413", // colors.ink
  "--primary": "#cc785c", // colors.primary（コーラル）
  "--primary-active": "#a9583e", // colors.primary-active
  "--primary-foreground": "#ffffff", // colors.on-primary
  "--muted-foreground": "#6c6a64", // colors.muted
  "--border": "#e6dfd8", // colors.hairline
  "--card": "#efe9de", // colors.surface-card
  "--surface-dark": "#181715", // colors.surface-dark
  "--destructive": "#c64545", // colors.error
};

/** 旧・和/緑パレット。frontend のどこにも残してはならない。 */
const LEGACY_PALETTE = [
  "#2f5d43", // 旧 primary（深緑）
  "#f5f3ec", // 旧 background
  "#2a2e29", // 旧 foreground
  "#fbfaf5", // 旧 card
  "#e4ead9", // 旧 secondary
  "#dbe6d3", // 旧 accent
  "#eceae1", // 旧 muted
  "#6e746a", // 旧 muted-foreground
  "#b23b3b", // 旧 destructive
  "#f7f6f0", // 旧 primary-foreground
  "#7c3f2e", // 旧マップマーカー（茶）
  "rgba(47, 93, 67", // 旧 border（深緑アルファ）
  "rgba(47,93,67",
];

/** 走査対象: src 配下の実装ファイル。生成物（画像）は対象外。 */
const SCAN_EXT = new Set([".ts", ".tsx", ".css", ".js", ".jsx", ".html"]);

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) return walk(full);
    return SCAN_EXT.has(path.extname(full)) ? [full] : [];
  });
}

describe("theme.css は移植元のトークンを据え置いている", () => {
  const css = readFileSync(THEME_CSS, "utf8");

  it.each(Object.entries(CLAUDE_TOKENS))("%s は %s である", (token, value) => {
    const re = new RegExp(`${token}\\s*:\\s*${value}\\s*;`, "i");
    expect(css).toMatch(re);
  });

  it("角丸トークンが 4/6/8/12/16px 段階を持つ", () => {
    expect(css).toMatch(/--radius-xs:\s*4px/);
    expect(css).toMatch(/--radius-sm:\s*6px/);
    expect(css).toMatch(/--radius-md:\s*8px/);
    expect(css).toMatch(/--radius-lg:\s*12px/);
    expect(css).toMatch(/--radius-xl:\s*16px/);
  });

  it("余白トークンが 4px 基底スケールを持つ", () => {
    expect(css).toMatch(/--spacing-xxs:\s*4px/);
    expect(css).toMatch(/--spacing-md:\s*16px/);
    expect(css).toMatch(/--spacing-xl:\s*32px/);
    expect(css).toMatch(/--spacing-section:\s*96px/);
  });

  it("ユーザー発話バブルの淡色トークンを持つ", () => {
    expect(css).toMatch(/--user-bubble:\s*#ece9e3/i);
  });
});

describe("fonts.css は見出しセリフ＋本文サンスを読み込む", () => {
  const fonts = readFileSync(FONTS_CSS, "utf8");
  const theme = readFileSync(THEME_CSS, "utf8");

  it("セリフ（Latin + 日本語）を読み込む", () => {
    expect(fonts).toMatch(/Cormorant\+Garamond/);
    expect(fonts).toMatch(/Noto\+Serif\+JP/);
  });

  it("サンス（Latin + 日本語）を読み込む", () => {
    expect(fonts).toMatch(/Inter/);
    expect(fonts).toMatch(/Noto\+Sans\+JP/);
  });

  it("旧・明朝（Shippori Mincho）を読み込まない", () => {
    expect(fonts).not.toMatch(/Shippori/i);
    expect(theme).not.toMatch(/Shippori/i);
  });

  it("--font-serif / --font-sans が新しい書体スタックを指す", () => {
    expect(theme).toMatch(/--font-serif:[^;]*Cormorant Garamond/);
    expect(theme).toMatch(/--font-serif:[^;]*Noto Serif JP/);
    expect(theme).toMatch(/--font-sans:[^;]*Inter/);
    expect(theme).toMatch(/--font-sans:[^;]*Noto Sans JP/);
  });
});

describe("旧・和/緑パレットが frontend に残存しない", () => {
  const files = walk(SRC);

  it("走査対象ファイルが存在する（走査の空振り防止）", () => {
    expect(files.length).toBeGreaterThan(5);
  });

  it.each(LEGACY_PALETTE)("旧配色 %s の参照が 0 件である", (hex) => {
    const hits = files.flatMap((file) => {
      const text = readFileSync(file, "utf8");
      return text.toLowerCase().includes(hex.toLowerCase())
        ? [path.relative(SRC, file)]
        : [];
    });
    expect(hits).toEqual([]);
  });
});
