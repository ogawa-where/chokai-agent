// 登録した題名はゴシック、操作は角丸と輪郭で示す。
// マイプラン（/my-plans。spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §5.1）。
//
// 登録したプランの一覧（サーバの並び＝登録の新しい順）。1行は題（日付・地域）・登録日時・
// 保存時の行程の名前。開くと登録時の snapshot の payload をそのまま PlanPanel（readOnly）で描く
// （再計算しない。日付が過ぎていてもそのときのカードが出る。計画3 Review Focus 4）。
// 削除はその行の中で2段階（「削除」→「削除する」／「やめる」。confirm() は使わない）。
// 401 は onAuthError（App がログインへ戻す）、5xx・通信断は共通の1行と「もう一度試す」。
// 詳細は /my-plans/{id}（一覧から push。ブラウザの「戻る」で一覧へ戻る。計画3 最終レビュー M3）。
// 「一覧へ戻る」は一覧から push で来たなら history.back()、URL を直接開いたなら /my-plans へ replace
// （履歴に一覧を2つ積まない）。別の端末で削除済み（詳細・削除の 404）は一覧へ戻してその行を消す（M5）。
import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";

import { ApiError } from "../lib/api";
import { AuthError, unavailableMessage } from "../lib/auth";
import { getLang, t, useLang } from "../lib/i18n";
import {
  deleteSaved,
  getSaved,
  listSaved,
  type SavedDetail,
  type SavedSummary,
} from "../lib/savedPlans";
import { useRoute } from "../lib/useRoute";
import { PlanPanel, type PlanControls } from "./PlanPanel";

const LIST_PATH = "/my-plans";
/** 削除済みのプランを開こうとしたとき（別の端末で削除。M5）の1行。今の言語で作る。 */
const goneMessage = (): string => t("saved.gone");

/** /my-plans/{id} の id。一覧（/my-plans）なら null。 */
function detailIdOf(path: string): number | null {
  const m = path.match(/^\/my-plans\/(\d+)$/);
  return m ? Number(m[1]) : null;
}

/** 404（他人の id・削除済み）。 */
function isNotFound(e: unknown): boolean {
  return e instanceof ApiError && e.status === 404;
}

type Load<T> =
  | { state: "loading" }
  | { state: "ready"; data: T }
  | { state: "failed"; message: string };

/** 失敗の1行。5xx・通信断は共通の文、ほか（404 など）はサーバの detail。 */
function failMessage(e: unknown): string {
  if (e instanceof ApiError && (e.status === 0 || e.status >= 500)) return unavailableMessage();
  if (e instanceof Error) return e.message;
  return unavailableMessage();
}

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

const noop = () => {};

