// アプリのルート（06編 §5 Step 8）。
//
// Stage 2 で1日プランを足した（docs/21 §8）。
//
// 会話とプランの状態はサーバが持つ（spec
// docs/superpowers/specs/2026-10-17-field-experiment-design.md §4）。ここは今の会話の id
// だけを持ち、/chat には {conversation_id, message} を送る。id は ChatScreen が復元した
// 会話か、新しい会話でサーバが返したもの（応答ヘッダ）を onConversation で受け取る。
//
// 登録・ログイン（同 §3.1〜§3.3）。画面は /register・/login・
// /onboarding（関心のチップ）・/（チャット、要ログイン）。
// ルーターは入れず useRoute（pathname + pushState/replaceState + popstate）で切り替える。
// 起動時に GET /auth/me で判定。未ログインの / は TOP、保護されたパスは /login へ。
// 通信断・5xx は未ログインと見なさず「接続できませんでした」と再試行を出す。電波の悪い
// 場所で /login に落ちると、登録し直してしまう（最終レビュー I2）。
// リダイレクトと認証まわりの移動は replace（戻るで登録フォームへ戻らない。最終レビュー I3）。
// 使っている途中の 401（/chat・/plan・会話の読み込み・関心の送信）は /login へ戻し、
// 「もう一度ログインしてください」を1回だけ出す。ログアウトはチャット画面の右上から。
// マイプラン（spec §5.1・計画3 Task 3）は /my-plans（要ログイン）。/plans は /plan の中継の
// 前方一致に呑まれるので使わない。チャットのサイドバーから push。詳細は /my-plans/{id}。
// 「チャットへ戻る」は push で来たなら history.back()（/ を2つ積まない）、URL を直接開いたなら / へ
// replace（計画3 最終レビュー M3）。
// 画面の言語（spec §7・計画6 Task 5）: LangProvider で包む。ログイン前は navigator.language、
// /auth/me・ログインの応答に lang があればそれに合わせる。切り替えはチャットの UserMenu。
import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

import { DeleteToasts } from "./components/DeleteToasts";
import { AdminScreen } from "./components/AdminScreen";
import { ChatScreen } from "./components/ChatScreen";
import { TopScreen } from "./components/TopScreen";
import { LoginScreen } from "./components/LoginScreen";
import { OnboardingScreen } from "./components/OnboardingScreen";
import { RegisterScreen } from "./components/RegisterScreen";
import { SavedPlansScreen } from "./components/SavedPlansScreen";
import { logout, me, setLangApi, type User } from "./lib/auth";
import { readStoredLang, reconcileLang, rememberLang } from "./lib/langPref";
import { sendChatStream, type ChatStreamHandlers } from "./lib/chat-stream";
import { LangProvider, getLang, useLang } from "./lib/i18n";
import { readLastConversation, rememberLastConversation } from "./lib/lastConversation";
import { useRoute } from "./lib/useRoute";

/** undefined は確認中（/auth/me の応答待ち）か確認に失敗、null は未ログイン。 */
type Session = User | null | undefined;
/** /auth/me の確認。failed は通信断・5xx（未ログインとは別。再試行を出す）。 */
type AuthCheck = "checking" | "ok" | "failed";

export default function App() {
  return (
    <LangProvider initial={readStoredLang() ?? undefined}>
      <DeleteToasts />
      <AppBody />
    </LangProvider>
  );
}

