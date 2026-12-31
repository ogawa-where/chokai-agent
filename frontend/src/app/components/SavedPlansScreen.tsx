// 登録した題名はゴシック、操作は角丸と輪郭で示す。
// マイプラン（/my-plans）。登録したプランの一覧（サーバの並び＝登録の新しい順）と、詳細（/my-plans/{id}）
// 詳細は登録時の snapshot の payload をそのまま PlanPanel（readOnly）で描く（再計算しない。日付が過ぎていてもそのときのカードが出る）
// 削除後は画面下の通知から8秒間取り消せる。401 は onAuthError、5xx・通信断は共通の1行と「もう一度試す」
// 「一覧へ戻る」は一覧から push で来たなら history.back()、URL を直接開いたなら /my-plans へ replace（履歴に一覧を2つ積まない）
// 別の端末で削除済み（詳細・削除の 404）は一覧へ戻してその行を消す
import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";

import { ApiError } from "../lib/api";
import { AuthError, unavailableMessage } from "../lib/auth";
import { t, useLang } from "../lib/i18n";
import { getSaved, listSaved, type SavedDetail, type SavedSummary } from "../lib/savedPlans";
import { useRoute } from "../lib/useRoute";
import { PlanPanel, type PlanControls } from "./PlanPanel";
import { isNotFound } from "./savedPlansHelpers";
import { Retry, SavedListContent, type Load } from "./SavedPlansParts";

const LIST_PATH = "/my-plans";
/** 削除済みのプランを開こうとしたとき（別の端末で削除）の1行。今の言語で作る。 */
const goneMessage = (): string => t("saved.gone");

/** /my-plans/{id} の id。一覧（/my-plans）なら null。 */
function detailIdOf(path: string): number | null {
  const m = path.match(/^\/my-plans\/(\d+)$/);
  return m ? Number(m[1]) : null;
}

/** 失敗の1行。5xx・通信断は共通の文、ほか（404 など）はサーバの detail。 */
function failMessage(e: unknown): string {
  if (e instanceof ApiError && (e.status === 0 || e.status >= 500)) return unavailableMessage();
  if (e instanceof ApiError) return e.message;
  return unavailableMessage();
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
  // 一覧の上に出す1行（削除済みのプランを開いた）。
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
    setList((l) => (l.state === "ready" ? { state: "ready", data: l.data.filter((r) => r.id !== id) } : l));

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
        <h1 className="pr-3 font-sans text-foreground" style={{ fontSize: "1rem" }}>
          {t("saved.title")}
        </h1>
      </header>
      <div className="flex-1 min-h-0 overflow-y-auto">
        <div className="mx-auto w-full max-w-[640px] px-4 py-4">
          <SavedListContent
            list={list}
            notice={notice}
            onBack={onBack}
            onRetry={() => setAttempt((n) => n + 1)}
            onOpen={openDetail}
            onDeleted={removeRow}
            fail={fail}
          />
        </div>
      </div>
    </div>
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
  /** 404（削除済み）。一覧へ戻してその行を消す。 */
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
        <span className="pr-3 text-muted-foreground" style={{ fontSize: "0.875rem" }}>
          {t("saved.detail")}
        </span>
      </header>
      {detail.state === "loading" && (
        <p
          className="flex items-center gap-2 px-4 py-4 text-muted-foreground"
          style={{ fontSize: "0.875rem" }}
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
            savedTitle={detail.state === "ready" ? detail.data.title : undefined}
            conversationId={detail.state === "ready" ? detail.data.conversation_id : null}
            snapshotId={detail.state === "ready" ? detail.data.snapshot_id : null}
            onAuthError={() => void fail(new AuthError())}
          />
        </div>
      )}
    </div>
  );
}
