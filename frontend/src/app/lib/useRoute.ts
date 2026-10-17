// 画面の切り替え（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.3）。
//
// ルーターのライブラリは入れない。window.location.pathname を正とし、navigate は
// history.pushState、戻る・進むは popstate で拾う。pushState は popstate を投げないので、
// 同じ形の自前のイベントを投げて購読側へ知らせる。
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

export function useRoute(): { path: string; navigate: (path: string) => void } {
  const path = useSyncExternalStore(subscribe, getPath, getPath);
  const navigate = useCallback((to: string) => {
    if (window.location.pathname === to) return;
    window.history.pushState(null, "", to);
    window.dispatchEvent(new Event(NAVIGATE_EVENT));
  }, []);
  return { path, navigate };
}
