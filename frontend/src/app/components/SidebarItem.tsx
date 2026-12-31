import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { AuthError } from "../lib/auth";
import { useLang } from "../lib/i18n";

// 項目の「…」メニュー（固定位置の一覧。矢印キーで移る）。
function SidebarItemMenu({
  popupRef,
  position,
  title,
  pinned,
  onClose,
  onEscape,
  onPin,
  onRename,
  onDelete,
}: {
  popupRef: RefObject<HTMLDivElement>;
  position: { top: number; left: number };
  title: string;
  pinned?: boolean;
  onClose: () => void;
  onEscape: () => void;
  onPin?: () => void;
  onRename: () => void;
  onDelete: () => void;
}) {
  const { t } = useLang();
  return (
    <div
      ref={popupRef}
      role="menu"
      aria-label={t("side.item_menu", { name: title })}
      className="fixed z-[100] w-48 max-h-[calc(100dvh-16px)] overflow-y-auto rounded-lg border border-border bg-card p-1"
      style={position}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          onEscape();
        }
        if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Home" || e.key === "End") {
          e.preventDefault();
          const items = Array.from(popupRef.current!.querySelectorAll("button"));
          const index = items.indexOf(document.activeElement as HTMLButtonElement);
          items[
            e.key === "Home"
              ? 0
              : e.key === "End"
                ? items.length - 1
                : (index + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length
          ]!.focus();
        }
        if (e.key === "Tab") onClose();
      }}
    >
      {onPin && (
        <button role="menuitem" className="block min-h-11 w-full px-3 text-left" onClick={onPin}>
          {t(pinned ? "side.unpin" : "side.pin")}
        </button>
      )}
      <button role="menuitem" className="block min-h-11 w-full px-3 text-left" onClick={onRename}>
        {t("side.rename")}
      </button>
      <button role="menuitem" className="block min-h-11 w-full px-3 text-left text-delete-text" onClick={onDelete}>
        {t("side.delete")}
      </button>
    </div>
  );
}

export function SidebarItem({
  title,
  busy,
  active,
  pinned,
  testId,
  children,
  onOpen,
  onRename,
  onPin,
  onDelete,
  onAuthError,
}: {
  title: string;
  busy: boolean;
  active?: boolean;
  pinned?: boolean;
  saved?: boolean;
  testId: string;
  children: ReactNode;
  onOpen: () => void;
  onRename: (title: string) => Promise<void>;
  onPin?: () => Promise<void>;
  onDelete: () => Promise<void>;
  onAuthError?: () => void;
}) {
  const { t } = useLang();
  const [menu, setMenu] = useState<{ top: number; left: number } | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(title);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const cancelled = useRef(false);
  const run = async (action: () => Promise<void>) => {
    setPending(true);
    setError(false);
    try {
      await action();
    } catch (e) {
      if (e instanceof AuthError) onAuthError?.();
      else setError(true);
    } finally {
      setPending(false);
    }
  };
  useEffect(() => {
    if (editing) {
      input.current?.focus();
      input.current?.select();
    }
  }, [editing]);
  useEffect(() => {
    if (!menu) return;
    popup.current?.querySelector<HTMLButtonElement>("button")?.focus();
    const close = (event: PointerEvent) => {
      if (!popup.current?.contains(event.target as Node) && !trigger.current?.contains(event.target as Node))
        setMenu(null);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        setMenu(null);
        trigger.current?.focus();
      }
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", escape);
    };
  }, [menu]);
  const save = () => {
    setEditing(false);
    const value = draft.trim();
    if (!cancelled.current && value && value !== title) void run(() => onRename(value));
  };
  return (
    <div
      className={`group relative flex min-w-0 items-center rounded-lg hover:bg-surface-soft ${active ? "sidebar-current font-bold" : ""}`}
    >
      {editing ? (
        <SidebarRenameInput
          inputRef={input}
          label={t("side.rename")}
          value={draft}
          onChange={setDraft}
          onCommit={save}
          onCancel={() => {
            cancelled.current = true;
            setEditing(false);
            trigger.current?.focus();
          }}
        />
      ) : (
        <button
          type="button"
          data-testid={testId}
          disabled={busy || pending}
          aria-current={active ? "true" : undefined}
          onClick={onOpen}
          className="min-w-0 flex-1 px-3 py-3 text-left text-base disabled:opacity-50"
        >
          <span className="block truncate">{title}</span>
          <span className="block truncate text-sm text-muted-foreground">{children}</span>
        </button>
      )}
      <button
        ref={trigger}
        type="button"
        aria-label={t("side.item_menu", { name: title })}
        aria-haspopup="menu"
        aria-expanded={!!menu}
        disabled={busy || pending}
        className={`sidebar-dots h-11 w-11 shrink-0 rounded-lg ${menu ? "opacity-100" : ""}`}
        onClick={() => {
          if (menu) {
            setMenu(null);
            return;
          }
          const rect = trigger.current!.getBoundingClientRect();
          setMenu({
            left: Math.max(8, Math.min(rect.right - 192, window.innerWidth - 200)),
            top: Math.max(8, Math.min(rect.bottom, window.innerHeight - 160)),
          });
        }}
      >
        <SidebarDots />
      </button>
      {error && (
        <span role="alert" className="text-sm">
          {t("side.action_failed")}
        </span>
      )}
      {menu &&
        createPortal(
          <SidebarItemMenu
            popupRef={popup}
            position={menu}
            title={title}
            pinned={pinned}
            onClose={() => setMenu(null)}
            onEscape={() => {
              setMenu(null);
              trigger.current?.focus();
            }}
            onPin={
              onPin &&
              (() => {
                setMenu(null);
                void run(onPin);
              })
            }
            onRename={() => {
              setMenu(null);
              setDraft(title);
              cancelled.current = false;
              setEditing(true);
            }}
            onDelete={() => {
              setMenu(null);
              void run(onDelete);
            }}
          />,
          document.body,
        )}
    </div>
  );
}

// 行の名前を直す入力（Enter で確定、Esc で取りやめ、変換中の Enter は無視）。
function SidebarRenameInput({
  inputRef,
  label,
  value,
  onChange,
  onCommit,
  onCancel,
}: {
  inputRef: RefObject<HTMLInputElement>;
  label: string;
  value: string;
  onChange: (value: string) => void;
  onCommit: () => void;
  onCancel: () => void;
}): JSX.Element {
  return (
    <input
      ref={inputRef}
      aria-label={label}
      value={value}
      maxLength={40}
      className="my-3 min-w-0 w-full rounded-lg border p-2"
      onChange={(e) => onChange(e.target.value)}
      onBlur={onCommit}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return;
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          onCancel();
        }
        if (e.key === "Enter") inputRef.current?.blur();
      }}
    />
  );
}

// 「…」のアイコン。
function SidebarDots(): JSX.Element {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" className="mx-auto">
      <circle cx="5" cy="12" r="2" />
      <circle cx="12" cy="12" r="2" />
      <circle cx="19" cy="12" r="2" />
    </svg>
  );
}
