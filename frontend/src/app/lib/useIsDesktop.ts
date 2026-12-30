// デスクトップ判定（min-width:1024px に追従）。jsdom には matchMedia が無いので常にモバイル扱い（desktop=false）
import { useEffect, useState } from "react";

export function useIsDesktop(): boolean {
  const [desktop, setDesktop] = useState(() => {
    if (typeof window.matchMedia !== "function") return false;
    return window.matchMedia("(min-width: 1024px)").matches;
  });

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mql = window.matchMedia("(min-width: 1024px)");
    const onChange = () => setDesktop(mql.matches);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, []);

  return desktop;
}

// サイドパネルは会話の最小幅を確保できる幅から表示する。jsdom は false。
export function useIsWide(): boolean {
  const [wide, setWide] = useState(() => {
    if (typeof window.matchMedia !== "function") return false;
    return window.matchMedia("(min-width: 1080px)").matches;
  });

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mql = window.matchMedia("(min-width: 1080px)");
    const onChange = () => setWide(mql.matches);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, []);

  return wide;
}

// 狭い画面（スマホ幅）。入力欄の案内文を短くするために使う。jsdom は false。
export function useIsNarrow(): boolean {
  const query = "(max-width: 640px)";
  const [narrow, setNarrow] = useState(
    () => typeof window.matchMedia === "function" && window.matchMedia(query).matches,
  );

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mql = window.matchMedia(query);
    const onChange = () => setNarrow(mql.matches);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, []);

  return narrow;
}
