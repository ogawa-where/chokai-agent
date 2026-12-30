import { useEffect, useId, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import { getModel, type PublicModelState } from "../lib/api";
import { useLang } from "../lib/i18n";

export function ModelBadge({ isAdmin, refreshKey = 0 }: { isAdmin?: boolean; refreshKey?: number }) {
  const { lang, t } = useLang();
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
  const label = (m: PublicModelState["models"][number]) => (lang === "ja" ? m.label_ja : m.label_en);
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
          const items = Array.from(menu.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? []);
          const index = items.indexOf(document.activeElement as HTMLElement);
          items[
            e.key === "Home"
              ? 0
              : e.key === "End"
                ? items.length - 1
                : (index + (e.key === "ArrowUp" ? -1 : 1) + items.length) % items.length
          ]?.focus();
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
      {open && (
        <div ref={menu} id={id} role="menu" aria-label={t("model.menu")} className="model-menu">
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
      )}
    </div>
  );
}
