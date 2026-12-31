// プランの操作（/plan。LLM を通さない）：チップ・質問への回答・外す・固定・条件の変更。
// 変化の 1 行はサーバが会話に保存する（plan_note）。ここでは非表示のアンカーとして保持する。
import { useCallback } from "react";

import { AuthError } from "../../lib/auth";
import { createClientTurnId, parseHighlights } from "../../lib/chat-stream";
import { originHereAction } from "../../lib/geo";
import { useLang } from "../../lib/i18n";
import { isNewProposal, planUpdateNote, type PlanAction, type PlanPayload } from "../../lib/plan";
import { revealKind } from "../../lib/revealTiming";
import { planTraceEntries } from "../../lib/toolTrace";
import type { UsePlan } from "../../lib/usePlan";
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
  busy: boolean;
}

/** 返事の吹き出し（assistant）。プランの札（proposalPlan）と考えた過程を載せる。 */
export function replyMessage(payload: PlanPayload, reply: string, revealId: string, action: PlanAction): ChatMessage {
  return {
    role: "assistant",
    text: reply,
    proposalPlan: payload.proposal_no && isNewProposal(payload) ? payload : undefined,
    revealId,
    highlights: parseHighlights(payload.reply_highlights),
    hasPlan: true,
    thought: payload.thought,
    elapsed_ms: payload.elapsed_ms,
    toolTrace: planTraceEntries(payload.trace, action),
    replayThought: !!reply,
  };
}

// /plan の返事から、会話に出す本文を選ぶ（プランがあれば返事、質問が要れば質問文、なければメモ）。
function replyTextOf(payload: PlanPayload): string | null | undefined {
  return payload.status === "ok"
    ? payload.reply_message
    : payload.status === "need_question" || payload.status === "need_experience"
      ? payload.question?.text
      : (payload.reply_message ?? payload.notes?.[0]);
}

// 回答の吹き出しの前に聞き返しの文、後ろに返事を差し込んだ会話を返す。
function insertBubbleReplies(
  messages: ChatMessage[],
  bubble: ChatMessage,
  {
    payload,
    planner,
    reply,
    revealId,
    action,
  }: { payload: PlanPayload; planner: UsePlan; reply: string | undefined; revealId: string; action: PlanAction },
): ChatMessage[] {
  return messages.flatMap((m, index) =>
    m === bubble
      ? [
          ...(payload.question_message &&
          !(messages[index - 1]?.role === "assistant" && messages[index - 1]?.text === payload.question_message)
            ? [
                {
                  role: "assistant" as const,
                  text: payload.question_message,
                  hasPlan: true,
                  thought: planner.plan?.thought,
                  elapsed_ms: planner.plan?.elapsed_ms,
                  toolTrace: planTraceEntries(planner.plan?.trace),
                },
              ]
            : []),
          m,
          ...(reply !== undefined ? [replyMessage(payload, reply, revealId, action)] : []),
        ]
      : [m],
  );
}

// 回答の吹き出しなしで出発・到着だけを変えた操作か（静かに反映する）。
function isQuietRouteChange(action: PlanAction, answer: string | undefined): boolean {
  return (
    answer === undefined &&
    action.kind === "set_condition" &&
    ["origin", "destination", "destination_same"].includes(action.key)
  );
}

// 返事の文（案の変更で文が無いときは空文字、何も出さないなら undefined）。
function replyOf(payload: PlanPayload): string | undefined {
  return (
    payload.reply_message ?? (payload.status === "ok" && payload.proposal_no && payload.change_note ? "" : undefined)
  );
}

export function usePlanActions({ session, planner, reveal, anchor, composer, io, busy }: Options) {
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
      const quiet = isQuietRouteChange(action, answer);
      const bubble: ChatMessage | undefined =
        answer === undefined ? undefined : { role: "user", text: answer, hasPlan: true };
      if (bubble) {
        anchor.anchorLatestUser();
        anchor.freeAnswerAnchorRef.current = false;
        setMessages((messages) => [...messages, bubble]);
      }
      const removeBubble = () => {
        if (bubble && mountedRef.current) setMessages((messages) => messages.filter((m) => m !== bubble));
      };
      let storedReply = false;
      void planner
        .apply(action, answer, (payload) => {
          if (!mountedRef.current || (quiet && !payload.request_message)) return;
          const text = replyTextOf(payload);
          const reply = replyOf(payload);
          const revealId = createClientTurnId();
          // /chat のストリーミングと保存された会話は、この /plan の間合いに入れない。
          if ((answer !== undefined || payload.request_message || payload.trace?.length) && text)
            reveal.setRevealRequest({
              id: revealId,
              text,
              payload,
              kind: revealKind(planner.plan, payload),
              rowCount: planTraceEntries(payload.trace, action).length,
              action,
            });
          if (!bubble) {
            const requestMessage = payload.request_message;
            if (requestMessage) {
              storedReply = true;
              anchor.anchorLatestUser();
              anchor.freeAnswerAnchorRef.current = false;
              setMessages((messages) => [...messages, { role: "user", text: requestMessage, hasPlan: true }]);
            }
            if (reply !== undefined) {
              storedReply = true;
              setMessages((messages) => [...messages, replyMessage(payload, reply, revealId, action)]);
            }
            return;
          }
          setMessages((messages) =>
            insertBubbleReplies(messages, bubble, { payload, planner, reply, revealId, action }),
          );
        })
        .then(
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
  const handlePlanAction = useCallback(
    (action: PlanAction, answer?: string) => {
      void runPlanAction(action, answer);
    },
    [runPlanAction],
  );

  const handleFreeAnswer = () => {
    anchor.anchorLatestUser();
    anchor.freeAnswerAnchorRef.current = true;
    composer.setFreeAnswer(true);
    composer.inputRef.current?.focus({ preventScroll: true });
  };

  return { handlePlanAction, handleFreeAnswer };
}
