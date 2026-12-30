// 「やわらかい対話」のトークン・字体と旧 Claude 風配色の除去を固定する。
import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const SRC = path.resolve(__dirname, "../src");
const THEME_CSS = path.join(SRC, "styles/theme.css");
const FONTS_CSS = path.join(SRC, "../index.html");

/** 「やわらかい対話」の全指定値。 */
const FOREST_TOKENS: Record<string, string> = {
  "--background": "#FAF9F6",
  "--surface-soft": "#F2F0EB",
  "--secondary": "#F2F0EB",
  "--muted": "#F2F0EB",
  "--card": "#FFFFFF",
  "--popover": "#FFFFFF",
  "--surface-cream-strong": "#E9EEE6",
  "--accent": "#E9EEE6",
  "--user-bubble": "#EDF2EA",
  "--foreground": "#2E2C29",
  "--card-foreground": "#2E2C29",
  "--popover-foreground": "#2E2C29",
  "--body-strong": "#3A3834",
  "--body": "#3A3834",
  "--muted-foreground": "#66625B",
  "--muted-soft": "#66625B",
  "--primary": "#3E7656",
  "--primary-active": "#33664A",
  "--primary-disabled": "#ECEAE5",
  "--primary-foreground": "#FFFFFF",
  "--accent-amber": "#B07A2E",
  "--accent-amber-text": "#8E5A1C",
  "--accent-teal": "#4F8F8C",
  "--destructive": "#A4482A",
  "--destructive-foreground": "#FFFFFF",
  "--success": "#3E7656",
  "--warning": "#B07A2E",
  "--border": "#E3DFD7",
  "--border-soft": "#ECE9E3",
  "--input-background": "#FFFFFF",
  "--ring": "#3E7656",
  "--surface-dark": "#2E2C29",
  "--surface-dark-elevated": "#3A3834",
  "--surface-dark-soft": "#363430",
  "--on-dark": "#ECE8E1",
  "--on-dark-soft": "#B2ACA2",
  "--radius": "16px",
};

/** 旧 Claude 風パレットは実装に残さない。 */
const LEGACY_PALETTE = [
  "#EEF1E8",
  "#E1E7D9",
  "#3F6E46",
  "#22301F",
  "#15201A",
  "#243329",
  "#8FBF95",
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

describe("theme.css は計画21 の値を持つ", () => {
  const css = readFileSync(THEME_CSS, "utf8");

  it.each(Object.entries(FOREST_TOKENS))("%s は %s である", (token, value) => {
    const re = new RegExp(`${token}\\s*:\\s*${value}\\s*;`, "i");
    expect(/:root\s*\{([\s\S]*?)\n\}/.exec(css)![1]).toMatch(re);
  });

  it("角丸トークンが 8/12/16/20/24px 段階を持つ", () => {
    expect(css).toMatch(/--radius-sm:\s*8px\s*;/);
    expect(css).toMatch(/--radius-md:\s*12px\s*;/);
    expect(css).toMatch(/--radius-lg:\s*12px\s*;/);
    expect(css).toMatch(/--radius-xl:\s*16px\s*;/);
    expect(css).toMatch(/--radius-2xl:\s*20px\s*;/);
  });

  it("余白トークンが 4px 基底スケールを持つ", () => {
    expect(css).toMatch(/--spacing-xxs:\s*4px/);
    expect(css).toMatch(/--spacing-md:\s*16px/);
    expect(css).toMatch(/--spacing-xl:\s*32px/);
    expect(css).toMatch(/--spacing-section:\s*96px/);
  });

  it("ユーザー発話バブルの淡色トークンを持つ", () => {
    expect(css).toMatch(/--user-bubble:\s*#EDF2EA/i);
  });
});

describe("index.html の link は丸いゴシックのみを読み込む", () => {
  const fonts = readFileSync(FONTS_CSS, "utf8");
  const theme = readFileSync(THEME_CSS, "utf8");

  it("指定した字体とウェイトだけを読み込む", () => {
    expect(fonts).toMatch(/family=Zen\+Maru\+Gothic:wght@400;500;700/);
    expect(fonts).not.toMatch(/Noto\+Serif|Mincho/);
    expect(fonts).not.toMatch(/Cormorant|Inter|Noto\+Sans\+JP/);
  });

  it("本文と見出しが指定のスタックを指す", () => {
    expect(theme).toMatch(/--font-sans:\s*"Zen Maru Gothic"/);
    expect(theme).toMatch(/--font-serif:\s*var\(--font-sans\)/);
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
      return text.toLowerCase().includes(hex.toLowerCase()) ? [path.relative(SRC, file)] : [];
    });
    expect(hits).toEqual([]);
  });
});

