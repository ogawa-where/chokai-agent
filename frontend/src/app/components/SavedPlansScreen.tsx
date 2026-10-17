// マイプラン（/my-plans。spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §5.1）。
//
// 登録したプランの一覧（サーバの並び＝登録の新しい順）。1行は題（日付・地域）・登録日時・
// 3枠までの体験名。開くと登録時の snapshot の payload をそのまま PlanPanel（readOnly）で描く
// （再計算しない。日付が過ぎていてもそのときのカードが出る。計画3 Review Focus 4）。
// 削除はその行の中で2段階（「削除」→「削除する」／「やめる」。confirm() は使わない）。
// 401 は onAuthError（App がログインへ戻す）、5xx・通信断は共通の1行と「もう一度試す」。
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Loader2 } from "lucide-react";

import { ApiError } from "../lib/api";
import { AuthError, UNAVAILABLE_MESSAGE } from "../lib/auth";
import {
  deleteSaved,
  getSaved,
  listSaved,
  type SavedDetail,
  type SavedSummary,
} from "../lib/savedPlans";
import { PlanPanel, type PlanControls } from "./PlanPanel";

type Load<T> =
  | { state: "loading" }
  | { state: "ready"; data: T }
  | { state: "failed"; message: string };

/** 失敗の1行。5xx・通信断は共通の文、ほか（404 など）はサーバの detail。 */
function failMessage(e: unknown): string {
  if (e instanceof ApiError && (e.status === 0 || e.status >= 500)) return UNAVAILABLE_MESSAGE;
  if (e instanceof Error) return e.message;
  return UNAVAILABLE_MESSAGE;
}

