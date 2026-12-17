// スマホの「プランを見る」全画面。開閉で会話のスクロール位置が動かないように、
// 開くときの位置を覚えて、閉じたら戻す（実機 2026-10-21：戻ると 12 → 316 に動いた）。
// 戻すのは2回：描画の前（ちらつかせない）と、シートの後片付け（「プランを見る」へのフォーカス戻し）のあと。
// preventScroll を守らないブラウザではフォーカス戻しが会話を動かすので、1回目だけでは戻らない。
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

export function useOverlay(scrollContainerRef: RefObject<HTMLDivElement>) {
  const [overlayOpen, setOverlayOpen] = useState(false);
  const overlayScrollRef = useRef<number | null>(null);
  const afterCleanupRef = useRef<number | null>(null);
  const openOverlay = useCallback(() => {
    overlayScrollRef.current = scrollContainerRef.current?.scrollTop ?? null;
    setOverlayOpen(true);
  }, [scrollContainerRef]);
  const closeOverlay = useCallback(() => setOverlayOpen(false), []);
  useLayoutEffect(() => {
    if (overlayOpen || overlayScrollRef.current === null) return;
    const top = overlayScrollRef.current;
    overlayScrollRef.current = null;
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
  return { overlayOpen, setOverlayOpen, openOverlay, closeOverlay };
}
