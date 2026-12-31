import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLang } from "../lib/i18n";
import { dismissToast as dismiss, useToasts, type Toast } from "../lib/toasts";

function DeleteToast({ deletion }: { deletion: Toast }) {
  const { t } = useLang();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(false);
  const running = useRef(false);
  useEffect(() => {
    if (pending || error) return;
    const timer = window.setTimeout(() => dismiss(deletion.id), 8000);
    return () => window.clearTimeout(timer);
  }, [deletion.id, pending, error]);
  return (
    <div
      role="status"
      className="flex min-h-11 w-full flex-wrap items-center justify-between gap-x-4 rounded-xl border border-border bg-card px-4 py-2 text-sm text-foreground"
    >
      <span>{t(error ? "side.load_failed" : (deletion.messageKey ?? "delete.done"))}</span>
      {deletion.undo && (
        <button
          type="button"
          disabled={pending}
          className="min-h-11 min-w-11 text-primary underline"
          onClick={() => {
            void (async () => {
              if (running.current) return;
              running.current = true;
              setPending(true);
              setError(false);
              try {
                await deletion.undo?.();
                dismiss(deletion.id);
              } catch {
                setError(true);
              } finally {
                running.current = false;
                setPending(false);
              }
            })();
          }}
        >
          {t("delete.undo")}
        </button>
      )}
      {error && deletion.undo && (
        <button type="button" className="min-h-11 min-w-11" onClick={() => dismiss(deletion.id)}>
          {t("plan.close")}
        </button>
      )}
    </div>
  );
}
export function DeleteToasts() {
  const items = useToasts();
  // 外枠は左右 16px を残して全幅（PC はサイドバー 240px の右側）。中身が最大幅 28rem で中央に並ぶ。
  // 入力欄に重ならないよう、下端から 7rem 上げる。
  return createPortal(
    <div className="pointer-events-none fixed inset-x-4 bottom-28 z-[150] flex flex-col items-center gap-2 lg:left-[calc(240px+1rem)]">
      {items.map((item) => (
        <div key={item.id} className="pointer-events-auto w-full max-w-[28rem]">
          <DeleteToast deletion={item} />
        </div>
      ))}
    </div>,
    document.body,
  );
}
