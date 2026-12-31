import { useEffect, useId, useRef, useState } from "react";
import type { User } from "../lib/auth";
import { t, type Lang } from "../lib/i18n";

/**
 * 右上の ID のボタンと小さなメニュー（名前・ID・JA | EN・「ログアウト」）。390px 幅では「マイプラン」と
 * 名前・ID・ログアウトを横に並べきれないので、ID だけを見せてメニューに畳む。
 * 言語の切り替えもここ（ヘッダーを 390px に収めたまま）。
 */
export function UserMenu({
  user,
  onLogout,
  lang,
  onChangeLang,
}: {
  user: User;
  onLogout?: () => void;
  lang: Lang;
  onChangeLang: (lang: Lang) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [langBusy, setLangBusy] = useState(false);
  const [langFailed, setLangFailed] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const menuId = useId();

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        toggleRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={wrapRef} className="relative">
      <button
        ref={toggleRef}
        type="button"
        className="min-h-[44px] min-w-11 max-w-[min(30vw,12rem)] truncate whitespace-nowrap px-2 font-[family-name:var(--font-sans)] text-muted-foreground rounded-full hover:bg-surface-soft"
        style={{ fontSize: "0.875rem" }}
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={t("chat.account", { name: user.display_name })}
        data-testid="chat-user-menu"
        onClick={() => setOpen((v) => !v)}
      >
        {user.display_name}
      </button>
      {open && (
        <div
          id={menuId}
          className="absolute right-0 top-full mt-1 w-56 max-w-[calc(100vw-16px)] rounded-[16px] border border-border-soft bg-card p-3"
          data-testid="chat-user-menu-panel"
        >
          <div className="flex flex-col gap-0.5 text-muted-foreground" data-testid="chat-user">
            <span className="whitespace-normal text-foreground" style={{ fontSize: "0.875rem" }}>
              {user.display_name}
            </span>
          </div>
          <LanguageSwitch
            lang={lang}
            busy={langBusy}
            onPick={(l) => {
              if (lang === l) return;
              setLangBusy(true);
              setLangFailed(false);
              onChangeLang(l).then(
                () => setLangBusy(false),
                () => {
                  setLangBusy(false);
                  setLangFailed(true);
                },
              );
            }}
          />
          {langFailed && (
            <p role="alert" className="mt-1 text-destructive" style={{ fontSize: "0.875rem" }}>
              {t("chat.lang_failed")}
            </p>
          )}
          {onLogout && (
            <LogoutButton
              onClick={() => {
                setOpen(false);
                onLogout();
              }}
            />
          )}
        </div>
      )}
    </div>
  );
}

// ID メニューの中の JA | EN の切り替え。
function LanguageSwitch({
  lang,
  busy,
  onPick,
}: {
  lang: Lang;
  busy: boolean;
  onPick: (lang: Lang) => void;
}): JSX.Element {
  return (
    <div
      role="group"
      aria-label={t("chat.language")}
      className="mt-2 flex items-center gap-1"
      data-testid="chat-lang-switch"
    >
      {(["ja", "en"] as const).map((l, i) => (
        <span key={l} className="contents">
          {i > 0 && (
            <span aria-hidden className="text-muted-foreground">
              |
            </span>
          )}
          <button
            type="button"
            aria-pressed={lang === l}
            disabled={busy}
            onClick={() => onPick(l)}
            className={
              "flex-1 rounded-[12px] border disabled:opacity-60 " +
              (lang === l
                ? "border-primary bg-[var(--surface-cream-strong)] text-[var(--primary-active)]"
                : "border-input-border bg-card text-foreground")
            }
            style={{ fontSize: "0.875rem", minHeight: "44px" }}
          >
            {l.toUpperCase()}
          </button>
        </span>
      ))}
    </div>
  );
}

// メニューの中の「ログアウト」。
function LogoutButton({ onClick }: { onClick: () => void }): JSX.Element {
  return (
    <button
      type="button"
      onClick={onClick}
      className="mt-2 min-h-[44px] w-full rounded-lg border border-input-border text-foreground"
      style={{ fontSize: "0.875rem" }}
    >
      {t("chat.logout")}
    </button>
  );
}
