// アプリのルート（06編 §5 Step 8）。Stage 1 は単一チャット画面で、認証・
// オンボーディング・スレッド管理・地図が無いので、ここは ChatScreen を1つ置くだけ。
//
// Stage 2 で1日プランを足した（docs/21 §8）。プランの状態も会話と同じく
// クライアントが持ち、/chat に plan_state として毎回送る。
//
// 会話はクライアントが全量保持し、毎ターン履歴として送る（サーバはステートレス。
// 04編 §2.1）。ブラウザリロードで会話は消える（Stage 1 の割り切り）。
import { ChatScreen } from "./components/ChatScreen";
import {
  sendChatStream,
  type ChatMessageWire,
  type ChatStreamHandlers,
} from "./lib/chat-stream";
import type { PlanState } from "./lib/plan";

export default function App() {
  const handleSend = (
    text: string,
    history: ChatMessageWire[],
    handlers: ChatStreamHandlers,
    planState?: PlanState | null,
  ) =>
    sendChatStream([...history, { role: "user", content: text }], handlers, planState ?? null);

  return (
    <div className="relative h-full overflow-hidden bg-background">
      <ChatScreen onSend={handleSend} />
    </div>
  );
}
