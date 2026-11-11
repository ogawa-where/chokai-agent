// 画面の切り替え（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.3）。
//
// ルーターのライブラリは入れない。window.location.pathname を正とし、navigate は
// history.pushState（replace: true なら replaceState）、戻る・進むは popstate で拾う。
// pushState・replaceState は popstate を投げないので、自前のイベントを投げて購読側へ知らせる。
//
// replace は「戻る」で戻ってほしくない移動に使う（リダイレクト、登録・ログイン・関心・
// ログアウト・401 の後）。戻るで登録フォームが開き直り、2つ目の ID を作るのを防ぐ（計画2 最終レビュー I3）。
// push は利用者がリンクを押して進むときだけ。
import { useCallback, useSyncExternalStore } from "react";

const NAVIGATE_EVENT = "chokai:navigate";

function subscribe(onChange: () => void): () => void {
  window.addEventListener("popstate", onChange);
  window.addEventListener(NAVIGATE_EVENT, onChange);
  return () => {
    window.removeEventListener("popstate", onChange);
    window.removeEventListener(NAVIGATE_EVENT, onChange);
  };
}

function getPath(): string {
  return window.location.pathname;
}

export interface NavigateOptions {
  /** true なら履歴を積まず、今の項目を置き換える（replaceState）。 */
  replace?: boolean;
}

export type Navigate = (path: string, options?: NavigateOptions) => void;

export function useRoute(): { path: string; navigate: Navigate } {
  const path = useSyncExternalStore(subscribe, getPath, getPath);
  const navigate = useCallback<Navigate>((to, options) => {
    if (window.location.pathname === to) return;
    if (options?.replace) window.history.replaceState(null, "", to);
    else window.history.pushState(null, "", to);
    window.dispatchEvent(new Event(NAVIGATE_EVENT));
  }, []);
  return { path, navigate };
}
