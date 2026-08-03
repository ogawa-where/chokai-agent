// レイアウト計算とタイプライターの純粋関数（oc2026 chatscreen.test.tsx から分離）。
import { describe, expect, it } from "vitest";

import {
  calculateChatTailSpacerHeight,
  isFarFromChatBottom,
  takeTypewriterStep,
} from "../src/app/lib/chat-layout";

describe("calculateChatTailSpacerHeight", () => {
  it("末尾フィラー高をビューポート・上端余白・末尾高から計算する", () => {
    expect(calculateChatTailSpacerHeight(600, 68, 120)).toBe(412);
    expect(calculateChatTailSpacerHeight(600, 68, 532)).toBe(0);
    expect(calculateChatTailSpacerHeight(600, 68, 700)).toBe(0);
  });
});

describe("isFarFromChatBottom", () => {
  it("最下部から120px以上離れたときだけ↓ボタンの表示対象にする", () => {
    expect(isFarFromChatBottom(1_000, 500, 379)).toBe(true);
    expect(isFarFromChatBottom(1_000, 500, 380)).toBe(true);
    expect(isFarFromChatBottom(1_000, 500, 381)).toBe(false);
  });
});

describe("takeTypewriterStep（実トークン向けの適応式。06編 F7）", () => {
  it("溜まりが少ないうちは最低3字ずつ吐く", () => {
    expect(takeTypewriterStep("丸池様は神秘")).toEqual(["丸池様", "は神秘"]);
  });

  it("バッファが溜まるほど1tickで多く吐く（実トークンの変動に追随する）", () => {
    const buffer = "あ".repeat(80);
    const [next, rest] = takeTypewriterStep(buffer);
    expect(next).toHaveLength(10); // ceil(80/8)
    expect(rest).toHaveLength(70);
  });

  it("finalize 時は 24字ずつ吐き切る", () => {
    const [next] = takeTypewriterStep("あ".repeat(100), true);
    expect(next).toHaveLength(24);
  });

  it("空バッファでは何も出さない", () => {
    expect(takeTypewriterStep("")).toEqual(["", ""]);
  });
});
