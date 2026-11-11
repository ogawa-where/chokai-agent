// レイアウト計算とタイプライターの純粋関数（oc2026 chatscreen.test.tsx から分離）。
import { describe, expect, it, vi } from "vitest";

import {
  calculateChatTailSpacerHeight,
  isFarFromChatBottom,
  prefersReducedMotion,
  resolveScrollBehavior,
  takeTypewriterStep,
} from "../src/app/lib/chat-layout";

describe("calculateChatTailSpacerHeight", () => {
  it("末尾フィラー高をビューポート・上端余白・末尾高から計算する", () => {
    expect(calculateChatTailSpacerHeight(600, 68, 120)).toBe(412);
    expect(calculateChatTailSpacerHeight(600, 68, 532)).toBe(0);
    expect(calculateChatTailSpacerHeight(600, 68, 700)).toBe(0);
  });

  it("composer が覆う下端（bottomInset）ぶんは余地に数えない", () => {
    // 600 - 68(ヘッダー) - 128(composer) - 120(最終ターン) = 284。
    expect(calculateChatTailSpacerHeight(600, 68, 120, 128)).toBe(284);
  });

  it("応答が伸びて最終ターンが画面を埋めるとスペーサーは 0 まで縮む", () => {
    const spacers = [120, 300, 404, 500].map((tail) =>
      calculateChatTailSpacerHeight(600, 68, tail, 128),
    );
    expect(spacers).toEqual([284, 104, 0, 0]);
    // 単調減少（応答が伸びるほど縮む＝スクロール余地を作り過ぎない）。
    expect([...spacers].sort((a, b) => b - a)).toEqual(spacers);
  });

  it("負にはならない（padding として渡すので不正値を作らない）", () => {
    expect(calculateChatTailSpacerHeight(200, 68, 400, 128)).toBe(0);
  });
});

describe("resolveScrollBehavior", () => {
  it("既定はスムーズ、視差軽減の設定では即時に飛ばす", () => {
    expect(resolveScrollBehavior(false)).toBe("smooth");
    expect(resolveScrollBehavior(true)).toBe("auto");
  });
});

describe("prefersReducedMotion", () => {
  it("matchMedia の (prefers-reduced-motion: reduce) を読む", () => {
    const calls: string[] = [];
    vi.stubGlobal("matchMedia", (query: string) => {
      calls.push(query);
      return { matches: true } as MediaQueryList;
    });
    expect(prefersReducedMotion()).toBe(true);
    expect(calls).toEqual(["(prefers-reduced-motion: reduce)"]);
    vi.unstubAllGlobals();
  });

  it("matchMedia が無い環境では false（アニメーションを止めない）", () => {
    vi.stubGlobal("matchMedia", undefined);
    expect(prefersReducedMotion()).toBe(false);
    vi.unstubAllGlobals();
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
