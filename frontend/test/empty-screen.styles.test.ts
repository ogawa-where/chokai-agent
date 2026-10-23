import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(path.resolve(__dirname, "../src/styles/plan.css"), "utf8");
const rule = (selector: string) => css.slice(css.indexOf(`${selector} {`)).split("}")[0];

describe("空画面の行と稜線", () => {
  it("稜線は比率を保ち、左端から小さな余白で添える", () => {
    expect(rule(".empty-ridge")).toContain("width: min(240px, 100%)");
    expect(rule(".empty-ridge")).toContain("height: auto");
    expect(rule(".empty-ridge")).toContain("margin: 8px 0 12px");
    expect(rule(".empty-ridge + .empty-guidance")).toContain("margin-top: 0");
  });
  it("質問は44px以上の透明な行を罫で区切り、操作時だけ面を出す", () => {
    for (const declaration of ["width: 100%", "min-height: 44px", "border: 0", "border-radius: 0", "background: transparent", "color: var(--foreground)", "text-align: left", "font-size: 15px"]) {
      expect(rule(".starter")).toContain(declaration);
    }
    expect(rule(".starters")).toContain("border-block: 1px solid var(--border)");
    expect(rule(".starter + .starter")).toContain("border-top: 1px solid var(--border)");
    expect(css).toContain(".starter:hover,\n.starter:active { background: var(--surface-soft); }");
  });
  it("低い画面では稜線を隠し、クラスで案内文と質問を詰める", () => {
    const landscape = css.slice(css.indexOf("@media (max-height: 480px)"));
    expect(landscape).toMatch(/\[data-testid="empty-ridge"\],[^{]+\{ display: none; \}/);
    expect(landscape).toContain(".empty-greeting .empty-guidance {");
    expect(landscape).toMatch(/\.starters \{[^}]*flex-direction: row;/);
    expect(landscape).not.toContain("h1 ~ .mt-8");
  });
});
