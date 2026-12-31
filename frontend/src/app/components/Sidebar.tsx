import { useEffect, useState } from "react";
import { listConversations as defaultListConversations, type ConversationItem } from "../lib/conversations";
import {
  getSaved as defaultGetSaved,
  listSaved as defaultListSaved,
  type SavedDetail,
  type SavedSummary,
} from "../lib/savedPlans";
import { SidebarConversationRows, SidebarSavedRows } from "./SidebarRows";
import { useLang } from "../lib/i18n";

// サイドバーは中立の面、現在の相談だけ少し濃い面で示す。
// 日付の境界は端末のタイムゾーンによらず日本時間に揃える。
const jstDay = (value: string | number) => Math.floor((new Date(value).getTime() + 9 * 3600_000) / 86400_000);

export function Sidebar({
  isAdmin = false,
  onAdmin,
  currentId,
  busy,
  refreshKey,
  onNew,
  onOpenConversation,
  onOpenSaved,
  onCurrentTitle,
  onAuthError,
  onSavedChanged,
  getSaved = defaultGetSaved,
  listConversations = defaultListConversations,
  listSaved = defaultListSaved,
}: {
  isAdmin?: boolean;
  onAdmin?: () => void;
  currentId: number | null;
  busy: boolean;
  refreshKey: number;
  onNew: () => void;
  onOpenConversation: (id: number) => void;
  onOpenSaved: (id: number) => void;
  onCurrentTitle?: (title: string) => void;
  /** セッション切れ（401）。ログイン画面へ戻す。 */
  onAuthError?: () => void;
  /** 登録したプランを削除・元に戻した（プランの「登録済み」の表示を戻すため）。 */
  onSavedChanged?: (snapshotId: number | null) => void;
  getSaved?: (id: number) => Promise<SavedDetail>;
  listConversations?: () => Promise<ConversationItem[]>;
  listSaved?: () => Promise<SavedSummary[]>;
}): JSX.Element {
  const { t } = useLang();
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [saved, setSaved] = useState<SavedSummary[]>([]);
  const [revision, setRevision] = useState(0);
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
    const timers = [4000, 12000, 30000].map((delay) =>
      window.setTimeout(() => {
        void listConversations()
          .then((rows) => {
            if (!cancelled) setConversations(rows);
          })
          .catch(() => {});
      }, delay),
    );
    return () => {
      cancelled = true;
      timers.forEach((timer) => window.clearTimeout(timer));
    };
  }, [refreshKey, revision, listConversations, listSaved]);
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
  const changed = () => setRevision((value) => value + 1);
  const rowClass = "w-full min-w-0 rounded-lg px-3 py-3 text-left text-base disabled:opacity-50 hover:bg-surface-soft";
  return (
    <nav
      aria-label={t("side.menu")}
      data-testid="sidebar"
      className="h-full w-[240px] max-w-full shrink-0 overflow-y-auto overflow-x-hidden bg-[var(--surface-soft)] p-3 text-foreground"
    >
      <p className="mb-5 text-sm font-bold font-sans">{t("app.name_short")}</p>
      <button
        type="button"
        data-testid="sidebar-new"
        disabled={busy}
        onClick={onNew}
        className={`${rowClass} sidebar-new`}
      >
        {t("side.new")}
      </button>
      {isAdmin && (
        <a
          href="/admin"
          className={`${rowClass} block min-h-11`}
          onClick={(e) => {
            if (onAdmin) {
              e.preventDefault();
              onAdmin();
            }
          }}
        >
          {t("admin.title")}
        </a>
      )}
      {failed && (
        <div>
          <p role="alert" className="p-3 text-sm">
            {t("side.load_failed")}
          </p>
          <button type="button" onClick={changed} className={`${rowClass} min-h-11`}>
            {t("side.retry")}
          </button>
        </div>
      )}
      <h2 className="mt-[18px] px-3 text-[0.875rem] tracking-[0] font-bold font-[family-name:var(--font-sans)]">
        {t("side.saved")}
      </h2>
      {loaded && !failed && saved.length === 0 && (
        <p className="p-3 text-sm text-muted-foreground">{t("side.saved_empty")}</p>
      )}
      <SidebarSavedRows
        saved={saved}
        busy={busy}
        onAuthError={onAuthError}
        onOpenSaved={onOpenSaved}
        onSavedChanged={onSavedChanged}
        getSaved={getSaved}
        changed={changed}
      />
      <SidebarConversationRows
        conversations={conversations}
        loaded={loaded}
        failed={failed}
        busy={busy}
        currentId={currentId}
        onAuthError={onAuthError}
        onOpenConversation={onOpenConversation}
        onNew={onNew}
        relativeDate={relativeDate}
        changed={changed}
      />
    </nav>
  );
}
