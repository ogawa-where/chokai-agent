// /chat のストリーム（SSE）で届くイベントを、1 ターンの画面の状態へ反映するハンドラ。
import { statusFromTool } from "../../lib/beech";
import type { ChatStreamHandlers } from "../../lib/chat-stream";
import {
  traceOnPlan,
  traceOnToken,
  traceOnToolEnd,
  traceOnToolStart,
  type PendingPlanTrace,
} from "../../lib/turnTrace";
import type { ChatMessage } from "../chatMessages";
import type { TurnDeps } from "./useTurnState";

/** 注意の書き足し・重複の除去・プランの更新だけなら「直しました」は出さない（表現を直していない）。 */
const NOTE_SILENT_REASONS = new Set(["caveat", "duplicate", "plan_updated"]);

export interface TurnContext {
  clientTurnId: string;
  controller: AbortController;
  userMessage: ChatMessage;
}

/** 今も画面が追っているターンか（止めた・次のターンが始まった後に届いたイベントは捨てる）。 */
export function isCurrentTurn(deps: TurnDeps, ctx: TurnContext): boolean {
  return !ctx.controller.signal.aborted && deps.turn.turnRef.current?.clientTurnId === ctx.clientTurnId;
}

export function makeStreamHandlers(deps: TurnDeps, ctx: TurnContext): ChatStreamHandlers {
  const { turn, typewriter, session, planner, io } = deps;
  const current = () => isCurrentTurn(deps, ctx);
  // plan イベントが tool_start より先に届いたとき、plan_day の行ができるまで判断と状態を預かる。
  const pendingPlan: PendingPlanTrace = { decisions: undefined, planStatus: undefined };
  const setTrace = (trace: typeof turn.toolTraceRef.current) => {
    turn.toolTraceRef.current = trace;
    turn.setToolTrace(trace);
  };

  return {
    clientTurnId: ctx.clientTurnId,
    signal: ctx.controller.signal,
    onQueue: (position) => {
      if (current()) turn.setQueuePosition(position);
    },
    onTurn: ({ user_message_id, question_message }) => {
      if (current() && question_message) {
        session.setMessages((messages) =>
          messages.flatMap((m, index) =>
            m === ctx.userMessage &&
            !(messages[index - 1]?.role === "assistant" && messages[index - 1]?.text === question_message)
              ? [{ role: "assistant" as const, text: question_message }, m]
              : [m],
          ),
        );
      }
      if (current() && turn.turnRef.current) turn.turnRef.current.messageId = user_message_id;
    },
    onDone: () => {
      if (!current()) return;
      turn.setThinkingStatus("done");
      if (turn.turnRef.current) turn.turnRef.current.serverDone = true;
    },
    onConversation: (id) => {
      if (!current()) return;
      if (turn.turnRef.current) turn.turnRef.current.conversationId = id;
      session.setConversationId(id);
      io.onConversation?.(id);
    },
    onPlan: (payload) => {
      if (!current()) return;
      const decisions = payload.status === "ok" ? payload.decisions : undefined;
      const updated = traceOnPlan(turn.toolTraceRef.current, decisions, payload.status);
      if (updated) setTrace(updated);
      else {
        pendingPlan.decisions = decisions;
        pendingPlan.planStatus = payload.status;
      }
      turn.receivedPlanRef.current = payload;
      planner.receive(payload);
      turn.planThisTurnRef.current = true;
      turn.setPlanThisTurn(true);
      deps.openPanel();
    },
    onToken: (token) => {
      if (!current()) return;
      if (turn.replacedRef.current !== null) return;
      turn.setThinkingStatus("generating");
      const { trace, added } = traceOnToken(turn.toolTraceRef.current);
      turn.toolTraceRef.current = trace;
      if (added) turn.setToolTrace(trace);
      turn.answerRef.current += token;
      typewriter.setStreamingText((text) => text ?? "");
      typewriter.push(token);
    },
    onAnswerReplace: ({ text: replaced, reasons }) => {
      if (!current()) return;
      const rs = reasons ?? [];
      turn.revisedNoteRef.current = rs.length === 0 || rs.some((r) => !NOTE_SILENT_REASONS.has(r));
      // 流した本文をサーバが直した。まだ吐き出していない分は捨て、表示中のバブルの中身だけを差し替える
      // （バブルは作り直さない＝ちらつかない）。
      turn.replacedRef.current = replaced;
      turn.answerRef.current = replaced;
      typewriter.discardBuffered();
      typewriter.setStreamingText(replaced);
    },
    onToolStart: (payload) => {
      if (!current()) return;
      turn.setThinkingStatus(statusFromTool(payload.tool));
      // 行は積む（消さない）。同一ターンで同じツールが何度も呼ばれるので対応付けは id（= run_id）で行う。
      setTrace(traceOnToolStart(turn.toolTraceRef.current, payload, pendingPlan));
      if (payload.tool === "plan_day") {
        pendingPlan.decisions = undefined;
        pendingPlan.planStatus = undefined;
      }
    },
    onToolEnd: (payload) => {
      if (!current()) return;
      const { trace, usedPending } = traceOnToolEnd(turn.toolTraceRef.current, payload, pendingPlan);
      if (usedPending) {
        pendingPlan.decisions = undefined;
        pendingPlan.planStatus = undefined;
      }
      setTrace(trace);
    },
  };
}