describe("道標の角丸・フォーカス・字組", () => {
  const theme = readFileSync(THEME_CSS, "utf8");
  const plan = readFileSync(path.join(SRC, "styles/plan.css"), "utf8");
  const block = (css: string, selector: string) => css.slice(css.indexOf(selector + " {")).split("}")[0];

  it("共通フォーカスと composer の外周に不透明な線を出す", () => {
    expect(plan).toMatch(
      /:focus-visible,\s*\.composer:has\(:focus-visible\)\s*\{\s*outline: 2px solid var\(--ring\);\s*outline-offset: 2px;/,
    );
    expect(plan).toContain(".composer-input:focus-visible { outline: none; }");
    expect(plan).toMatch(/\.composer:focus-within\s*\{[^}]*outline: 2px solid var\(--ring\)/);
    expect(plan).not.toContain(".input-pill:focus {");
    expect(plan).not.toContain(".bg-primary:focus-visible");
    const implementation = walk(SRC)
      .map((file) => readFileSync(file, "utf8"))
      .join("\n");
    expect(implementation).not.toMatch(/outline-ring\/50|\bfocus(?:-visible)?:ring-|\bfocus(?:-visible)?:shadow-/);
    expect(plan).toContain("outline: 2px solid var(--ring)");
  });

  it("角丸は注意16px、地図16px、選択肢は丸くする", () => {
    for (const selector of [".notice", ".remove-box", ".tozan-box"]) {
      expect(block(plan, selector)).toContain("border-radius: 16px;");
    }
    for (const selector of [".plan-map", ".map-placeholder"]) {
      expect(block(plan, selector)).toContain("border-radius: 16px;");
    }
    for (const selector of [".input-pill"]) {
      expect(block(theme, selector)).toContain("border-radius: 12px;");
    }
    expect(block(plan, ".plan-chip")).toContain("border-radius: 9999px;");
    for (const file of ["InlineAnswer.tsx", "QuestionCard.tsx"]) {
      expect(readFileSync(path.join(SRC, "app/components", file), "utf8")).toContain("forest-answer py-3");
    }
    expect(block(theme, ".bubble-user")).toContain("border-radius: 20px");
    expect(block(theme, ".composer")).toContain("border-radius: var(--radius-composer)");
    expect(block(theme, ".composer-button")).toContain("border-radius: 9999px");
  });

  it("見出しの約物、本文の字間と段落、時刻の桁を揃える", () => {
    expect(theme).toMatch(/h1,\s*h2,\s*h3,\s*h4\s*\{[^}]*letter-spacing: 0;[^}]*font-feature-settings: "palt";/);
    expect(block(theme, "body")).toContain("letter-spacing: 0.04em;");
    expect(block(theme, "body")).toContain('font-feature-settings: "palt";');
    expect(plan).toMatch(/@layer base \{\s*p \{ line-height: 1\.75; \}/);
    expect(plan).toContain(".forest-sheet h2.sheet-title-place { font-family: var(--font-sans); }");
    expect(plan).toMatch(/\.route-label,[\s\S]*font-variant-numeric: tabular-nums;/);
    expect(plan).toMatch(/\.plan-section-label,\s*\.plan-fold-section > summary,[^}]*font-family: var\(--font-sans\)/);
  });
});
