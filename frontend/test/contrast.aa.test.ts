// コーラル文字のコントラスト回帰ガード（oc2026 test/contrast.aa.test.ts の流用）。
// 本テストは
//   (1) トークン組（本文インク×明色面、リンク色×canvas）が AA(4.5:1) を満たすこと
//   (2) 画面コンポーネントに文字色としての `text-primary`（≈3.11:1）が残らないこと
// を機械的に固定する。コーラルは主要アクションの「面」にだけ使う。
import { readFileSync } from "node:fs";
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
  const n = parseInt(m[1], 16);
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
  for (const m of root[1].matchAll(/(--[\w-]+)\s*:\s*(#[0-9a-f]{6})\s*;/gi)) {
    tokens[m[1]] = m[2];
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
      expect(contrast(t["--foreground"], surface)).toBeGreaterThanOrEqual(4.5);
    },
  );

  it("テキストリンク色 --primary-active は canvas 上で AA を満たす", () => {
    expect(contrast(t["--primary-active"], t["--background"])).toBeGreaterThanOrEqual(
      4.5,
    );
  });

  it("回帰の記録: コーラル --primary は canvas 上で AA を満たさない（＝文字色に使えない）", () => {
    expect(contrast(t["--primary"], t["--background"])).toBeLessThan(4.5);
  });
});

describe("画面コンポーネントに文字色のコーラルが残らない", () => {
  const SURVIVING = [
    "app/App.tsx",
    "app/components/ChatScreen.tsx",
    "app/components/ToolTrace.tsx",
    "app/components/Citations.tsx",
    "app/components/Md.tsx",
  ];

  // 裸の text-primary（コーラル文字）のみ禁止。text-primary-foreground（コーラル面上の
  // 白文字）と text-primary-active（AA 合格の濃コーラルリンク）は許容。
  const BARE_TEXT_PRIMARY = /text-primary(?![-\w])/;

  it.each(SURVIVING)("%s に裸の text-primary が 0 件", (rel) => {
    const text = readFileSync(path.join(SRC, rel), "utf8");
    const hits = text
      .split("\n")
      .flatMap((line, i) => (BARE_TEXT_PRIMARY.test(line) ? [`${rel}:${i + 1}`] : []));
    expect(hits).toEqual([]);
  });

  it("共通表示規約ユーティリティが定義されている", () => {
    const css = readFileSync(THEME_CSS, "utf8");
    for (const cls of [".input-pill", ".bubble-user", ".bubble-assistant", ".composer"]) {
      expect(css).toContain(cls);
    }
  });
});
