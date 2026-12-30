import { useEffect, useRef, useState } from "react";

/**
 * スマホのドロワーの開閉。開いたら「新しい相談」へフォーカスし、Esc で閉じ、閉じたらメニューのボタンへ
 * フォーカスを戻す。menuRef はヘッダーのボタン、drawerRef はドロワーの枠に付ける。
 */
export function useMobileDrawer() {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const menuRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!drawerOpen) return;
    const menu = menuRef.current; // ヘッダーのボタンは開いている間も同じ要素
    drawerRef.current?.querySelector<HTMLButtonElement>('[data-testid="sidebar-new"]')?.focus();
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented) setDrawerOpen(false);
    };
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("keydown", close);
      menu?.focus();
    };
  }, [drawerOpen]);
  return { drawerOpen, setDrawerOpen, menuRef, drawerRef };
}
