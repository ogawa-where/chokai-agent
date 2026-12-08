// デスクトップ判定（AppShell と ChatScreen が共有。旧 AppShell 内 private フックを
// 抽出した — ChatScreen の空状態レイアウト（縦中央 composer）も同じ閾値で分岐する
// 必要が出たため）。
// min-width:1024px を追従する。jsdom には matchMedia が無いので、その場合は
// 常にモバイル扱い（desktop=false）に倒す（既存の単体テストはこの前提で動く）。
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
  const [narrow, setNarrow] = useState(() => typeof window.matchMedia === "function" && window.matchMedia(query).matches);

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mql = window.matchMedia(query);
    const onChange = () => setNarrow(mql.matches);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, []);

  return narrow;
}
