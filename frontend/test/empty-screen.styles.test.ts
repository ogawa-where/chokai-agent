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
  it("質問は44px以上の緑の下線リンクで、罫と背景の変化を持たない", () => {
    for (const declaration of ["width: 100%", "min-height: 44px", "border: 0", "border-radius: 12px", "background: transparent", "color: var(--primary)", "text-decoration: underline", "text-underline-offset: 0.2em", "text-align: left", "font-size: 16px"]) {
      expect(rule(".starter")).toContain(declaration);
    }
    expect(rule(".starters")).not.toContain("border");
    expect(css).not.toContain(".starter + .starter");
    expect(css).toContain(".starter:hover,\n.starter:active { text-decoration-thickness: 2px; }");
  });
  it("低い画面では稜線を隠し、クラスで案内文と質問を詰める", () => {
    const landscape = css.slice(css.indexOf("@media (max-height: 480px)"));
    expect(landscape).toMatch(/\[data-testid="empty-ridge"\],[^{]+\{ display: none; \}/);
    expect(landscape).toContain(".empty-greeting .empty-guidance {");
    expect(landscape).toMatch(/\.starters \{[^}]*flex-direction: column;/);
    expect(landscape).not.toContain("h1 ~ .mt-8");
  });
});
