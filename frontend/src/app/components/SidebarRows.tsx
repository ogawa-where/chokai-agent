import { changeSidebarItem, type ConversationItem } from "../lib/conversations";
import type { SavedDetail, SavedSummary } from "../lib/savedPlans";
import { showDeleted } from "../lib/toasts";
import { useLang } from "../lib/i18n";
import { SidebarItem } from "./SidebarItem";

// サイドバーの「登録したプラン」の行を並べる。
export function SidebarSavedRows({
  saved,
  busy,
  onAuthError,
  onOpenSaved,
  onSavedChanged,
  getSaved,
  changed,
}: {
  saved: SavedSummary[];
  busy: boolean;
  onAuthError?: () => void;
  onOpenSaved: (id: number) => void;
  onSavedChanged?: (snapshotId: number | null) => void;
  getSaved: (id: number) => Promise<SavedDetail>;
  changed: () => void;
}): JSX.Element {
  return (
    <>
      {saved.map((item) => (
        <SidebarItem
          key={item.id}
          title={item.title}
          busy={busy}
          saved
          onAuthError={onAuthError}
          testId="sidebar-saved-row"
          onOpen={() => onOpenSaved(item.id)}
          onRename={async (title) => {
            await changeSidebarItem(`/plans/saved/${item.id}`, "PATCH", { title });
            changed();
          }}
          onDelete={async () => {
            // 消す前に、どの snapshot の登録かを控える（消したあとは読めない。分からなければ null）
            const snapshotId = await getSaved(item.id)
              .then((d) => d.snapshot_id)
              .catch(() => null);
            await changeSidebarItem(`/plans/saved/${item.id}`, "DELETE");
            onSavedChanged?.(snapshotId);
            showDeleted(async () => {
              await changeSidebarItem(`/plans/saved/${item.id}`, "PATCH", { restore: true });
              onSavedChanged?.(snapshotId);
              changed();
            });
            changed();
          }}
        >
          {item.slots_summary.join(" → ")}
        </SidebarItem>
      ))}
    </>
  );
}

// サイドバーの「固定」「これまでの相談」の見出しと行を並べる。
export function SidebarConversationRows({
  conversations,
  loaded,
  failed,
  busy,
  currentId,
  onAuthError,
  onOpenConversation,
  onNew,
  relativeDate,
  changed,
}: {
  conversations: ConversationItem[];
  loaded: boolean;
  failed: boolean;
  busy: boolean;
  currentId: number | null;
  onAuthError?: () => void;
  onOpenConversation: (id: number) => void;
  onNew: () => void;
  relativeDate: (value: string) => string;
  changed: () => void;
}): JSX.Element {
  const { t } = useLang();
  return (
    <>
      {[true, false].map((pinned) => (
        <div key={String(pinned)}>
          {(!pinned || conversations.some((item) => item.pinned)) && (
            <h2 className="mt-[18px] px-3 text-[0.875rem] tracking-[0] font-bold font-[family-name:var(--font-sans)]">
              {t(pinned ? "side.pinned" : "side.past")}
            </h2>
          )}
          {!pinned && loaded && !failed && conversations.length === 0 && (
            <p className="p-3 text-sm text-muted-foreground">{t("side.past_empty")}</p>
          )}
          {conversations
            .filter((item) => !!item.pinned === pinned)
            .map((item) => (
              <SidebarItem
                key={item.id}
                testId="sidebar-conv-row"
                onAuthError={onAuthError}
                title={item.title}
                busy={busy}
                active={item.id === currentId}
                pinned={item.pinned}
                onOpen={() => onOpenConversation(item.id)}
                onRename={async (title) => {
                  await changeSidebarItem(`/conversations/${item.id}`, "PATCH", { title });
                  changed();
                }}
                onPin={async () => {
                  await changeSidebarItem(`/conversations/${item.id}`, "PATCH", { pinned: !item.pinned });
                  changed();
                }}
                onDelete={async () => {
                  await changeSidebarItem(`/conversations/${item.id}`, "DELETE");
                  showDeleted(async () => {
                    await changeSidebarItem(`/conversations/${item.id}`, "PATCH", { restore: true });
                    changed();
                  });
                  changed();
                  if (item.id === currentId) onNew();
                }}
              >
                {relativeDate(item.last_at)}
                {item.has_plan && (
                  <>
                    <span aria-hidden="true" className="ml-1">
                      ·
                    </span>
                    <span className="ml-1 rounded-full border border-border bg-card px-1">{t("side.has_plan")}</span>
                  </>
                )}
              </SidebarItem>
            ))}
        </div>
      ))}
    </>
  );
}

const rowClass = "w-full min-w-0 rounded-lg px-3 py-3 text-left text-base disabled:opacity-50 hover:bg-surface-soft";

// サイドバーの上の「新しい相談」「管理」と、読み込み失敗の知らせ。
export function SidebarActions({
  busy,
  isAdmin,
  failed,
  onNew,
  onAdmin,
  onRetry,
}: {
  busy: boolean;
  isAdmin: boolean;
  failed: boolean;
  onNew: () => void;
  onAdmin?: () => void;
  onRetry: () => void;
}): JSX.Element {
  const { t } = useLang();
  return (
    <>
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
          <button type="button" onClick={onRetry} className={`${rowClass} min-h-11`}>
            {t("side.retry")}
          </button>
        </div>
      )}
    </>
  );
}

// 「登録したプラン」の見出しと、空のときの一文。
export function SidebarSavedHeader({
  loaded,
  failed,
  empty,
}: {
  loaded: boolean;
  failed: boolean;
  empty: boolean;
}): JSX.Element {
  const { t } = useLang();
  return (
    <>
      <h2 className="mt-[18px] px-3 text-[0.875rem] tracking-[0] font-bold font-[family-name:var(--font-sans)]">
        {t("side.saved")}
      </h2>
      {loaded && !failed && empty && <p className="p-3 text-sm text-muted-foreground">{t("side.saved_empty")}</p>}
    </>
  );
}
