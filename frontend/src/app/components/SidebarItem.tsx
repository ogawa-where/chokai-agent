import { useEffect, useRef, useState, useId, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useLang } from "../lib/i18n";

export function SidebarItem({ title, busy, active, pinned, saved, testId, children, onOpen, onRename, onPin, onDelete }: {
  title: string; busy: boolean; active?: boolean; pinned?: boolean; saved?: boolean; testId: string;
  children: ReactNode; onOpen: () => void; onRename: (title: string) => Promise<void>;
  onPin?: () => Promise<void>; onDelete: () => Promise<void>;
}) {
  const { t } = useLang();
  const dialogId = useId();
  const [menu, setMenu] = useState<{ top: number; left: number } | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(title);
  const [confirm, setConfirm] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const cancelled = useRef(false);
  const run = async (action: () => Promise<void>) => {
    setPending(true); setError(false);
    try { await action(); setConfirm(false); } catch { setError(true); }
    finally { setPending(false); }
  };
  useEffect(() => { if (editing) { input.current?.focus(); input.current?.select(); } }, [editing]);
  useEffect(() => {
    if (!menu) return;
    popup.current?.querySelector<HTMLButtonElement>("button")?.focus();
    const close = (event: PointerEvent) => { if (!popup.current?.contains(event.target as Node) && !trigger.current?.contains(event.target as Node)) setMenu(null); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); setMenu(null); trigger.current?.focus(); } };
    document.addEventListener("pointerdown", close); document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", escape); };
  }, [menu]);
  useEffect(() => { if (confirm) dialog.current?.showModal(); }, [confirm]);
  const save = () => {
    setEditing(false);
    const value = draft.trim();
    if (!cancelled.current && value && value !== title) void run(() => onRename(value));
  };
  return <div className={`group relative flex min-w-0 items-center rounded-lg hover:bg-surface-soft ${active ? "sidebar-current font-bold" : ""}`}>
    {editing ? <input ref={input} aria-label={t("side.rename")} value={draft} maxLength={40} className="my-3 min-w-0 w-full rounded-lg border p-2" onChange={(e) => setDraft(e.target.value)} onBlur={save}
      onKeyDown={(e) => { if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return; if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancelled.current = true; setEditing(false); trigger.current?.focus(); } if (e.key === "Enter") input.current?.blur(); }} /> :
      <button type="button" data-testid={testId} disabled={busy || pending} aria-current={active ? "true" : undefined} onClick={onOpen} className="min-w-0 flex-1 px-3 py-3 text-left text-base disabled:opacity-50">
        <span className="block truncate">{title}</span><span className="block truncate text-sm text-muted-foreground">{children}</span>
      </button>}
    <button ref={trigger} type="button" aria-label={t("side.item_menu", { name: title })} aria-haspopup="menu" aria-expanded={!!menu} disabled={busy || pending}
      className={`sidebar-dots h-11 w-11 shrink-0 rounded-lg ${menu ? "opacity-100" : ""}`} onClick={() => {
        if (menu) { setMenu(null); return; }
        const rect = trigger.current!.getBoundingClientRect();
        setMenu({ left: Math.max(8, Math.min(rect.right - 192, window.innerWidth - 200)), top: Math.max(8, Math.min(rect.bottom, window.innerHeight - 160)) });
      }}><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" className="mx-auto"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg></button>
    {error && <span role="alert" className="text-sm">{t("side.load_failed")}</span>}
    {menu && createPortal(<div ref={popup} role="menu" aria-label={t("side.item_menu", { name: title })} className="fixed z-[100] w-48 max-h-[calc(100dvh-16px)] overflow-y-auto rounded-lg border border-border bg-card p-1" style={menu}
      onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setMenu(null); trigger.current?.focus(); } if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Home" || e.key === "End") {
        e.preventDefault(); const items = Array.from(popup.current!.querySelectorAll("button")); const index = items.indexOf(document.activeElement as HTMLButtonElement);
        items[e.key === "Home" ? 0 : e.key === "End" ? items.length - 1 : (index + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length].focus();
      } if (e.key === "Tab") setMenu(null); }}>
      {onPin && <button role="menuitem" className="block min-h-11 w-full px-3 text-left" onClick={() => { setMenu(null); void run(onPin); }}>{t(pinned ? "side.unpin" : "side.pin")}</button>}
      <button role="menuitem" className="block min-h-11 w-full px-3 text-left" onClick={() => { setMenu(null); setDraft(title); cancelled.current = false; setEditing(true); }}>{t("side.rename")}</button>
      <button role="menuitem" className="block min-h-11 w-full px-3 text-left text-delete-text" onClick={() => { setMenu(null); setConfirm(true); }}>{t("side.delete")}</button>
    </div>, document.body)}
    {confirm && createPortal(<dialog ref={dialog} aria-labelledby={dialogId} onCancel={() => setConfirm(false)} onClose={() => { setConfirm(false); trigger.current?.focus(); }} className="m-auto w-[min(400px,calc(100vw-32px))] rounded-xl bg-card p-6 text-foreground backdrop:bg-black/30">
      <h2 id={dialogId} className="font-bold">{t(saved ? "side.delete_saved" : "side.delete_conv")}</h2>
      {!saved && <p className="my-4">{t("side.delete_note")}</p>}
      {error && <p role="alert">{t("side.load_failed")}</p>}
      <div className="mt-4 flex justify-end gap-3"><button autoFocus disabled={pending} className="min-h-11 px-3" onClick={() => setConfirm(false)}>{t("side.cancel")}</button>
      <button disabled={pending} className="min-h-11 px-3 text-delete-text" onClick={() => void run(onDelete)}>{t("side.delete")}</button></div>
    </dialog>, document.body)}
  </div>;
}