/** 登録日時（日本時間）。 */
function savedAtLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("ja-JP", {
    timeZone: "Asia/Tokyo",
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const noop = () => {};

export function SavedPlansScreen({
  onBack,
  onAuthError,
}: {
  /** 「チャットへ戻る」（App が / へ replace）。 */
  onBack: () => void;
  onAuthError: () => void;
}) {
  const [list, setList] = useState<Load<SavedSummary[]>>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [openId, setOpenId] = useState<number | null>(null);

  const fail = useCallback(
    (e: unknown): string | null => {
      if (e instanceof AuthError) {
        onAuthError();
        return null;
      }
      return failMessage(e);
    },
    [onAuthError],
  );

  useEffect(() => {
    let cancelled = false;
    setList({ state: "loading" });
    listSaved().then(
      (data) => {
        if (!cancelled) setList({ state: "ready", data });
      },
      (e: unknown) => {
        if (cancelled) return;
        const message = fail(e);
        if (message !== null) setList({ state: "failed", message });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [attempt, fail]);

  const removeRow = (id: number) =>
    setList((l) =>
      l.state === "ready" ? { state: "ready", data: l.data.filter((r) => r.id !== id) } : l,
    );

  if (openId !== null)
    return <SavedDetailView id={openId} onClose={() => setOpenId(null)} fail={fail} />;

  return (
    <div className="h-full flex flex-col bg-background" data-testid="saved-plans">
      <header className="flex items-center gap-2 px-2 h-14 shrink-0 border-b border-border">
        <button type="button" onClick={onBack} className="back-button">
          <ArrowLeft size={18} aria-hidden />
          チャットへ戻る
        </button>
        <span className="flex-1" />
        <h1 className="pr-3 text-foreground" style={{ fontSize: "16px" }}>
          マイプラン
        </h1>
      </header>
      <div className="flex-1 min-h-0 overflow-y-auto">
        <div className="mx-auto w-full max-w-[640px] px-4 py-4">
          {list.state === "loading" && (
            <p
              className="flex items-center gap-2 text-muted-foreground"
              style={{ fontSize: "14px" }}
              role="status"
            >
              <Loader2 size={16} className="animate-spin" aria-hidden />
              読み込み中…
            </p>
          )}
          {list.state === "failed" && (
            <Retry message={list.message} onRetry={() => setAttempt((n) => n + 1)} />
          )}
          {list.state === "ready" && list.data.length === 0 && (
            <p className="text-body" style={{ fontSize: "14px" }}>
              登録したプランはまだありません
            </p>
          )}
          {list.state === "ready" && list.data.length > 0 && (
            <ul className="flex flex-col gap-3">
              {list.data.map((row) => (
                <SavedRow
                  key={row.id}
                  row={row}
                  onOpen={() => setOpenId(row.id)}
                  onDeleted={() => removeRow(row.id)}
                  fail={fail}
                />
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

function Retry({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="flex flex-col items-start gap-3">
      <p role="alert" className="text-foreground" style={{ fontSize: "14px" }}>
        {message}
      </p>
      <button
        type="button"
        onClick={onRetry}
        className="rounded-full border border-border bg-card px-5 text-foreground"
        style={{ fontSize: "14px", minHeight: "44px" }}
      >
        もう一度試す
      </button>
    </div>
  );
}

/** 一覧の1行。押すと詳細、「削除」は行の中で2段階。 */
function SavedRow({
  row,
  onOpen,
  onDeleted,
  fail,
}: {
  row: SavedSummary;
  onOpen: () => void;
  onDeleted: () => void;
  fail: (e: unknown) => string | null;
}) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const doDelete = () => {
    setBusy(true);
    setError(null);
    deleteSaved(row.id).then(onDeleted, (e: unknown) => {
      setBusy(false);
      const message = fail(e);
      if (message !== null) setError(message);
    });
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
        <h2 className="plan-title" style={{ fontSize: "15px" }}>
          {row.title}
        </h2>
        <ul className="mt-1.5 flex flex-col gap-0.5">
          {row.slots_summary.slice(0, 3).map((line) => (
            <li
              key={line}
              className="text-body"
              style={{ fontSize: "13px" }}
              data-testid="saved-slot-line"
            >
              {line}
            </li>
          ))}
        </ul>
        <p className="mt-1.5 text-muted-foreground" style={{ fontSize: "12px" }}>
          {savedAtLabel(row.saved_at)} に登録
        </p>
      </button>
      <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
        {confirming ? (
          <>
            <span className="basis-full text-right text-body" style={{ fontSize: "13px" }}>
              このプランを削除しますか？
            </span>
            <button
              type="button"
              className="rounded-full border border-border px-4 text-foreground"
              style={{ fontSize: "13px", minHeight: "44px" }}
              onClick={() => setConfirming(false)}
              disabled={busy}
            >
              やめる
            </button>
            <button
              type="button"
              className="rounded-full border border-destructive bg-background px-4 text-destructive"
              style={{ fontSize: "13px", minHeight: "44px" }}
              onClick={doDelete}
              disabled={busy}
              aria-busy={busy}
            >
              削除する
            </button>
          </>
        ) : (
          <button
            type="button"
            className="rounded-full px-4 text-muted-foreground underline"
            style={{ fontSize: "13px", minHeight: "44px" }}
            onClick={() => setConfirming(true)}
          >
            削除
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-1 text-destructive" style={{ fontSize: "12px" }}>
          {error}
        </p>
      )}
    </li>
  );
}

/** 登録したプラン1件。payload をそのまま読み取り専用で描く。 */
function SavedDetailView({
  id,
  onClose,
  fail,
}: {
  id: number;
  onClose: () => void;
  fail: (e: unknown) => string | null;
}) {
  const [detail, setDetail] = useState<Load<SavedDetail>>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setDetail({ state: "loading" });
    getSaved(id).then(
      (data) => {
        if (!cancelled) setDetail({ state: "ready", data });
      },
      (e: unknown) => {
        if (cancelled) return;
        const message = fail(e);
        if (message !== null) setDetail({ state: "failed", message });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [id, attempt, fail]);

  const controls: PlanControls | null =
    detail.state === "ready"
      ? {
          plan: detail.data.payload,
          busy: false,
          error: null,
          canUndo: false,
          onAction: noop,
          onUndo: noop,
        }
      : null;

  return (
    <div className="saved-detail h-full flex flex-col bg-background" data-testid="saved-detail">
      <header className="flex items-center gap-2 px-2 h-14 shrink-0 border-b border-border">
        <button type="button" onClick={onClose} className="back-button">
          <ArrowLeft size={18} aria-hidden />
          一覧へ戻る
        </button>
        <span className="flex-1" />
        <span className="pr-3 text-muted-foreground" style={{ fontSize: "13px" }}>
          登録したプラン
        </span>
      </header>
      {detail.state === "loading" && (
        <p
          className="flex items-center gap-2 px-4 py-4 text-muted-foreground"
          style={{ fontSize: "14px" }}
          role="status"
        >
          <Loader2 size={16} className="animate-spin" aria-hidden />
          読み込み中…
        </p>
      )}
      {detail.state === "failed" && (
        <div className="px-4 py-4">
          <Retry message={detail.message} onRetry={() => setAttempt((n) => n + 1)} />
        </div>
      )}
      {controls && (
        <div className="flex-1 min-h-0 w-full mx-auto max-w-[720px]">
          <PlanPanel controls={controls} onClose={onClose} readOnly />
        </div>
      )}
    </div>
  );
}
