// 会話画面の固定ヘッダー（56px）：メニュー（スマホ）・会話の題・プランを開く・アカウントのメニュー。
import type { RefObject } from "react";

import type { User } from "../../lib/auth";
import { useLang, type Lang } from "../../lib/i18n";
import { UserMenu } from "../UserMenu";

interface Props {
  desktop: boolean;
  menuRef: RefObject<HTMLButtonElement>;
  drawerOpen: boolean;
  onOpenDrawer: () => void;
  conversationTitle: string;
  /** プランのパネルを閉じているとき、開き直すボタンを出す。 */
  showPlanReopen: boolean;
  onReopenPlan: () => void;
  user?: User;
  onLogout?: () => void;
  onChangeLang: (lang: Lang) => Promise<void>;
}

export function ChatHeader({ desktop, menuRef, drawerOpen, onOpenDrawer, conversationTitle, showPlanReopen, onReopenPlan, user, onLogout, onChangeLang }: Props) {
  const { t, lang } = useLang();
  return (
    <header className="absolute top-0 left-0 right-0 z-20 h-14 flex items-center gap-2 px-2 bg-background">
      {desktop ? <span className="w-11 shrink-0" aria-hidden="true" /> : <button ref={menuRef} type="button" data-testid="sidebar-menu" aria-label={t("side.menu")} aria-expanded={drawerOpen} onClick={onOpenDrawer} className="shrink-0 min-h-[44px] min-w-[44px] rounded-full hover:bg-surface-soft text-xl">≡</button>}
      <span className="flex-1 min-w-0 chat-header-title truncate whitespace-nowrap text-foreground text-center font-bold font-sans text-[0.875rem] min-[360px]:text-[1rem]">
        {desktop ? conversationTitle || t("app.name_short") : t("app.name_short")}
      </span>
      <div
        className="shrink-0 flex items-center gap-3 max-sm:gap-1"
        data-testid="chat-header-actions"
      >
        {showPlanReopen && (
          <button
            type="button"
            className="plan-action"
            onClick={onReopenPlan}
            data-testid="plan-reopen"
          >
            {t("chat.show_plan")}
          </button>
        )}
        {/* 右端に ID のボタン。押すと名前・ID・「ログアウト」のメニュー（spec §3.3）。 */}
        {user && (
          <UserMenu
            user={user}
            onLogout={onLogout}
            lang={lang}
            onChangeLang={onChangeLang}
          />
        )}
      </div>
    </header>
  );
}
