import { useEffect, useState } from "react";
import { listConversations as defaultListConversations, type ConversationItem } from "../lib/conversations";
import {
  getSaved as defaultGetSaved,
  listSaved as defaultListSaved,
  type SavedDetail,
  type SavedSummary,
} from "../lib/savedPlans";
import { SidebarActions, SidebarConversationRows, SidebarSavedHeader, SidebarSavedRows } from "./SidebarRows";
import { useLang, type TKey } from "../lib/i18n";

// 会話の一覧を、4・12・30 秒後に取り直す（timer の番号を返す）。
function scheduleConversationRefresh(
  listConversations: () => Promise<ConversationItem[]>,
  setConversations: (rows: ConversationItem[]) => void,
  isCancelled: () => boolean,
): number[] {
  return [4000, 12000, 30000].map((delay) =>
    window.setTimeout(() => {
      void listConversations()
        .then((rows) => {
          if (!isCancelled()) setConversations(rows);
        })
        .catch(() => {});
    }, delay),
  );
}

// サイドバーは中立の面、現在の相談だけ少し濃い面で示す。
// 日付の境界は端末のタイムゾーンによらず日本時間に揃える。
const jstDay = (value: string | number) => Math.floor((new Date(value).getTime() + 9 * 3600_000) / 86400_000);

// 今日・昨日・それ以前（月/日）のどれで表すか。
const relativeDateLabel = (value: string, t: (key: TKey) => string) => {
  const difference = jstDay(Date.now()) - jstDay(value);
  if (difference === 0) return t("side.today");
  if (difference === 1) return t("side.yesterday");
  const date = new Date(jstDay(value) * 86400_000);
  return `${date.getUTCMonth() + 1}/${date.getUTCDate()}`;
};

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
    const timers = scheduleConversationRefresh(listConversations, setConversations, () => cancelled);
    return () => {
      cancelled = true;
      timers.forEach((timer) => window.clearTimeout(timer));
    };
  }, [refreshKey, revision, listConversations, listSaved]);
  useEffect(() => {
    const current = conversations.find((item) => item.id === currentId);
    if (current) onCurrentTitle?.(current.title);
  }, [conversations, currentId, onCurrentTitle]);
  const relativeDate = (value: string) => relativeDateLabel(value, t);
  const changed = () => setRevision((value) => value + 1);
  return (
    <nav
      aria-label={t("side.menu")}
      data-testid="sidebar"
      className="h-full w-[240px] max-w-full shrink-0 overflow-y-auto overflow-x-hidden bg-[var(--surface-soft)] p-3 text-foreground"
    >
      <p className="mb-5 text-sm font-bold font-sans">{t("app.name_short")}</p>
      <SidebarActions busy={busy} isAdmin={isAdmin} failed={failed} onNew={onNew} onAdmin={onAdmin} onRetry={changed} />
      <SidebarSavedHeader loaded={loaded} failed={failed} empty={saved.length === 0} />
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
