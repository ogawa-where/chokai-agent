// 「森と湧水」の文字色は AA を満たし、山吹の装飾色は文字に使わない。
import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const SRC = path.resolve(__dirname, "../src");
const THEME_CSS = path.join(SRC, "styles/theme.css");

// ---- WCAG 2.x relative luminance / contrast ratio ----

function channel(v: number): number {
  const c = v / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function luminance(hex: string): number {
  const m = /^#([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) throw new Error(`hex 6桁のみ対応: ${hex}`);
  const n = parseInt(m[1]!, 16);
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

/** theme.css の :root ブロックから hex トークンを読む（.dark は対象外）。 */
function rootTokens(): Record<string, string> {
  const css = readFileSync(THEME_CSS, "utf8");
  const root = /:root\s*\{([\s\S]*?)\n\}/.exec(css);
  if (!root) throw new Error("theme.css に :root が見つからない");
  const tokens: Record<string, string> = {};
  for (const m of root[1]!.matchAll(/(--[\w-]+)\s*:\s*(#[0-9a-f]{6})\s*;/gi)) {
    tokens[m[1]!] = m[2]!;
  }
  return tokens;
}

describe("本文・見出しインクは明色面すべてで AA(4.5:1) を満たす", () => {
  const t = rootTokens();
  // text-foreground が実際に載る明色面。
  const lightSurfaces = [
    "--background",
    "--card",
    "--secondary",
    "--muted",
    "--accent",
    "--user-bubble",
    "--primary-foreground",
  ] as const;

  it.each(lightSurfaces.map((s) => [s, t[s]] as const))(
    "--foreground × %s (%s)",
    (_name, surface) => {
      expect(surface).toBeDefined();
      expect(contrast(t["--foreground"]!, surface!)).toBeGreaterThanOrEqual(4.5);
    },
  );

  it("テキストリンク色 --primary-active は canvas 上で AA を満たす", () => {
    expect(contrast(t["--primary-active"]!, t["--background"]!)).toBeGreaterThanOrEqual(
      4.5,
    );
  });

  it("無効ボタンのラベルと面は 3:1 以上", () => {
    expect(contrast(t["--muted-foreground"]!, t["--primary-disabled"]!)).toBeGreaterThanOrEqual(3);
  });

  it("現在行の文字は濃い面上で4.5:1、時間軸は地に対して3:1以上", () => {
    expect(contrast(t["--foreground"]!, t["--surface-cream-strong"]!)).toBeGreaterThanOrEqual(4.5);
    for (const surface of ["--background", "--card"])
      expect(contrast(t["--muted-soft"]!, t[surface]!)).toBeGreaterThanOrEqual(3);
    expect(t["--surface-cream-strong"]).not.toBe(t["--surface-soft"]);
  });

  const pairs = [
    ["--delete-text", "--card"],
    ["--destructive", "--background"],
    ["--destructive-foreground", "--destructive"],
    ["--accent-soft-foreground", "--accent-soft"],
    ["--muted-foreground", "--popover"],
    ["--foreground", "--input-background"],
    ["--primary", "--background"],
    ["--primary", "--card"],
    ["--muted-foreground", "--background"],
    ["--muted-foreground", "--surface-soft"],
    ["--muted-foreground", "--card"],
    ["--muted-soft", "--background"],
    // 指定 muted-soft は帯上で 4.40:1。帯には muted-foreground を使用。
    ["--muted-soft", "--card"],
    ["--primary-foreground", "--primary"],
    ["--accent-amber-text", "--background"],
  ];
  it.each(pairs)("%s × %s が AA を満たす", (fg, bg) => {
    expect(contrast(t[fg]!, t[bg]!)).toBeGreaterThanOrEqual(4.5);
  });
});

/** src 全体を走査し、装飾用山吹の文字への流用を防ぐ。 */
function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) return walk(full);
    return /\.(tsx?|jsx?|css|html)$/.test(full) ? [full] : [];
  });
}
it("装飾用 --accent-amber を文字色に使わない", () => {
  const files = walk(SRC);
  expect(files.length).toBeGreaterThan(5);
  const hits = files.filter((file) =>
    /text-accent-amber(?![-\w])|text-\[var\(--accent-amber\)\]|(?:^|[;{\s])color\s*:\s*var\(--accent-amber\)/m.test(
      readFileSync(file, "utf8"),
    ),
  );
  expect(hits).toEqual([]);
});

it("共通表示規約ユーティリティが定義されている", () => {
  const css = readFileSync(THEME_CSS, "utf8");
  for (const selector of ["input-pill", "bubble-user", "bubble-assistant", "composer"]) {
    expect(css).toMatch(new RegExp(`\\.${selector}\\s*\\{`));
  }
});
