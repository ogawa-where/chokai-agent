import { useEffect, useRef, useState } from "react";

/**
 * 組み直しは普段 0.2 秒ほどで終わる（実機 2026-10-20）。すぐ出すと一瞬のちらつきになるので、
 * 0.3 秒を超えて待つときだけ「組み直しています…」を出す。
 * 出したあとは最短 0.5 秒は残す（0.3〜0.5 秒の組み直しで 0.1 秒だけ出るのもちらつき）。
 */
export function useRebuildingNotice(busy: boolean): boolean {
  const [showRebuilding, setShowRebuilding] = useState(false);
  const rebuildShownAtRef = useRef(0);
  useEffect(() => {
    if (busy) {
      const id = window.setTimeout(() => {
        rebuildShownAtRef.current = Date.now();
        setShowRebuilding(true);
      }, 300);
      return () => window.clearTimeout(id);
    }
    const hide = () => {
      rebuildShownAtRef.current = 0;
      setShowRebuilding(false);
    };
    const remaining = rebuildShownAtRef.current
      ? 500 - (Date.now() - rebuildShownAtRef.current)
      : 0;
    if (remaining <= 0) {
      hide();
      return;
    }
    const id = window.setTimeout(hide, remaining);
    return () => window.clearTimeout(id);
  }, [busy]);
  return showRebuilding;
}
