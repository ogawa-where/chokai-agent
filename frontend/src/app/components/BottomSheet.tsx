import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useLang } from "../lib/i18n";

// 各シートで共有する中立の面・上端12pxの角丸・細い罫。ボタンとフォーカスも共通規則に揃える。
// 下から開き、フォーカスと閉じる操作を一枚に閉じ込める。
// シートの中でタブで行き来できる要素（閉じた details の中身は除く）。
function tabbableElements(root: HTMLElement | null): HTMLElement[] {
  return Array.from(
    root?.querySelectorAll<HTMLElement>(
      'a[href], summary, button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [contenteditable]:not([contenteditable="false"]), [tabindex="0"]',
    ) ?? [],
  ).filter(
    // 閉じた details の中身は見えない（summary は自分の details の外側だけを見る）。
    (el) =>
      !el.closest("[hidden]") &&
      !(el.tagName === "SUMMARY" ? el.parentElement?.parentElement : el)?.closest("details:not([open])"),
  );
}

export function BottomSheet({
  open,
  title,
  placeTitle = false,
  tall = false,
  onClose,
  children,
}: {
  open: boolean;
  tall?: boolean;
  title: string;
  /** 題が地名（体験の名前）のときの表示クラス。 */
  placeTitle?: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const id = useId();
  const { t } = useLang();
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    ref.current?.focus({ preventScroll: true }); // 開いたときに後ろの会話を動かさない
    const isTop = () =>
      Array.from(document.querySelectorAll('[role="dialog"][aria-modal="true"]')).at(-1) === ref.current;
    const key = (event: KeyboardEvent) => {
      if (!isTop()) return;
      if (event.key === "Escape") {
        event.preventDefault();
        closeRef.current();
      }
      if (event.key !== "Tab") return;
      const elements = tabbableElements(ref.current);
      const first = elements[0];
      const last = elements.at(-1);
      if (!first) {
        event.preventDefault();
        return;
      }
      if (event.shiftKey && (document.activeElement === first || document.activeElement === ref.current)) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === ref.current)) {
        event.preventDefault();
        first.focus();
      }
    };
    const focus = (event: FocusEvent) => {
      if (isTop() && !ref.current?.contains(event.target as Node)) ref.current?.focus({ preventScroll: true });
    };
    document.addEventListener("keydown", key);
    document.addEventListener("focusin", focus);
    return () => {
      document.body.style.overflow = overflow;
      document.removeEventListener("keydown", key);
      document.removeEventListener("focusin", focus);
      previous?.focus({ preventScroll: true });
    };
  }, [open]);
  if (!open) return null;
  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/30"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby={id}
        tabIndex={-1}
        className={`w-full max-w-[32rem] ${tall ? "h-[94dvh] max-h-[94dvh]" : "max-h-[85dvh]"} overflow-y-auto forest-sheet rounded-t-[24px] sm:rounded-[24px] bg-card p-5 pb-8`}
      >
        <div aria-hidden className="mx-auto mb-3 h-1 w-9 rounded-full bg-border" />
        <div className="mb-3 flex items-center justify-between">
          <h2 id={id} className={`text-[1.25rem] font-bold balanced-text${placeTitle ? " sheet-title-place" : ""}`}>
            {title}
          </h2>
          <button
            type="button"
            aria-label={t("conditions.close")}
            className="h-11 w-11 rounded-full border border-input-border text-primary"
            onClick={onClose}
          >
            ×
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}
