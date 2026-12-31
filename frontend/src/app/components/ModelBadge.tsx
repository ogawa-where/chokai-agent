import { useEffect, useId, useRef, useState, type RefObject } from "react";
import { Check, ChevronDown } from "lucide-react";
import { getModel, type PublicModelState } from "../lib/api";
import { useLang } from "../lib/i18n";

export function ModelBadge({ isAdmin, refreshKey = 0 }: { isAdmin?: boolean; refreshKey?: number }) {
  const { t } = useLang();
  const [state, setState] = useState<PublicModelState | null>(null);
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const id = useId();
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function refresh() {
      try {
        const result = await getModel();
        if (cancelled) return;
        setState(result);
        if (result.switching)
          timer = setTimeout(() => {
            void refresh();
          }, 3000);
      } catch {
        /* Leave the composer usable if model information is unavailable. */
      }
    }
    void refresh();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [refreshKey]);
  useEffect(() => {
    if (!open) return;
    menu.current?.querySelector<HTMLElement>('[role="menuitemradio"]')?.focus();
    const outside = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  if (!state || !Array.isArray(state.models)) return null;
  const active = state.models.find((m) => m.id === state.active);
  return (
    <div
      ref={root}
      className="model-badge"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          setOpen(false);
          trigger.current?.focus();
        }
        if (open && ["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) {
          e.preventDefault();
          focusMenuItem(menu.current, e.key);
        }
      }}
    >
      <button
        ref={trigger}
        type="button"
        className="model-trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen(!open)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setOpen(true);
          }
        }}
      >
        <span aria-live="polite">
          {state.switching ? t("model.switching") : active ? active.display_name : t("model.menu")}
        </span>
        <ChevronDown size={12} aria-hidden />
      </button>
      {open && <ModelMenu menuRef={menu} id={id} state={state} isAdmin={isAdmin} />}
    </div>
  );
}

// 開いたメニューの中で、矢印・Home・End の押したキーに合わせて項目へ移る。
function focusMenuItem(menu: HTMLElement | null, key: string) {
  const items = Array.from(menu?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? []);
  const index = items.indexOf(document.activeElement as HTMLElement);
  items[
    key === "Home"
      ? 0
      : key === "End"
        ? items.length - 1
        : (index + (key === "ArrowUp" ? -1 : 1) + items.length) % items.length
  ]?.focus();
}

// 開いたモデルの一覧（いまのモデルに印、注意書き、管理者には管理画面へのリンク）。
function ModelMenu({
  menuRef,
  id,
  state,
  isAdmin,
}: {
  menuRef: RefObject<HTMLDivElement>;
  id: string;
  state: PublicModelState;
  isAdmin?: boolean;
}): JSX.Element {
  const { lang, t } = useLang();
  const label = (m: PublicModelState["models"][number]) => (lang === "ja" ? m.label_ja : m.label_en);
  return (
    <div ref={menuRef} id={id} role="menu" aria-label={t("model.menu")} className="model-menu">
      {state.models.map((m) => (
        <div
          key={m.id}
          role="menuitemradio"
          aria-checked={m.id === state.active}
          aria-disabled="true"
          tabIndex={-1}
          className={`model-option ${m.id !== state.active ? "model-inactive" : ""}`}
        >
          <div className="flex items-center justify-between gap-2">
            <span>{m.display_name}</span>
            {m.id === state.active && <Check size={16} aria-hidden />}
          </div>
          <p className="text-sm text-muted-foreground">
            {label(m)} — {lang === "ja" ? m.description_ja : m.description_en}
          </p>
        </div>
      ))}
      <p className="px-3 py-2 text-sm text-muted-foreground">{t("model.note")}</p>
      {isAdmin && (
        <a role="menuitem" href="/admin" className="model-admin">
          {t("model.admin")}
        </a>
      )}
    </div>
  );
}
