// 全テスト共通のセットアップ。@testing-library の toBeInTheDocument 等の
// マッチャを有効化し、各テスト後に DOM を破棄してテスト間の汚染を防ぐ。
import "@testing-library/jest-dom/vitest";

import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  cleanup();
});

// jsdom はレイアウトを持たないため scrollIntoView も未実装。ChatScreen が
// 新着メッセージへスクロールするのに使う（9.2）。呼ばれたことを検証する
// テストは無いので no-op で足りる。
if (typeof Element !== "undefined" && !Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = () => {};
}

// jsdom は matchMedia を実装しない。sonner（Toaster）等が参照するため、
// 常に「一致しない」静的メディアクエリとして埋める（9.1 で App を直接
// レンダリングするテストが必要になった）。
if (typeof window !== "undefined" && !window.matchMedia) {
  window.matchMedia = (query: string): MediaQueryList =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }) as MediaQueryList;
}
