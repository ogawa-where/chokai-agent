// アプリのルート（06編 §5 Step 8）。Stage 1 は単一チャット画面で、
// オンボーディング・スレッド管理・地図が無いので、ここは ChatScreen を1つ置くだけ。
//
// Stage 2 で1日プランを足した（docs/21 §8）。
//
// 会話とプランの状態はサーバが持つ（spec
// docs/superpowers/specs/2026-10-17-field-experiment-design.md §4）。ここは今の会話の id
// だけを持ち、/chat には {conversation_id, message} を送る。id は ChatScreen が復元した
// 会話か、新しい会話でサーバが返したもの（応答ヘッダ）を onConversation で受け取る。
import { useState } from "react";

import { ChatScreen } from "./components/ChatScreen";
import { sendChatStream, type ChatStreamHandlers } from "./lib/chat-stream";

export default function App() {
  const [conversationId, setConversationId] = useState<number | null>(null);

  const handleSend = (text: string, handlers: ChatStreamHandlers) =>
    sendChatStream(text, conversationId, handlers);

  return (
    <div className="relative h-full overflow-hidden bg-background">
      <ChatScreen onSend={handleSend} onConversation={setConversationId} />
    </div>
  );
}
