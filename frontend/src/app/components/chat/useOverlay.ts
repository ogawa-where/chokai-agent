// スマホの「プランを見る」全画面。開閉で会話のスクロール位置が動かないように、
// 開くときの位置を覚えて、閉じたら戻す（実機 2026-10-21：戻ると 12 → 316 に動いた）。
import { useCallback, useLayoutEffect, useRef, useState, type RefObject } from "react";

export function useOverlay(scrollContainerRef: RefObject<HTMLDivElement>) {
  const [overlayOpen, setOverlayOpen] = useState(false);
  const overlayScrollRef = useRef<number | null>(null);
  const openOverlay = useCallback(() => {
    overlayScrollRef.current = scrollContainerRef.current?.scrollTop ?? null;
    setOverlayOpen(true);
  }, [scrollContainerRef]);
  const closeOverlay = useCallback(() => setOverlayOpen(false), []);
  useLayoutEffect(() => {
    if (overlayOpen || overlayScrollRef.current === null) return;
    const top = overlayScrollRef.current;
    overlayScrollRef.current = null;
    const restore = () => {
      const el = scrollContainerRef.current;
      if (el) el.scrollTop = top;
    };
    restore();
    requestAnimationFrame(restore);
  }, [overlayOpen, scrollContainerRef]);
  return { overlayOpen, setOverlayOpen, openOverlay, closeOverlay };
}
