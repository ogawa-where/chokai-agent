import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";
const src = path.resolve(__dirname, "../src");
const theme = readFileSync(path.join(src, "styles/theme.css"), "utf8");
const plan = readFileSync(path.join(src, "styles/plan.css"), "utf8");
const thought = readFileSync(path.join(src, "styles/chat-thought.css"), "utf8");
const rule = (css: string, selector: string) => css.slice(css.indexOf(`${selector} {`)).split("}")[0];
it("計画21の吹き出しと地の文にQ/Aやターン罫を付けない", () => {
  expect(theme + plan).not.toMatch(/content: ["'](?:Q|A)["']/);
  expect(plan).not.toContain("chat-turn-divider");
  for (const declaration of [
    "max-width: 85%",
    "align-self: flex-end",
    "background: var(--user-bubble)",
    "border-radius: 20px",
    "padding: 10px 16px",
    "white-space: pre-wrap",
    "overflow-wrap: anywhere",
  ])
    expect(rule(theme, ".bubble-user")).toContain(declaration);
  expect(rule(theme, ".bubble-assistant")).toContain("padding: 0");
});
it("丸い入力欄は一段で200pxまで伸び、右下に44pxの当たりと40pxの円を持つ", () => {
  for (const declaration of [
    "border: 1px solid var(--input-border)",
    "border-radius: var(--radius-composer)",
    "box-shadow: var(--shadow-composer)",
    "position: relative",
  ])
    expect(rule(theme, ".composer")).toContain(declaration);
  expect(rule(theme, ".composer-input")).toContain("max-height: 200px");
  for (const declaration of ["min-height: 44px", "min-width: 44px", "border-radius: 9999px"])
    expect(rule(theme, ".composer-button")).toContain(declaration);
  expect(rule(plan, ".composer:focus-within")).toContain("outline: 2px solid var(--ring)");
});
it("会話と入力の読み幅を680pxに揃え、思考中に罫を付けない", () => {
  const chat = readFileSync(path.join(src, "app/components/ChatScreen.tsx"), "utf8");
  expect(chat).not.toContain("720px");
  expect(chat.match(/max-w-\[680px\]/g)?.length).toBe(3);
  const list = readFileSync(path.join(src, "app/components/chat/MessageList.tsx"), "utf8");
  expect(list).toContain("key={m.revealId}");
  expect(list).toContain("entries={i === messages.length ? toolTrace : (m.toolTrace ?? [])}");
  expect(chat).not.toMatch(/ThinkingDots|chat-state-dot|chat-turn-divider|chat.send_label/);
  expect(rule(plan, ".chat-thinking")).toContain("border: 0");
  expect(readFileSync(path.join(src, "app/lib/i18n.ts"), "utf8")).not.toContain("chat.send_label");
});
it("通常のボタンは400、ラベルと選択状態は明示の700を保つ", () => {
  const base = theme.slice(theme.indexOf("@layer base"));
  expect(rule(base, "button")).toContain("font-weight: var(--font-weight-normal)");
  expect(rule(base, "label")).toContain("font-weight: var(--font-weight-medium)");
  expect(theme).toContain("--font-weight-medium: 700");
  for (const selector of [
    '.plan-tab[aria-selected="true"]',
    '.plan-chip[aria-pressed="true"]',
    '.route-button[aria-pressed="true"]',
  ]) {
    expect(rule(plan, selector)).toContain("font-weight: 700");
  }
});
it("条件は丸チップ、行程の補助情報は14pxで示す", () => {
  expect(rule(plan, ".condition-pill")).toContain("border-radius: 9999px");
  expect(plan).not.toContain(".condition-estimated");
  const notes = rule(plan, ".itinerary-range, .itinerary-reason, .free-note");
  expect(notes).toContain("font-size: 0.875rem");
  expect(notes).toContain("font-weight: 500");
  expect(rule(plan, ".itinerary-range")).toContain("color: var(--muted-foreground)");
  expect(plan).toContain(".itinerary-reason { color: var(--body); }");
  expect(rule(plan, ".free-note")).toContain("color: var(--muted-foreground)");
});

it("考えた内容は小さい見出しと縦線の散文で開閉する", () => {
  expect(rule(thought, ".chat-thought")).toContain("font-size: 0.875rem");
  expect(rule(thought, ".chat-thought summary")).toContain("cursor: pointer");
  for (const declaration of ["border-left: 2px solid var(--border)", "padding-left: 12px"])
    expect(rule(thought, ".chat-thought p")).toContain(declaration);
});

it("木は固定サイズで挨拶の中央に置き、記録の最初の行に揃える", () => {
  // ホームの木は隠し機能の HomeForest が描く（押すと稜線に木が植わる）
  const forest = readFileSync(path.join(src, "app/components/HomeForest.tsx"), "utf8");
  expect(forest).toContain('<div className="empty-tree">');
  expect(forest).toContain('<BeechThinking status="done" size="md" />');
  expect(rule(plan, ".empty-tree")).toContain("justify-content: center");
  expect(rule(plan, ".empty-tree")).toContain("margin-bottom: 12px");
  expect(rule(plan, ".chat-thinking")).toContain("gap: 8px");
  // 14px × 1.6 の行高と上下2pxの行余白を32pxの中央に合わせる。
  expect(rule(plan, '.chat-thinking > [role="status"]')).toContain("padding-top: 2.8px");
});

it("一行の入力は54pxで右下の操作と文字を重ねない", () => {
  for (const d of [
    "min-height: 54px",
    "padding: 14px 60px 14px 18px",
    "line-height: 26px",
    "display: block",
    "overflow-y: auto",
  ])
    expect(rule(theme, ".composer-input")).toContain(d);
  for (const d of ["position: absolute", "right: 7px", "bottom: 7px"])
    expect(rule(theme, ".composer-actions")).toContain(d);
  for (const d of ["width: 44px", "height: 44px", "border: 2px solid transparent", "background-clip: padding-box"])
    expect(rule(theme, ".composer-button")).toContain(d);
});
it("思考中は一行で木と文を横に揃える", () => {
  expect(rule(thought, ".chat-thinking")).toContain("display: flex");
  expect(rule(thought, ".chat-thinking")).toContain("gap: 8px");
  expect(rule(thought, ".chat-thinking-status")).toContain("min-width: 0");
});

it("本文と操作はpaltと字間0.04em、時刻は等幅を保つ", () => {
  for (const selector of ["body", "button, input, textarea"])
    for (const d of ['font-feature-settings: "palt"', "letter-spacing: 0.04em"])
      expect(rule(theme, selector)).toContain(d);
  expect(plan).toContain("font-variant-numeric: tabular-nums");
});
