// スマホの「プランを見る」全画面。開閉で会話のスクロール位置が動かないように、
// 開くときの位置を覚えて、閉じたら戻す（実機 2026-10-21：戻ると 12 → 316 に動いた）。
// 戻すのは2回：描画の前（ちらつかせない）と、シートの後片付け（「プランを見る」へのフォーカス戻し）のあと。
// preventScroll を守らないブラウザではフォーカス戻しが会話を動かすので、1回目だけでは戻らない。
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

// 開いている間に会話が増えたとき（plan_note・新しい応答）は、useChatScroll が決めた位置を残す＝復元しない。
// 会話の切り替えで閉じるときも、古い位置を別の会話へ戻さない（resetOverlay）。
export function useOverlay(scrollContainerRef: RefObject<HTMLDivElement>, messageCount: number) {
  const [overlayOpen, setOverlayOpen] = useState(false);
  const overlayScrollRef = useRef<number | null>(null);
  const afterCleanupRef = useRef<number | null>(null);
  const countRef = useRef(messageCount);
  countRef.current = messageCount;
  const openedCountRef = useRef(messageCount);
  const openOverlay = useCallback(() => {
    overlayScrollRef.current = scrollContainerRef.current?.scrollTop ?? null;
    openedCountRef.current = countRef.current;
    setOverlayOpen(true);
  }, [scrollContainerRef]);
  const resetOverlay = useCallback(() => {
    overlayScrollRef.current = null;
    setOverlayOpen(false);
  }, []);
  const closeOverlay = useCallback(() => setOverlayOpen(false), []);
  useLayoutEffect(() => {
    if (overlayOpen || overlayScrollRef.current === null) return;
    const top = overlayScrollRef.current;
    overlayScrollRef.current = null;
    if (countRef.current !== openedCountRef.current) return;
    afterCleanupRef.current = top;
    const restore = () => {
      const el = scrollContainerRef.current;
      if (el) el.scrollTop = top;
    };
    restore();
    requestAnimationFrame(restore);
  }, [overlayOpen, scrollContainerRef]);
  // 子（シート）の後片付けは、同じ描画の受動効果の中でこの効果より先に走る。
  useEffect(() => {
    const top = afterCleanupRef.current;
    if (top === null) return;
    afterCleanupRef.current = null;
    const el = scrollContainerRef.current;
    if (el) el.scrollTop = top;
  }, [overlayOpen, scrollContainerRef]);
  return { overlayOpen, resetOverlay, openOverlay, closeOverlay };
}
