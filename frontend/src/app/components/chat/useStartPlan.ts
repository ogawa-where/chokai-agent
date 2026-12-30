// ホームの「プランを相談する」：会話を用意して start_plan を送り、最初の返事を並べる。
import { AuthError } from "../../lib/auth";
import { useLang } from "../../lib/i18n";
import { postPlan as defaultPostPlan, type PlanAction } from "../../lib/plan";
import type { PostPlanFn, UsePlan } from "../../lib/usePlan";
import type { ChatAnchor } from "./useChatAnchor";
import type { ChatIo, ChatSession } from "./useChatSession";

interface Options {
  session: ChatSession;
  planner: UsePlan;
  anchor: ChatAnchor;
  io: ChatIo;
  postPlan?: PostPlanFn;
  inputLocked: boolean;
  setPending: (pending: boolean) => void;
}

export function useStartPlan({ session, planner, anchor, io, postPlan, inputLocked, setPending }: Options) {
  const { t } = useLang();
  const { setMessages } = session;
  return async (areas: string[] = []) => {
    if (inputLocked) return;
    setPending(true);
    try {
      let id = session.conversationId;
      if (id === null) {
        const detail = await io.newConversation();
        id = detail.conversation.id;
        session.selectedIdRef.current = id;
        session.setConversationTitle(detail.conversation.title);
        session.setConversationId(id);
        io.onConversation?.(id);
      }
      const action: PlanAction = { kind: "chip", key: "start_plan", ...(areas.length ? { areas } : {}) };
      const payload = await (postPlan ? postPlan(id, action) : defaultPostPlan(id, action));
      planner.receive(payload);
      session.setRefreshKey((k) => k + 1);
      anchor.hasSubmittedRef.current = true;
      const text = payload.reply_message ?? payload.question?.text ?? payload.notes?.[0] ?? "";
      setMessages([{ role: "assistant", text, hasPlan: true }]);
    } catch (e) {
      if (e instanceof AuthError) io.onAuthError?.();
      else setMessages([{ role: "assistant", text: t("chat.error"), failed: true }]);
    } finally {
      setPending(false);
    }
  };
}