export function SavedPlansScreen({
  onBack,
  onAuthError,
  enteredFromChat = false,
}: {
  /** 「チャットへ戻る」（App がチャットから push で来たなら history.back()、ほかは / へ replace）。 */
  onBack: () => void;
  /** サイドバーから詳細を開いたときは、元のチャットへ直接戻す。 */
  enteredFromChat?: boolean;
  onAuthError: () => void;
}) {
  const { t } = useLang();
  const [list, setList] = useState<Load<SavedSummary[]>>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const { path, navigate } = useRoute();
  const openId = detailIdOf(path);
  // 詳細へ一覧から push で来たか（「一覧へ戻る」を history.back() にするか）。
  const detailPushedRef = useRef(false);
  // 一覧の上に出す1行（削除済みのプランを開いた。M5）。
  const [notice, setNotice] = useState<string | null>(null);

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

  const openDetail = (id: number) => {
    setNotice(null);
    detailPushedRef.current = true;
    navigate(`${LIST_PATH}/${id}`);
  };
  const closeDetail = () => {
    if (detailPushedRef.current) {
      detailPushedRef.current = false;
      window.history.back();
    } else navigate(LIST_PATH, { replace: true });
  };
  const onGone = (id: number) => {
    removeRow(id);
    setNotice(goneMessage());
    closeDetail();
  };

  if (openId !== null)
    return (
      <SavedDetailView
        id={openId}
        onClose={enteredFromChat ? onBack : closeDetail}
        backToChat={enteredFromChat}
        onGone={() => onGone(openId)}
        fail={fail}
      />
    );

  return (
    <div className="h-full flex flex-col bg-background" data-testid="saved-plans">
      <header className="flex items-center gap-2 px-2 h-14 shrink-0 border-b border-border">
        <button type="button" onClick={onBack} className="back-button">

          {t("saved.back_to_chat")}
        </button>
        <span className="flex-1" />
        <h1 className="pr-3 font-sans text-foreground" style={{ fontSize: "16px" }}>
          {t("saved.title")}
        </h1>
      </header>
      <div className="flex-1 min-h-0 overflow-y-auto">
        <div className="mx-auto w-full max-w-[640px] px-4 py-4">
          {notice && (
            <p role="status" className="mb-3 text-foreground" style={{ fontSize: "14px" }}>
              {notice}
            </p>
          )}
          {list.state === "loading" && (
            <p
              className="flex items-center gap-2 text-muted-foreground"
              style={{ fontSize: "14px" }}
              role="status"
            >
              <Loader2 size={16} className="animate-spin" aria-hidden />
              {t("app.loading")}
            </p>
          )}
          {list.state === "failed" && (
            <Retry message={list.message} onRetry={() => setAttempt((n) => n + 1)} />
          )}
          {list.state === "ready" && list.data.length === 0 && (
            <div>
              <p className="text-body" style={{ fontSize: "14px" }}>{t("saved.empty")}</p>
              <button type="button" onClick={onBack} className="mt-3 min-h-11 rounded-lg border border-primary px-5 text-sm text-primary">{t("saved.start")}</button>
            </div>
          )}
          {list.state === "ready" && list.data.length > 0 && (
            <ul className="flex flex-col gap-0">
              {list.data.map((row) => (
                <SavedRow
                  key={row.id}
                  row={row}
                  onOpen={() => openDetail(row.id)}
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
  const { t } = useLang();
  return (
    <div className="flex flex-col items-start gap-3">
      <p role="alert" className="text-foreground" style={{ fontSize: "14px" }}>
        {message}
      </p>
      <button
        type="button"
        onClick={onRetry}
        className="rounded-[12px] border border-primary bg-card px-5 text-primary"
        style={{ fontSize: "14px", minHeight: "44px" }}
      >
        {t("app.retry")}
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
  const { t } = useLang();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const doDelete = () => {
    setBusy(true);
    setError(null);
    deleteSaved(row.id).then(onDeleted, (e: unknown) => {
      // 404 は別の端末で削除済み。消えたものとして扱う（M5）。
      if (isNotFound(e)) {
        onDeleted();
        return;
      }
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
        <h2 className="plan-title" style={{ fontSize: "16px" }}>
          {row.title}
        </h2>
        <ul className="mt-1.5 flex flex-col gap-0.5">
          {row.slots_summary.map((line) => (
            <li
              key={line}
              className="text-body"
              style={{ fontSize: "14px" }}
              data-testid="saved-slot-line"
            >
              {line}
            </li>
          ))}
        </ul>
        <p className="mt-1.5 text-muted-foreground" style={{ fontSize: "14px" }}>
          {t("saved.at", { at: savedAtLabel(row.saved_at) })}
        </p>
      </button>
      <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
        {confirming ? (
          <>
            <span className="basis-full text-right text-body" style={{ fontSize: "14px" }}>
              {t("saved.confirm")}
            </span>
            <button
              type="button"
              className="rounded-[12px] px-4 text-primary"
              style={{ fontSize: "14px", minHeight: "44px" }}
              onClick={() => setConfirming(false)}
              disabled={busy}
            >
              {t("saved.cancel")}
            </button>
            <button
              type="button"
              className="rounded-[12px] border border-destructive bg-card px-4 text-destructive hover:bg-destructive hover:text-destructive-foreground active:bg-destructive active:text-destructive-foreground"
              style={{ fontSize: "14px", minHeight: "44px" }}
              onClick={doDelete}
              disabled={busy}
              aria-busy={busy}
            >
              {t("saved.delete_confirm")}
            </button>
          </>
        ) : (
          <button
            type="button"
            className="rounded-[12px] px-4 text-muted-foreground underline"
            style={{ fontSize: "14px", minHeight: "44px" }}
            onClick={() => setConfirming(true)}
          >
            {t("saved.delete")}
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-1 text-destructive" style={{ fontSize: "14px" }}>
          {error}
        </p>
      )}
    </li>
  );
}

/** 登録したプラン1件。payload をそのまま読み取り専用で描く。 */
function SavedDetailView({
  id,
  backToChat,
  onClose,
  onGone,
  fail,
}: {
  id: number;
  backToChat: boolean;
  onClose: () => void;
  /** 404（削除済み）。一覧へ戻してその行を消す（M5）。 */
  onGone: () => void;
  fail: (e: unknown) => string | null;
}) {
  const { t } = useLang();
  const [detail, setDetail] = useState<Load<SavedDetail>>({ state: "loading" });
  // 読み込みのやり直しに onGone の作り直しを効かせない（毎回の描画で新しい関数になる）。
  const onGoneRef = useRef(onGone);
  onGoneRef.current = onGone;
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
        // 「もう一度試す」を出しても 404 が続くだけなので、一覧へ戻す。
        if (isNotFound(e)) {
          onGoneRef.current();
          return;
        }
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
          onAction: noop,
        }
      : null;

  return (
    <div className="saved-detail h-full flex flex-col bg-background" data-testid="saved-detail">
      <header className="flex items-center gap-2 px-2 h-14 shrink-0 border-b border-border">
        <button type="button" onClick={onClose} className="back-button">

          {t(backToChat ? "saved.back_to_chat" : "saved.back_to_list")}
        </button>
        <span className="flex-1" />
        <span className="pr-3 text-muted-foreground" style={{ fontSize: "14px" }}>
          {t("saved.detail")}
        </span>
      </header>
      {detail.state === "loading" && (
        <p
          className="flex items-center gap-2 px-4 py-4 text-muted-foreground"
          style={{ fontSize: "14px" }}
          role="status"
        >
          <Loader2 size={16} className="animate-spin" aria-hidden />
          {t("app.loading")}
        </p>
      )}
      {detail.state === "failed" && (
        <div className="px-4 py-4">
          <Retry message={detail.message} onRetry={() => setAttempt((n) => n + 1)} />
        </div>
      )}
      {controls && (
        <div className="flex-1 min-h-0 w-full mx-auto max-w-[720px]">
          <PlanPanel
            controls={controls}
            onClose={onClose}
            readOnly
            conversationId={detail.state === "ready" ? detail.data.conversation_id : null}
            snapshotId={detail.state === "ready" ? detail.data.snapshot_id : null}
            onAuthError={() => void fail(new AuthError())}
          />
        </div>
      )}
    </div>
  );
}
