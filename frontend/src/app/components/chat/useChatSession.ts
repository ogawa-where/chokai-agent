// 表示している会話の状態（発話の列・会話の id と題・読み込みの状態）。
// 読み込み・送信・切り替えなど、この状態を動かす処理は別の hook にあり、この束を受け取って動かす。
import { useRef, useState } from "react";

import type { ChatStreamHandlers, DonePayload } from "../../lib/chat-stream";
import type { ConversationDetail } from "../../lib/conversations";
import type { ChatMessage } from "../chatMessages";

export type LoadState = "loading" | "ready" | "failed";

/** ChatScreen が親から受け取る入出力（送信・会話の読み込み・親への通知）。 */
export interface ChatIo {
  onSend: (text: string, handlers: ChatStreamHandlers) => Promise<DonePayload>;
  loadLatest: () => Promise<ConversationDetail | null>;
  loadConversation: (id: number) => Promise<ConversationDetail | null>;
  newConversation: () => Promise<ConversationDetail>;
  onConversation?: (conversationId: number) => void;
  onAuthError?: () => void;
}

export function useChatSession(initialConversationId: number | null | undefined) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [conversationTitle, setConversationTitle] = useState("");
  // 最新の会話の読み込み。読み終えるまで入力欄・スターターは押せない（読み込みと競って新しい会話を作らせない）。
  // 失敗したら空の会話ではなく「再読み込み」を出す。loadEpoch を進めると読み直す。
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [loadEpoch, setLoadEpoch] = useState(0);
  // サイドバーの一覧を取り直すきっかけ（会話の作成・保存・削除など）。
  const [refreshKey, setRefreshKey] = useState(0);
  const selectedIdRef = useRef(initialConversationId);
  // 停止したときの再照合（読み直し）。会話を替えたら捨てる。
  const reconcileRef = useRef<(() => Promise<void>) | null>(null);
  const mountedRef = useRef(true);

  return {
    messages,
    setMessages,
    conversationId,
    setConversationId,
    conversationTitle,
    setConversationTitle,
    loadState,
    setLoadState,
    loadEpoch,
    setLoadEpoch,
    refreshKey,
    setRefreshKey,
    selectedIdRef,
    reconcileRef,
    mountedRef,
  };
}

export type ChatSession = ReturnType<typeof useChatSession>;
