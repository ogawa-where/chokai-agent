import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";
const src = path.resolve(__dirname, "../src");
const theme = readFileSync(path.join(src, "styles/theme.css"), "utf8");
const plan = readFileSync(path.join(src, "styles/plan.css"), "utf8");
const rule = (css: string, selector: string) => css.slice(css.indexOf(`${selector} {`)).split("}")[0];
it("問答の印は読み上げない固定列で、利用者の行に面・角丸・最大幅を持たない", () => {
  for (const [selector, mark] of [[".bubble-user", "Q"], [".bubble-assistant", "A"]]) {
    const before = rule(theme, `${selector}::before`);
    expect(before).toContain(`content: "${mark}" / ""`);
    for (const declaration of ["width: 1.5em", "font-weight: 700", "font-size: 16px", "color: var(--muted-foreground)"]) expect(before).toContain(declaration);
  }
  expect(rule(theme, ".bubble-user")).not.toMatch(/background|border-radius|max-width|flex-end/);
  expect(rule(plan, '[data-testid="chat-message-user"]')).toContain("border-top: 1px solid var(--border)");
});
it("入力と主ボタンは6pxの角と44px以上の操作領域を保つ", () => {
  for (const declaration of ["border: 1px solid var(--input-border)", "border-radius: 6px", "box-shadow: none"]) expect(rule(theme, ".composer")).toContain(declaration);
  for (const declaration of ["min-height: 44px", "padding: 0 16px", "font-size: 16px", "font-weight: 700", "border-radius: 6px"]) expect(rule(theme, ".composer-button")).toContain(declaration);
});
it("思考中の木は常にsmで、点滅と状態の点を使わない", () => {
  const chat = readFileSync(path.join(src, "app/components/ChatScreen.tsx"), "utf8");
  expect(chat).toContain('<BeechThinking status={thinkingStatus} size="sm" />');
  expect(chat).not.toMatch(/ThinkingDots|chat-state-dot/);
  expect(rule(plan, ".chat-thinking")).toContain("border-top: 1px solid var(--border)");
  const scan = (dir: string): void => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const file = path.join(dir, entry.name);
      if (entry.isDirectory()) scan(file);
      else expect(readFileSync(file, "utf8"), file).not.toContain("animate-pulse");
    }
  };
  scan(path.join(src, "app"));
});
