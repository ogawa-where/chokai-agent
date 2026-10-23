// 「紙と苔」のトークン・字体と旧 Claude 風配色の除去を固定する。
import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const SRC = path.resolve(__dirname, "../src");
const THEME_CSS = path.join(SRC, "styles/theme.css");
const FONTS_CSS = path.join(SRC, "styles/fonts.css");

/** 設計書 §3「紙と苔」の全指定値。 */
const FOREST_TOKENS: Record<string, string> = {
  "--background": "#F4F3EC",
  "--surface-soft": "#EAE9DF",
  "--secondary": "#EAE9DF",
  "--muted": "#EAE9DF",
  "--card": "#FCFBF7",
  "--popover": "#FCFBF7",
  "--surface-cream-strong": "#DEDDD0",
  "--accent": "#DEDDD0",
  "--user-bubble": "#ECEBE1",
  "--foreground": "#2A2E27",
  "--card-foreground": "#2A2E27",
  "--popover-foreground": "#2A2E27",
  "--body-strong": "#343A31",
  "--body": "#3E443B",
  "--muted-foreground": "#5F665B",
  "--muted-soft": "#656D60",
  "--primary": "#4F7355",
  "--primary-active": "#3C5A42",
  "--primary-disabled": "#CFD6CB",
  "--primary-foreground": "#F7F7F1",
  "--accent-amber": "#C99A3B",
  "--accent-amber-text": "#7F5E14",
  "--accent-teal": "#4F8F8C",
  "--destructive": "#A4482A",
  "--destructive-foreground": "#FFFFFF",
  "--success": "#4F7355",
  "--warning": "#C99A3B",
  "--border": "#D9D8CC",
  "--border-soft": "#E6E5DA",
  "--input-background": "#FCFBF7",
  "--ring": "#4F7355",
  "--surface-dark": "#1B1F1A",
  "--surface-dark-elevated": "#262B25",
  "--surface-dark-soft": "#21261F",
  "--on-dark": "#ECEBE2",
  "--on-dark-soft": "#AEB5A8",
  "--radius": "8px",
};

/** 旧 Claude 風パレットは実装に残さない。 */
const LEGACY_PALETTE = [
  "#EEF1E8", "#E1E7D9", "#3F6E46", "#22301F", "#15201A", "#243329", "#8FBF95",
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
    expect(css).toMatch(/--user-bubble:\s*#ECEBE1/i);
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