function AppBody() {
  const { path, navigate } = useRoute();
  const { t, setLang } = useLang();
  const [user, setUser] = useState<Session>(undefined);
  const [authCheck, setAuthCheck] = useState<AuthCheck>("checking");
  // 再試行のたびに増やして /auth/me を呼び直す。
  const [authAttempt, setAuthAttempt] = useState(0);
  const [conversationId, setConversationId] = useState<number | null>(null);
  // ログイン画面に1回だけ出す1行（セッション切れ）。/login から離れたら消す。
  const [notice, setNotice] = useState<string | null>(null);
  // マイプランへチャットから push で来たか（「チャットへ戻る」を history.back() にするか）。
  const plansPushedRef = useRef(false);

  useEffect(() => {
    let cancelled = false;
    setAuthCheck("checking");
    me()
      .then((u) => {
        if (cancelled) return;
        // me() は 401 のときだけ null を返す（未ログイン）。
        const l = u ? reconcileLang(u.lang, setLangApi) : null;
        if (l) setLang(l);
        // 再読み込みでは、最後に開いていた会話へ戻る（「最新の会話」は空の新しい会話かもしれない）
        if (u) setConversationId((current) => current ?? readLastConversation(u.login_id));
        setUser(u);
        setAuthCheck("ok");
      })
      // 5xx・通信断は未ログインではない。user は undefined のまま再試行を出す。
      .catch(() => {
        if (!cancelled) setAuthCheck("failed");
      });
    return () => {
      cancelled = true;
    };
  }, [authAttempt, setLang]);

  // 未ログインで /・/register・/login 以外 → /login。ログイン済みで /login・/register → チャットへ。
  // どちらも replace（戻るで行き来しない）。
  useEffect(() => {
    if (user === null && path !== "/" && path !== "/register" && path !== "/login")
      navigate("/login", { replace: true });
    else if (user && (path === "/login" || path === "/register"))
      navigate("/", { replace: true });
  }, [user, path, navigate]);

  useEffect(() => {
    if (user && conversationId !== null) rememberLastConversation(user.login_id, conversationId);
  }, [user, conversationId]);

  useEffect(() => {
    if (path !== "/login") setNotice(null);
  }, [path]);

  const handleSend = (text: string, handlers: ChatStreamHandlers) =>
    sendChatStream(text, conversationId, handlers);

  // セッションを確定させてから画面を移る。navigate（useSyncExternalStore）の更新は同期レーン、
  // promise の後の setUser は既定レーンなので、そのままだと新しい path が古い user のまま描画され、
  // 上のリダイレクトが走って / と /login を行き来する（ブラウザで確認。計画2 Task 5・最終レビュー I1）。
  // flushSync の中で state と移動を同じ同期レーンに載せ、1回の描画で揃えて出す
  // （user だけ先に描画すると /register にログイン済みで居る瞬間ができ、リダイレクトが走る）。
  // 移動は replace。
  const setSessionAndGo = useCallback(
    (next: User | null, nextNotice: string | null, to: string) => {
      flushSync(() => {
        setUser(next);
        if (next === null) setConversationId(null);
        setNotice(nextNotice);
        navigate(to, { replace: true });
      });
    },
    [navigate],
  );

  // 401（セッション切れ）。ログイン画面へ戻し、もう一度ログインしてもらう（計画2 Review Focus 4）。
  const handleAuthError = () => setSessionAndGo(null, t("app.login_again"), "/login");

  // ログアウト。サーバのセッションを消せたときだけログインへ戻す。失敗したらログインしたままにして知らせる。
  const [logoutFailed, setLogoutFailed] = useState(false);
  const handleLogout = async () => {
    setLogoutFailed(false);
    try {
      await logout();
    } catch {
      setLogoutFailed(true);
      return;
    }
    rememberLang(getLang(), false); // 未送信の言語の選択を、次にこの端末で入る別の利用者へ持ち越さない
    setSessionAndGo(null, null, "/login");
  };

  let screen: JSX.Element | null = null;
  if (authCheck === "failed") {
    screen = <ConnectionFailed onRetry={() => setAuthAttempt((n) => n + 1)} />;
  } else if (user === undefined) {
    // /auth/me の応答待ち。ログイン画面を一瞬出さない（最終レビュー M3）。
    screen = (
      <div
        className="flex h-full items-center justify-center text-muted-foreground"
        style={{ fontSize: "0.875rem" }}
        role="status"
        aria-busy="true"
      >
        {t("app.loading")}
      </div>
    );
  } else if (path === "/" && !user) {
    screen = <TopScreen onRegister={() => navigate("/register")} onLogin={() => navigate("/login")} />;
  } else if (path === "/register" && !user) {
    screen = (
      <RegisterScreen
        onRegistered={(u) => {
          // 登録の要求は今の画面の言語を Accept-Language で送るので、サーバの言語はもう端末の選択と同じ。
          // 未送信の印を残すと、ログアウトしたあと同じ端末で入る別の利用者の言語を上書きしてしまう
          rememberLang(getLang(), false);
          setSessionAndGo(u, null, "/onboarding");
        }}
        onLogin={() => navigate("/login")}
      />
    );
  } else if (path === "/login" && !user) {
    screen = (
      <LoginScreen
        notice={notice}
        onLoggedIn={(u) => {
          const l = reconcileLang(u.lang, setLangApi);
          if (l) setLang(l);
          setSessionAndGo(u, null, "/");
        }}
        onRegister={() => navigate("/register")}
      />
    );
  } else if (path === "/admin" && user) {
    screen = <AdminScreen user={user} onSelfDemoted={() => setUser({ ...user, role: "member", is_admin: false })} onBack={() => navigate("/")} onAuthError={handleAuthError} />;
  } else if (path === "/onboarding" && user) {
    screen = (
      <OnboardingScreen
        onDone={() => navigate("/", { replace: true })}
        onAuthError={handleAuthError}
      />
    );
  } else if ((path === "/my-plans" || path.startsWith("/my-plans/")) && user) {
    screen = (
      <SavedPlansScreen
        enteredFromChat={plansPushedRef.current && path.startsWith("/my-plans/")}
        onBack={() => {
          if (plansPushedRef.current) {
            plansPushedRef.current = false;
            window.history.back();
          } else navigate("/", { replace: true });
        }}
        onAuthError={handleAuthError}
      />
    );
  } else if (user) {
    screen = (
      <ChatScreen
        onSend={handleSend}
        onConversation={setConversationId}
        initialConversationId={conversationId}
        user={user}
        onLogout={() => void handleLogout()}
        onAuthError={handleAuthError}
        onOpenPlans={(id?: number) => {
          plansPushedRef.current = true;
          navigate(id ? `/my-plans/${id}` : "/my-plans");
        }}
      />
    );
  }

  return (
    <div className="relative h-full overflow-hidden bg-background">
      {screen}
      {logoutFailed && user && (
        <p
          role="alert"
          className="absolute inset-x-4 bottom-4 z-50 mx-auto max-w-[28rem] rounded-xl border border-border bg-card px-4 py-3 text-destructive"
          style={{ fontSize: "0.875rem" }}
        >
          {t("app.logout_failed")}
        </p>
      )}
    </div>
  );
}

/** /auth/me が通信断・5xx のときの画面。未ログインとは扱わず、もう一度確かめる。 */
function ConnectionFailed({ onRetry }: { onRetry: () => void }) {
  const { t } = useLang();
  return (
    <div className="flex h-full flex-col items-center justify-center gap-4 px-6 text-center">
      <p className="text-foreground" style={{ fontSize: "1rem" }}>
        {t("app.connection_failed")}
      </p>
      <button
        type="button"
        onClick={onRetry}
        className="rounded-lg border border-border bg-card px-5 text-foreground"
        style={{ fontSize: "1rem", minHeight: "44px" }}
      >
        {t("app.retry")}
      </button>
    </div>
  );
}
