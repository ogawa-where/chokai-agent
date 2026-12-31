// アプリのルート。ルーターは入れず useRoute で画面を切り替える
// 起動時に GET /auth/me で判定。通信断・5xx は未ログインと見なさず再試行を出す（電波の悪い場所で /login に落ちると登録し直してしまう）
// 認証まわりの移動は replace（戻るで登録フォームへ戻らない）。使っている途中の 401 は /login へ戻し、「もう一度ログインしてください」を1回だけ出す
// マイプランは /my-plans（/plans は /plan の中継の前方一致に呑まれるので使わない）。「チャットへ戻る」は push で来たなら history.back()、URL を直接開いたなら / へ replace
// 画面の言語は LangProvider で包む。ログイン前は navigator.language、/auth/me・ログインの応答に lang があればそれに合わせる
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
    else if (user && (path === "/login" || path === "/register")) navigate("/", { replace: true });
  }, [user, path, navigate]);

  useEffect(() => {
    if (user && conversationId !== null) rememberLastConversation(user.login_id, conversationId);
  }, [user, conversationId]);

  useEffect(() => {
    if (path !== "/login") setNotice(null);
  }, [path]);

  const handleSend = (text: string, handlers: ChatStreamHandlers) => sendChatStream(text, conversationId, handlers);

  // セッションを確定させてから画面を移る。navigate は同期レーン、promise の後の setUser は既定レーンなので、
  // そのままだと新しい path が古い user のまま描画され、リダイレクトが走って / と /login を行き来する。
  // flushSync で state と移動を同じレーンに載せ、1回の描画で揃える（user だけ先に描画すると /register にログイン済みで居る瞬間ができる）。移動は replace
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

  // 401（セッション切れ）。ログイン画面へ戻し、もう一度ログインしてもらう。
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
    // /auth/me の応答待ち。ログイン画面を一瞬出さない。
    screen = <AppLoading />;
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
    screen = (
      <AdminScreen
        user={user}
        onSelfDemoted={() => setUser({ ...user, role: "member", is_admin: false })}
        onBack={() => navigate("/")}
        onAuthError={handleAuthError}
      />
    );
  } else if (path === "/onboarding" && user) {
    screen = <OnboardingScreen onDone={() => navigate("/", { replace: true })} onAuthError={handleAuthError} />;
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
      {logoutFailed && user && <LogoutFailedNotice />}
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

/** /auth/me の応答待ちの表示。 */
function AppLoading() {
  const { t } = useLang();
  return (
    <div
      className="flex h-full items-center justify-center text-muted-foreground"
      style={{ fontSize: "0.875rem" }}
      role="status"
      aria-busy="true"
    >
      {t("app.loading")}
    </div>
  );
}

/** ログアウトに失敗したときの知らせ。 */
function LogoutFailedNotice() {
  const { t } = useLang();
  return (
    <p
      role="alert"
      className="absolute inset-x-4 bottom-4 z-50 mx-auto max-w-[28rem] rounded-xl border border-border bg-card px-4 py-3 text-destructive"
      style={{ fontSize: "0.875rem" }}
    >
      {t("app.logout_failed")}
    </p>
  );
}
