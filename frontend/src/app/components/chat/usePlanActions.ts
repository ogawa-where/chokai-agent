// プランの操作（/plan。LLM を通さない）：チップ・質問への回答・外す・固定・条件の変更・ホームのエリア開始。
// 変化の 1 行はサーバが会話に保存する（plan_note）。ここでは非表示のアンカーとして保持する。
import { useCallback } from "react";

import { AuthError } from "../../lib/auth";
import { createClientTurnId, parseHighlights } from "../../lib/chat-stream";
import { originHereAction } from "../../lib/geo";
import { useLang } from "../../lib/i18n";
import { postPlan as defaultPostPlan, planUpdateNote, type PlanAction, type PlanPayload } from "../../lib/plan";
import { revealKind } from "../../lib/revealTiming";
import { planTraceEntries } from "../../lib/toolTrace";
import type { PostPlanFn, UsePlan } from "../../lib/usePlan";
import type { ChatMessage } from "../chatMessages";
import type { ChatAnchor } from "./useChatAnchor";
import type { ChatIo, ChatSession } from "./useChatSession";
import type { Composer } from "./useComposer";
import type { PlanReveal } from "./usePlanReveal";

interface Options {
  session: ChatSession;
  planner: UsePlan;
  reveal: PlanReveal;
  anchor: ChatAnchor;
  composer: Composer;
  io: ChatIo;
  postPlan?: PostPlanFn;
  busy: boolean;
  inputLocked: boolean;
  setPending: (pending: boolean) => void;
}

/** 返事の吹き出し（assistant）。プランの札（proposalPlan）と考えた過程を載せる。 */
function replyMessage(payload: PlanPayload, reply: string, revealId: string): ChatMessage {
  return { role: "assistant", text: reply, proposalPlan: payload.proposal_no ? payload : undefined, revealId, highlights: parseHighlights(payload.reply_highlights), hasPlan: true, thought: payload.thought, elapsed_ms: payload.elapsed_ms, toolTrace: planTraceEntries(payload.trace), replayThought: !!reply };
}

export function usePlanActions({ session, planner, reveal, anchor, composer, io, postPlan, busy, inputLocked, setPending }: Options) {
  const { t } = useLang();
  const { mountedRef, setMessages } = session;
  const { onAuthError } = io;

  const appendPlanNote = (changeNote: string) => {
    const text = planUpdateNote(changeNote);
    if (text === null) return; // 変化の文が空ならサーバも保存しない
    anchor.revealPlanRef.current = true;
    setMessages((m) => [...m, { role: "user", text, note: true }]);
  };

  const runPlanAction = useCallback(
    async (action: PlanAction, answer?: string) => {
      if (busy) return;
      if (action.kind === "chip" && action.chip_id === "origin:here") {
        reveal.setLocatingOrigin(true);
        action = await originHereAction();
        reveal.setLocatingOrigin(false);
        if (!mountedRef.current) return;
        answer = t("origin.answer");
      }
      const quiet = answer === undefined && action.kind === "set_condition" && ["origin", "destination", "destination_same"].includes(action.key);
      const bubble: ChatMessage | undefined = answer === undefined ? undefined : { role: "user", text: answer, hasPlan: true };
      if (bubble) {
        anchor.anchorLatestUser();
        anchor.freeAnswerAnchorRef.current = false;
        setMessages(messages => [...messages, bubble]);
      }
      const removeBubble = () => { if (bubble && mountedRef.current) setMessages(messages => messages.filter(m => m !== bubble)); };
      let storedReply = false;
      void planner.apply(action, answer, (payload) => {
        if (!mountedRef.current || (quiet && !payload.request_message)) return;
        const text = payload.status === "ok" ? payload.reply_message
          : payload.status === "need_question" || payload.status === "need_experience" ? payload.question?.text
          : payload.reply_message ?? payload.notes?.[0];
        const reply = payload.reply_message ?? (payload.status === "ok" && payload.proposal_no && payload.change_note ? "" : undefined);
        const revealId = createClientTurnId();
        // /chat のストリーミングと保存された会話は、この /plan の間合いに入れない。
        if ((answer !== undefined || payload.request_message || payload.trace?.length) && text) reveal.setRevealRequest({ id: revealId, text, payload, kind: revealKind(planner.plan, payload), rowCount: planTraceEntries(payload.trace).length });
        if (!bubble) {
          const requestMessage = payload.request_message;
          if (requestMessage) {
            storedReply = true;
            anchor.anchorLatestUser();
            anchor.freeAnswerAnchorRef.current = false;
            setMessages(messages => [...messages, { role: "user", text: requestMessage, hasPlan: true }]);
          }
          if (reply !== undefined) {
            storedReply = true;
            setMessages(messages => [...messages, replyMessage(payload, reply, revealId)]);
          }
          return;
        }
        setMessages(messages => messages.flatMap((m, index) => m === bubble ? [
          ...(payload.question_message && !(messages[index - 1]?.role === "assistant" && messages[index - 1]?.text === payload.question_message) ? [{ role: "assistant" as const, text: payload.question_message, hasPlan: true, thought: planner.plan?.thought, elapsed_ms: planner.plan?.elapsed_ms, toolTrace: planTraceEntries(planner.plan?.trace) }] : []),
          m,
          ...(reply !== undefined ? [replyMessage(payload, reply, revealId)] : []),
        ] : [m]));
      }).then(
        (note) => {
          if (note === null) removeBubble();
          else if (!quiet && !bubble && !storedReply && mountedRef.current) appendPlanNote(note);
        },
        // usePlan が投げ直すのは AuthError だけ（ほかの失敗は planner.error に出る）。
        (e: unknown) => {
          removeBubble();
          if (e instanceof AuthError && mountedRef.current) onAuthError?.();
        },
      );
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 依存は意図して絞っている（planner 全体を入れると描画のたびに関数が変わり、子へ渡す onAction も毎回変わる）
    [busy, planner.apply, planner.plan, onAuthError],
  );
  // 子には「結果を待たない」関数として渡す（Promise を返す関数をイベントの props に渡さない）
  const handlePlanAction = useCallback((action: PlanAction, answer?: string) => { void runPlanAction(action, answer); }, [runPlanAction]);

  const handleFreeAnswer = () => {
    anchor.anchorLatestUser();
    anchor.freeAnswerAnchorRef.current = true;
    composer.setFreeAnswer(true);
    composer.inputRef.current?.focus({ preventScroll: true });
  };

  // ホームの「プランを相談する」：会話を用意して start_plan を送り、最初の返事を並べる。
  const startPlan = async (areas: string[] = []) => {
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
      session.setRefreshKey(k => k + 1);
      anchor.hasSubmittedRef.current = true;
      const text = payload.reply_message ?? payload.question?.text ?? payload.notes?.[0] ?? "";
      setMessages([{ role: "assistant", text, hasPlan: true }]);
    } catch (e) {
      if (e instanceof AuthError) onAuthError?.();
      else setMessages([{ role: "assistant", text: t("chat.error"), failed: true }]);
    } finally {
      setPending(false);
    }
  };

  return { handlePlanAction, handleFreeAnswer, startPlan };
}
