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
  expect(rule(plan, '[data-testid="chat-message-user"].chat-turn-divider')).toContain("border-top: 1px solid var(--border)");
});
it("入力と主ボタンは6pxの角と44px以上の操作領域を保つ", () => {
  for (const declaration of ["border: 1px solid var(--input-border)", "border-radius: 12px", "box-shadow: none"]) expect(rule(theme, ".composer")).toContain(declaration);
  for (const declaration of ["min-height: 44px", "padding: 0 16px", "font-size: 16px", "font-weight: 700", "border-radius: 12px"]) expect(rule(theme, ".composer-button")).toContain(declaration);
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

it("通常のボタンは400、ラベルと選択状態は明示の700を保つ", () => {
  const base = theme.slice(theme.indexOf("@layer base"));
  expect(rule(base, "button")).toContain("font-weight: var(--font-weight-normal)");
  expect(rule(base, "label")).toContain("font-weight: var(--font-weight-medium)");
  expect(theme).toContain("--font-weight-medium: 700");
  for (const selector of ['.plan-tab[aria-selected="true"]', '.plan-chip[aria-pressed="true"]', '.route-button[aria-pressed="true"]']) {
    expect(rule(plan, selector)).toContain("font-weight: 700");
  }
});
it("入力欄は常に横並びで伸縮し、空の操作行を作らない", () => {
  for (const declaration of ["display: flex", "align-items: flex-end", "gap: 8px"]) expect(rule(theme, ".composer")).toContain(declaration);
  for (const declaration of ["flex: 1", "min-width: 0", "min-height: 44px", "max-height: 120px"]) expect(rule(theme, ".composer-input")).toContain(declaration);
  const chat = readFileSync(path.join(src, "app/components/ChatScreen.tsx"), "utf8");
  expect(chat).not.toContain("pt-1.5");
  expect(chat).toContain('messages.slice(0, i).some((message) => message.role === "user")');
  expect(chat).not.toContain("chat-disclaimer text-muted-foreground text-center");
  expect(rule(plan, ".chat-disclaimer, .chat-state")).toContain("text-align: left");
});
it("推定と後続の区切りを一緒に保ち、補助情報を14px・400で示す", () => {
  expect(rule(plan, ".condition-estimated")).toContain("white-space: nowrap");
  const conditions = readFileSync(path.join(src, "app/components/ConditionChips.tsx"), "utf8");
  expect(conditions).not.toContain("index > 0");
  expect(conditions).toContain('className="condition-item"');
  expect(rule(plan, ".condition-item")).toContain("display: inline-flex");
  expect(conditions.indexOf('className="condition-separator"')).toBeGreaterThan(conditions.indexOf('className="condition-estimated"'));
  expect(rule(plan, ".condition-separator")).toContain("white-space: nowrap");
  const notes = rule(plan, ".itinerary-range, .itinerary-reason, .free-note");
  expect(notes).toContain("font-size: 14px");
  expect(notes).toContain("font-weight: 500");
  expect(rule(plan, ".itinerary-range")).toContain("color: var(--muted-foreground)");
  expect(plan).toContain(".itinerary-reason { color: var(--body); }");
  expect(rule(plan, ".free-note")).toContain("color: var(--muted-foreground)");
});
