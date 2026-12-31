import { Loader2 } from "lucide-react";
import { useState } from "react";

import { changeSidebarItem } from "../lib/conversations";
import { getLang, useLang } from "../lib/i18n";
import { deleteSaved, type SavedSummary } from "../lib/savedPlans";
import { showDeleted } from "../lib/toasts";
import { isNotFound } from "./savedPlansHelpers";

export type Load<T> = { state: "loading" } | { state: "ready"; data: T } | { state: "failed"; message: string };

/** 登録日時（日本時間。英語は en-US の並び）。 */
function savedAtLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(getLang() === "en" ? "en-US" : "ja-JP", {
    timeZone: "Asia/Tokyo",
    month: getLang() === "en" ? "short" : "numeric",
    day: "numeric",
    hour: getLang() === "en" ? "numeric" : "2-digit",
    minute: "2-digit",
  });
}

// マイプランの一覧の中身（通知・読み込み中・失敗・空・行の並び）。
export function SavedListContent({
  list,
  notice,
  onBack,
  onRetry,
  onOpen,
  onDeleted,
  fail,
}: {
  list: Load<SavedSummary[]>;
  notice: string | null;
  onBack: () => void;
  onRetry: () => void;
  onOpen: (id: number) => void;
  onDeleted: (id: number) => void;
  fail: (e: unknown) => string | null;
}): JSX.Element {
  const { t } = useLang();
  return (
    <>
      {notice && (
        <p role="status" className="mb-3 text-foreground" style={{ fontSize: "0.875rem" }}>
          {notice}
        </p>
      )}
      {list.state === "loading" && (
        <p className="flex items-center gap-2 text-muted-foreground" style={{ fontSize: "0.875rem" }} role="status">
          <Loader2 size={16} className="animate-spin" aria-hidden />
          {t("app.loading")}
        </p>
      )}
      {list.state === "failed" && <Retry message={list.message} onRetry={onRetry} />}
      {list.state === "ready" && list.data.length === 0 && (
        <div>
          <p className="text-body" style={{ fontSize: "0.875rem" }}>
            {t("saved.empty")}
          </p>
          <button
            type="button"
            onClick={onBack}
            className="mt-3 min-h-11 rounded-lg border border-primary px-5 text-sm text-primary"
          >
            {t("saved.start")}
          </button>
        </div>
      )}
      {list.state === "ready" && list.data.length > 0 && (
        <ul className="flex flex-col gap-0">
          {list.data.map((row) => (
            <SavedRow
              key={row.id}
              row={row}
              onOpen={() => onOpen(row.id)}
              onDeleted={() => onDeleted(row.id)}
              onRestored={onRetry}
              fail={fail}
            />
          ))}
        </ul>
      )}
    </>
  );
}

export function Retry({ message, onRetry }: { message: string; onRetry: () => void }) {
  const { t } = useLang();
  return (
    <div className="flex flex-col items-start gap-3">
      <p role="alert" className="text-foreground" style={{ fontSize: "0.875rem" }}>
        {message}
      </p>
      <button
        type="button"
        onClick={onRetry}
        className="rounded-[12px] border border-primary bg-card px-5 text-primary"
        style={{ fontSize: "0.875rem", minHeight: "44px" }}
      >
        {t("app.retry")}
      </button>
    </div>
  );
}

/** 一覧の1行。押すと詳細、「削除」の後は通知から元に戻す。 */
function SavedRow({
  row,
  onOpen,
  onDeleted,
  onRestored,
  fail,
}: {
  row: SavedSummary;
  onOpen: () => void;
  onDeleted: () => void;
  onRestored: () => void;
  fail: (e: unknown) => string | null;
}) {
  const { t } = useLang();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const doDelete = () => {
    setBusy(true);
    setError(null);
    deleteSaved(row.id).then(
      () => {
        showDeleted(async () => {
          await changeSidebarItem(`/plans/saved/${row.id}`, "PATCH", { restore: true });
          onRestored();
        });
        onDeleted();
      },
      (e: unknown) => {
        // 404 は別の端末で削除済み。消えたものとして扱う。
        if (isNotFound(e)) {
          onDeleted();
          return;
        }
        setBusy(false);
        const message = fail(e);
        if (message !== null) setError(message);
      },
    );
  };

  return (
    <li className="summary-card" data-testid="saved-row">
      <button
        type="button"
        className="block w-full text-left"
        style={{ minHeight: "44px" }}
        onClick={onOpen}
        data-testid="saved-open"
      >
        <h2 className="plan-title" style={{ fontSize: "1rem" }}>
          {row.title}
        </h2>
        <ul className="mt-1.5 flex flex-col gap-0.5">
          {row.slots_summary.map((line) => (
            <li key={line} className="text-body" style={{ fontSize: "0.875rem" }} data-testid="saved-slot-line">
              {line}
            </li>
          ))}
        </ul>
        <p className="mt-1.5 text-muted-foreground" style={{ fontSize: "0.875rem" }}>
          {t("saved.at", { at: savedAtLabel(row.saved_at) })}
        </p>
      </button>
      <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
        <button
          type="button"
          disabled={busy}
          aria-busy={busy}
          className="min-h-11 px-4 text-sm text-muted-foreground underline"
          onClick={doDelete}
        >
          {t("saved.delete")}
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-1 text-destructive" style={{ fontSize: "0.875rem" }}>
          {error}
        </p>
      )}
    </li>
  );
}

// マイプランの一覧の見出し（チャットへ戻るボタンと題）。
export function SavedListHeader({ onBack }: { onBack: () => void }): JSX.Element {
  const { t } = useLang();
  return (
    <header className="flex items-center gap-2 px-2 h-14 shrink-0 border-b border-border">
      <button type="button" onClick={onBack} className="back-button">
        {t("saved.back_to_chat")}
      </button>
      <span className="flex-1" />
      <h1 className="pr-3 font-sans text-foreground" style={{ fontSize: "1rem" }}>
        {t("saved.title")}
      </h1>
    </header>
  );
}
