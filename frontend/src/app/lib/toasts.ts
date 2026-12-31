// 画面の下に出る短いお知らせの置き場（DeleteToasts が描画する）。
// 削除後の「元に戻す」付きと、操作のない 1 行のお知らせ。文は辞書のキーで持ち、表示のたびに現在の言語で引く。
import { useSyncExternalStore } from "react";
import type { TKey } from "./i18n";

export interface Toast {
  id: number;
  undo?: () => Promise<void>;
  messageKey?: TKey;
}
let nextId = 0;
let toasts: Toast[] = [];
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((fn) => fn());
export const dismissToast = (id: number) => {
  toasts = toasts.filter((d) => d.id !== id);
  notify();
};
export function showDeleted(undo: () => Promise<void>) {
  toasts = [...toasts, { id: ++nextId, undo }];
  notify();
}
/** 操作のない 1 行のお知らせ（8 秒で消える）。 */
export function showNotice(messageKey: TKey) {
  toasts = [...toasts, { id: ++nextId, messageKey }];
  notify();
}
export function useToasts(): Toast[] {
  return useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
    () => toasts,
  );
}
/** 全部消す（テスト間で残さないため）。 */
export function clearToasts() {
  toasts = [];
  notify();
}
