import { useEffect, useState } from "react";
import { listConversations as defaultListConversations, type ConversationItem } from "../lib/conversations";
import { listSaved as defaultListSaved, type SavedSummary } from "../lib/savedPlans";
import { dateLabel } from "../lib/plan";
import { useLang } from "../lib/i18n";

// サイドバーは中立の面、現在の相談だけ少し濃い面で示す。
// 日付の境界は端末のタイムゾーンによらず日本時間に揃える。
const jstDay = (value: string | number) => Math.floor((new Date(value).getTime() + 9 * 3600_000) / 86400_000);

export function Sidebar({
  isAdmin = false, onAdmin, currentId, busy, refreshKey, onNew, onOpenConversation, onOpenSaved, onCurrentTitle,
  listConversations = defaultListConversations, listSaved = defaultListSaved,
}: {
  isAdmin?: boolean; onAdmin?: () => void;
  currentId: number | null; busy: boolean; refreshKey: number;
  onNew: () => void; onOpenConversation: (id: number) => void; onOpenSaved: (id: number) => void;
  onCurrentTitle?: (title: string) => void;
  listConversations?: () => Promise<ConversationItem[]>;
  listSaved?: () => Promise<SavedSummary[]>;
}): JSX.Element {
  const { t, lang } = useLang();
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [saved, setSaved] = useState<SavedSummary[]>([]);
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    let cancelled = false;
    setFailed(false);
    setLoaded(false);
    // 古い取得結果が、新しい再取得の結果を上書きしないようにする。
    void Promise.allSettled([listConversations(), listSaved()]).then(([c, s]) => {
      if (cancelled) return;
      setConversations(c.status === "fulfilled" ? c.value : []);
      setSaved(s.status === "fulfilled" ? s.value : []);
      setFailed(c.status === "rejected" || s.status === "rejected");
      setLoaded(true);
    });
    return () => { cancelled = true; };
  }, [refreshKey, listConversations, listSaved]);
  useEffect(() => {
    const current = conversations.find((item) => item.id === currentId);
    if (current) onCurrentTitle?.(current.title);
  }, [conversations, currentId, onCurrentTitle]);
  const relativeDate = (value: string) => {
    const difference = jstDay(Date.now()) - jstDay(value);
    if (difference === 0) return t("side.today");
    if (difference === 1) return t("side.yesterday");
    const date = new Date(jstDay(value) * 86400_000);
    return `${date.getUTCMonth() + 1}/${date.getUTCDate()}`;
  };
  const savedTitle = (item: SavedSummary) => {
    if (!item.date || !item.area) return item.title;
    const date = new Date(`${item.date}T00:00:00Z`);
    const day = date.getUTCDay();
    const prefix = `${date.getUTCMonth() + 1}/${date.getUTCDate()}`;
    return lang === "ja"
      ? `${prefix}（${"日月火水木金土"[day]}） ${item.area.name}`
      : `${dateLabel({ date: item.date, weekday_ja: null })} ${item.area.name}`;
  };
  const rowClass = "w-full min-w-0 rounded-lg px-3 py-3 text-left text-base disabled:opacity-50 hover:bg-surface-soft";
  return (
    <nav aria-label={t("side.menu")} data-testid="sidebar" className="h-full w-[240px] max-w-full shrink-0 overflow-y-auto overflow-x-hidden bg-[var(--surface-soft)] p-3 text-foreground">
      <p className="mb-5 text-sm font-bold font-sans">{t("app.name_short")}</p>
      <button type="button" data-testid="sidebar-new" disabled={busy} onClick={onNew} className={`${rowClass} sidebar-new`}>{t("side.new")}</button>
      {isAdmin && <a href="/admin" className={`${rowClass} block min-h-11`} onClick={(e) => { if (onAdmin) { e.preventDefault(); onAdmin(); } }}>{t("admin.title")}</a>}
      {failed && <p role="alert" className="p-3 text-sm">{t("side.load_failed")}</p>}
      <h2 className="mt-[18px] px-3 text-[14px] tracking-[0] font-bold font-[family-name:var(--font-sans)]">{t("side.saved")}</h2>
      {loaded && !failed && saved.length === 0 && <p className="p-3 text-sm text-muted-foreground">{t("side.saved_empty")}</p>}
      {saved.map((item) => <button type="button" key={item.id} data-testid="sidebar-saved-row" disabled={busy} onClick={() => onOpenSaved(item.id)} className={rowClass}>
        <span className="block truncate">{savedTitle(item)}</span>
        <span className="block truncate text-sm text-muted-foreground">{item.slots_summary.join(" → ")}</span>
      </button>)}
      <h2 className="mt-[18px] px-3 text-[14px] tracking-[0] font-bold font-[family-name:var(--font-sans)]">{t("side.past")}</h2>
      {loaded && !failed && conversations.length === 0 && <p className="p-3 text-sm text-muted-foreground">{t("side.past_empty")}</p>}
      {conversations.map((item) => <button type="button" key={item.id} data-testid="sidebar-conv-row" aria-current={item.id === currentId ? "true" : undefined} disabled={busy} onClick={() => onOpenConversation(item.id)} className={`${rowClass} ${item.id === currentId ? "sidebar-current font-bold" : ""}`}>
        <span className="flex min-w-0"><span className="truncate">{item.title}</span>{item.title.length >= 30 && <span aria-hidden="true" className="shrink-0">…</span>}</span>
        <span className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">{relativeDate(item.last_at)}{item.has_plan && <span className="rounded-full border border-border bg-card px-1">{t("side.has_plan")}</span>}</span>
      </button>)}
    </nav>
  );
}
