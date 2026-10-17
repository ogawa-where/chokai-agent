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
import { useEffect, useState } from "react";

import { ChatScreen } from "./components/ChatScreen";
import { LoginIdScreen } from "./components/LoginIdScreen";
import { LoginScreen } from "./components/LoginScreen";
import { OnboardingScreen } from "./components/OnboardingScreen";
import { RegisterScreen } from "./components/RegisterScreen";
import { me, type User } from "./lib/auth";
import { sendChatStream, type ChatStreamHandlers } from "./lib/chat-stream";
import { useRoute } from "./lib/useRoute";

/** undefined は確認中（/auth/me の応答待ち）、null は未ログイン。 */
type Session = User | null | undefined;

export default function App() {
  const { path, navigate } = useRoute();
  const [user, setUser] = useState<Session>(undefined);
  const [conversationId, setConversationId] = useState<number | null>(null);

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

  const handleSend = (text: string, handlers: ChatStreamHandlers) =>
    sendChatStream(text, conversationId, handlers);

  let screen: JSX.Element | null = null;
  if (path === "/register") {
    screen = (
      <RegisterScreen
        onRegistered={(u) => {
          setUser(u);
          navigate("/login-id");
        }}
        onLogin={() => navigate("/login")}
      />
    );
  } else if (path === "/login") {
    screen = (
      <LoginScreen
        onLoggedIn={(u) => {
          setUser({ login_id: u.login_id, display_name: u.display_name });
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
        // セッション切れ。未ログインにすれば上の effect が /login へ戻す。
        onAuthError={() => setUser(null)}
      />
    );
  } else if (user) {
    // user は後続のタスク（オンボーディング・ログアウト）で使う。今はログインの関門だけ。
    screen = <ChatScreen onSend={handleSend} onConversation={setConversationId} />;
  }

  return <div className="relative h-full overflow-hidden bg-background">{screen}</div>;
}
