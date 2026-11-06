import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { useLang } from "../lib/i18n";

interface Deletion { id: number; undo: () => Promise<void> }
let nextId = 0;
let deletions: Deletion[] = [];
const listeners = new Set<() => void>();
const notify = () => listeners.forEach(fn => fn());
const dismiss = (id: number) => { deletions = deletions.filter(d => d.id !== id); notify(); };
export function showDeleted(undo: () => Promise<void>) {
  deletions = [...deletions, { id: ++nextId, undo }];
  notify();
}
function DeleteToast({ deletion }: { deletion: Deletion }) {
  const { t } = useLang();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(false);
  const running = useRef(false);
  useEffect(() => {
    if (pending || error) return;
    const timer = window.setTimeout(() => dismiss(deletion.id), 8000);
    return () => window.clearTimeout(timer);
  }, [deletion.id, pending, error]);
  return <div role="status" className="flex min-h-11 flex-wrap items-center gap-x-4 rounded-xl border border-border bg-card px-4 text-sm text-foreground">
    <span>{t(error ? "side.load_failed" : "delete.done")}</span>
    <button type="button" disabled={pending} className="min-h-11 min-w-11 text-primary underline" onClick={async () => {
      if (running.current) return;
      running.current = true;
      setPending(true); setError(false);
      try { await deletion.undo(); dismiss(deletion.id); }
      catch { setError(true); }
      finally { running.current = false; setPending(false); }
    }}>{t("delete.undo")}</button>
    {error && <button type="button" className="min-h-11 min-w-11" onClick={() => dismiss(deletion.id)}>{t("plan.close")}</button>}
  </div>;
}
export function DeleteToasts() {
  const items = useSyncExternalStore(fn => { listeners.add(fn); return () => { listeners.delete(fn); }; }, () => deletions);
  return createPortal(<div className="fixed inset-x-4 bottom-4 z-[150] mx-auto flex w-auto max-w-md flex-col gap-2">
    {items.map(item => <DeleteToast key={item.id} deletion={item} />)}
  </div>, document.body);
}
