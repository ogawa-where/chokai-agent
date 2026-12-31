// プランと会話をどう並べるかの判定：プランの区画をどの発話の後ろへ置くか、保留中か、聞き返しの重複をどう省くか。
import { useMemo } from "react";

import { intakeBubble, questionBody } from "../../lib/intakeDisplay";
import { messageIndices } from "../../lib/messageIndices";
import type { PlanPayload } from "../../lib/plan";
import type { ChatMessage } from "../chatMessages";
import type { PlanPanelState } from "./usePlanPanel";
import type { PlanReveal } from "./usePlanReveal";

interface Options {
  plan: PlanPayload | null;
  messages: ChatMessage[];
  pending: boolean;
  planThisTurn: boolean;
  reveal: PlanReveal;
  panel: PlanPanelState;
  wide: boolean;
}

export function usePlanView({ plan, messages, pending, planThisTurn, reveal, panel, wide }: Options) {
  const { revealRequest, settledRows, settledPlan } = reveal;
  const traceWaiting = revealRequest?.payload === plan && !settledPlan.has(revealRequest.id);
  const chatTraceWaiting = pending
    ? planThisTurn && !settledRows.has(messages.length)
    : messages.at(-1)?.hasPlan && messages.at(-1)?.replayThought && !settledRows.has(messages.length - 1);
  const revealing = traceWaiting;
  const planReady = plan !== null && plan.status === "ok" && !revealing && !chatTraceWaiting;
  const panelReady = panel.displayedPlan?.status === "ok" && !revealing && !chatTraceWaiting;
  const showPanel = wide && panel.panelOpen && panelReady && plan !== null;
  const { latestUser, latestReply, lastPlanReply } = useMemo(() => messageIndices(messages), [messages]);
  // 聞き取り中は文だけの返事の後にも回答できるようにする。送信中と完成したプランの位置は維持する。
  const intake = plan !== null && (plan.status.startsWith("need_") || plan.status === "day_over");
  const planAnchor = !pending && intake ? latestReply : lastPlanReply;
  // 聞き返し（日付・出発時刻など）は、プランの区画が問いの文とチップを出す。同じ問いで始まる吹き出しは、
  // その問いの段落を除いた残り（同じターンの事実の段落。chat_turn は「説明文\n\n事実」でつなぐ）だけを出し、
  // 何も残らなければ吹き出しを出さない（スマホで同じ文が2回並ぶのを避ける。履歴の本文はそのまま）。
  const askInBlock =
    plan !== null && plan.status !== "ok"
      ? plan.status === "need_question"
        ? (plan.question?.text ?? "")
        : (plan.notes?.[0] ?? "")
      : "";
  const cardQuestion =
    plan?.question && intake && messages[latestReply]?.text
      ? { ...plan.question, text: questionBody(plan.question), lead: "" }
      : plan?.question;
  const withoutAsk = (text: string): string => {
    if (intake && plan?.question && plan.status === "need_question") return intakeBubble(text, plan.question);
    if (askInBlock === "" || !text.startsWith(askInBlock)) return text;
    const cut = text.indexOf("\n\n");
    return cut < 0 ? "" : text.slice(cut + 2).trim();
  };
  const guidedVisible = !panel.historical && ((!pending && planAnchor === latestReply) || (pending && planThisTurn));

  return {
    revealing,
    chatTraceWaiting,
    planReady,
    panelReady,
    showPanel,
    latestUser,
    latestReply,
    planAnchor,
    cardQuestion,
    withoutAsk,
    guidedVisible,
  };
}

export type PlanView = ReturnType<typeof usePlanView>;
