// 「森と湧水」のトークン・字体と旧 Claude 風配色の除去を固定する。
import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const SRC = path.resolve(__dirname, "../src");
const THEME_CSS = path.join(SRC, "styles/theme.css");
const FONTS_CSS = path.join(SRC, "styles/fonts.css");

/** 設計書 §3「森と湧水」の全指定値。 */
const FOREST_TOKENS: Record<string, string> = {
  "--background": "#EEF1E8",
  "--surface-soft": "#E1E7D9",
  "--secondary": "#E1E7D9",
  "--muted": "#E1E7D9",
  "--card": "#FFFFFF",
  "--surface-cream-strong": "#D4DCCB",
  "--accent": "#D4DCCB",
  "--user-bubble": "#E1E7D9",
  "--foreground": "#22301F",
  "--card-foreground": "#22301F",
  "--popover-foreground": "#22301F",
  "--body-strong": "#2C3B28",
  "--body": "#3B4A37",
  "--muted-foreground": "#4F5E4B",
  "--muted-soft": "#5A6957",
  "--primary": "#3F6E46",
  "--primary-active": "#2F5636",
  "--primary-disabled": "#C9D4C4",
  "--primary-foreground": "#F4F7EE",
  "--accent-amber": "#D99A2B",
  "--accent-amber-text": "#8A5E12",
  "--accent-teal": "#3F9C9A",
  "--destructive": "#A4482A",
  "--destructive-foreground": "#FFFFFF",
  "--success": "#3F6E46",
  "--warning": "#D99A2B",
  "--border": "#D4DCCB",
  "--border-soft": "#E1E7D9",
  "--input-background": "#FFFFFF",
  "--ring": "#3F6E46",
  "--surface-dark": "#15201A",
  "--surface-dark-elevated": "#1F2C23",
  "--surface-dark-soft": "#1A251E",
  "--on-dark": "#EEF1E8",
  "--on-dark-soft": "#A7B3A2",
  "--radius": "8px",
};

/** 旧 Claude 風パレットは実装に残さない。 */
const LEGACY_PALETTE = [
  "#1f5fbf",
  "#3d3d3a",
  "#141413",
  "rgba(250, 249, 245",
  "rgba(250,249,245",
  "#faf9f5",
  "#f5f0e8",
  "#efe9de",
  "#e8e0d2",
  "#cc785c",
  "#a9583e",
  "#e6dfd8",
  "#ece9e3",
  "rgba(204, 120, 92",
  "rgba(204,120,92",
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

describe("theme.css は設計書 §3 の値を持つ", () => {
  const css = readFileSync(THEME_CSS, "utf8");

  it.each(Object.entries(FOREST_TOKENS))("%s は %s である", (token, value) => {
    const re = new RegExp(`${token}\\s*:\\s*${value}\\s*;`, "i");
    expect(/:root\s*\{([\s\S]*?)\n\}/.exec(css)![1]).toMatch(re);
  });

  it("角丸トークンが 4/6/8/12/16px 段階を持つ", () => {
    expect(css).toMatch(/--radius-sm:\s*4px\s*;/);
    expect(css).toMatch(/--radius-md:\s*6px\s*;/);
    expect(css).toMatch(/--radius-lg:\s*8px\s*;/);
    expect(css).toMatch(/--radius-xl:\s*12px\s*;/);
    expect(css).toMatch(/--radius-2xl:\s*16px\s*;/);
  });

  it("余白トークンが 4px 基底スケールを持つ", () => {
    expect(css).toMatch(/--spacing-xxs:\s*4px/);
    expect(css).toMatch(/--spacing-md:\s*16px/);
    expect(css).toMatch(/--spacing-xl:\s*32px/);
    expect(css).toMatch(/--spacing-section:\s*96px/);
  });

  it("ユーザー発話バブルの淡色トークンを持つ", () => {
    expect(css).toMatch(/--user-bubble:\s*#E1E7D9/i);
  });
});

describe("fonts.css は見出しセリフ＋本文サンスを読み込む", () => {
  const fonts = readFileSync(FONTS_CSS, "utf8");
  const theme = readFileSync(THEME_CSS, "utf8");

  it("指定した字体とウェイトだけを読み込む", () => {
    expect(fonts).toMatch(/family=BIZ\+UDPGothic:wght@400;700/);
    expect(fonts).toMatch(/family=Noto\+Serif\+JP:wght@500;600/);
    expect(fonts).not.toMatch(/Cormorant|Inter|Noto\+Sans\+JP/);
  });

  it("本文と見出しが指定のスタックを指す", () => {
    expect(theme).toMatch(/--font-sans:\s*"BIZ UDPGothic"/);
    expect(theme).toMatch(
      /--font-serif:\s*"Noto Serif JP", "Hiragino Mincho ProN", serif/,
    );
  });
});

describe("旧 Claude 風パレットが frontend に残存しない", () => {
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
