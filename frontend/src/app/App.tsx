// アプリのルート（06編 §5 Step 8）。
//
// Stage 2 で1日プランを足した（docs/21 §8）。
//
// 会話とプランの状態はサーバが持つ（spec
// docs/superpowers/specs/2026-10-17-field-experiment-design.md §4）。ここは今の会話の id
// だけを持ち、/chat には {conversation_id, message} を送る。id は ChatScreen が復元した
// 会話か、新しい会話でサーバが返したもの（応答ヘッダ）を onConversation で受け取る。
//
// 登録・ログイン（同 §3.1〜§3.3）。画面は /register・/login・/login-id（ID の表示）・
// /onboarding（関心のチップ）・/（チャット、要ログイン）。
// ルーターは入れず useRoute（pathname + pushState + popstate）で切り替える。起動時に
// GET /auth/me で判定し、未ログインなら /login へ（/register はそのまま開ける）。
// 使っている途中の 401（/chat・/plan・会話の読み込み・関心の送信）は /login へ戻し、
// 「もう一度ログインしてください」を1回だけ出す。ログアウトはチャット画面の右上から。
import { useEffect, useState } from "react";
import { flushSync } from "react-dom";

import { ChatScreen } from "./components/ChatScreen";
import { LoginIdScreen } from "./components/LoginIdScreen";
import { LoginScreen } from "./components/LoginScreen";
import { OnboardingScreen } from "./components/OnboardingScreen";
import { RegisterScreen } from "./components/RegisterScreen";
import { logout, me, type User } from "./lib/auth";
import { sendChatStream, type ChatStreamHandlers } from "./lib/chat-stream";
import { useRoute } from "./lib/useRoute";

/** undefined は確認中（/auth/me の応答待ち）、null は未ログイン。 */
type Session = User | null | undefined;

export default function App() {
  const { path, navigate } = useRoute();
  const [user, setUser] = useState<Session>(undefined);
  const [conversationId, setConversationId] = useState<number | null>(null);
  // ログイン画面に1回だけ出す1行（セッション切れ）。/login から離れたら消す。
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    me()
      .then((u) => {
        if (!cancelled)
          setUser(u ? { login_id: u.login_id, display_name: u.display_name } : null);
      })
      // 5xx・通信断でも入口はログイン画面にする（そこで送れば接続できない旨が出る）。
      .catch(() => {
        if (!cancelled) setUser(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // 未ログインで /register 以外 → /login。ログイン済みで /login → チャットへ。
  useEffect(() => {
    if (user === null && path !== "/register" && path !== "/login") navigate("/login");
    else if (user && path === "/login") navigate("/");
  }, [user, path, navigate]);

  useEffect(() => {
    if (path !== "/login") setNotice(null);
  }, [path]);

  const handleSend = (text: string, handlers: ChatStreamHandlers) =>
    sendChatStream(text, conversationId, handlers);

  // 401（セッション切れ）。ログイン画面へ戻し、もう一度ログインしてもらう（計画2 Review Focus 4）。
  const handleAuthError = () => {
    setUser(null);
    setConversationId(null);
    setNotice("もう一度ログインしてください");
    navigate("/login");
  };

  // ログアウト。サーバのセッションを消す（失敗しても画面はログインへ戻す）。
  const handleLogout = async () => {
    try {
      await logout();
    } catch {
      // 通信断・5xx でも Cookie は期限で切れる。ここでは止めない。
    }
    setUser(null);
    setConversationId(null);
    setNotice(null);
    navigate("/login");
  };

  let screen: JSX.Element | null = null;
  if (path === "/register") {
    screen = (
      <RegisterScreen
        onRegistered={(u) => {
          // user を先に確定させてから画面を移る。navigate（useSyncExternalStore）の更新が
          // setUser より先に描画されると、未ログインの判定で /login へ飛び、続けて / へ
          // 進んで ID の画面を飛ばしてしまう（ブラウザで確認。計画2 Task 5）。
          flushSync(() => setUser(u));
          navigate("/login-id");
        }}
        onLogin={() => navigate("/login")}
      />
    );
  } else if (path === "/login") {
    screen = (
      <LoginScreen
        notice={notice}
        onLoggedIn={(u) => {
          flushSync(() => setUser({ login_id: u.login_id, display_name: u.display_name }));
          navigate("/");
        }}
        onRegister={() => navigate("/register")}
      />
    );
  } else if (path === "/login-id" && user) {
    // 登録でセッションができているのでログイン済みの画面（再読込しても /auth/me で戻る）。
    screen = (
      <LoginIdScreen
        loginId={user.login_id}
        onNext={() => navigate("/onboarding")}
      />
    );
  } else if (path === "/onboarding" && user) {
    screen = (
      <OnboardingScreen
        onDone={() => navigate("/")}
        onAuthError={handleAuthError}
      />
    );
  } else if (user) {
    screen = (
      <ChatScreen
        onSend={handleSend}
        onConversation={setConversationId}
        user={user}
        onLogout={() => void handleLogout()}
        onAuthError={handleAuthError}
      />
    );
  }

  return <div className="relative h-full overflow-hidden bg-background">{screen}</div>;
}
