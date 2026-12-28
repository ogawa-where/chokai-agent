// 会話の切り替え：新しい会話・サイドバーからの切り替え（読み込みは useConversationLoader）。
import { AuthError } from "../../lib/auth";
import { useLang } from "../../lib/i18n";
import type { UsePlan } from "../../lib/usePlan";
import type { ChatAnchor } from "./useChatAnchor";
import type { ChatIo, ChatSession } from "./useChatSession";

interface Options {
  session: ChatSession;
  planner: UsePlan;
  anchor: ChatAnchor;
  io: ChatIo;
  /** 送信中などで会話を替えてはいけない。 */
  busy: boolean;
  /** 会話を替えたとき、会話に属する画面の状態（入力の注記・プランのパネルなど）を戻す。 */
  resetForNew: () => void;
  resetForOpened: () => void;
  closeDrawer: () => void;
}

export function useConversationFlow({ session, planner, anchor, io, busy, resetForNew, resetForOpened, closeDrawer }: Options) {
  const { t } = useLang();
  const { loadState, selectedIdRef, reconcileRef, mountedRef } = session;
  const { setMessages, setConversationId, setConversationTitle, setLoadState, setLoadEpoch, setRefreshKey } = session;

  // 別の日の相談は新しい会話で（設計書 field-experiment-design §5.3）。会話を作って切り替え、発話とプランを消す
  const startNewConversation = async () => {
    if (busy || loadState === "loading") return;
    closeDrawer();
    // 前の会話の再照合を、新しい会話へ適用しない。
    reconcileRef.current = null;
    setLoadState("loading");
    try {
      const detail = await io.newConversation();
      if (!mountedRef.current) return;
      setMessages([]);
      anchor.hasSubmittedRef.current = false;
      selectedIdRef.current = detail.conversation.id;
      setConversationTitle(detail.conversation.title);
      setRefreshKey((k) => k + 1);
      setConversationId(detail.conversation.id);
      io.onConversation?.(detail.conversation.id);
      planner.clear();
      resetForNew();
    } catch (e) {
      if (e instanceof AuthError) io.onAuthError?.();
      else setMessages((m) => [...m, { role: "assistant", text: t("chat.error"), failed: true }]);
    } finally { if (mountedRef.current) setLoadState("ready"); }
  };

  const openConversation = (id: number) => {
    if (busy || loadState === "loading") return;
    closeDrawer();
    selectedIdRef.current = id;
    anchor.hasSubmittedRef.current = false;
    // 前の会話の再照合を、切り替え先へ適用しない。
    reconcileRef.current = null;
    setConversationId(null);
    setMessages([]);
    planner.clear();
    resetForOpened();
    setConversationTitle("");
    setLoadState("loading");
    setLoadEpoch((k) => k + 1);
  };

  return { startNewConversation, openConversation };
}
