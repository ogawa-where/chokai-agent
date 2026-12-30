// 発話の送信：/chat へ 1 ターン送り、ストリームを受けて応答を確定する。失敗・断られた・二重送信もここで扱う。
import { useRef } from "react";

import { ApiError, displayText } from "../../lib/api";
import { AuthError } from "../../lib/auth";
import { isNewProposal } from "../../lib/plan";
import { createClientTurnId, parseCards, parseHighlights, type DonePayload } from "../../lib/chat-stream";
import { cancelUnansweredMessage } from "../../lib/conversations";
import { useLang } from "../../lib/i18n";
import { MAX_MESSAGE_CHARS } from "../../lib/limits";
import { initialTrace, settleScaffold, traceOnFinish } from "../../lib/turnTrace";
import { restoredMessages, type ChatMessage } from "../chatMessages";
import { isCurrentTurn, makeStreamHandlers, type TurnContext } from "./turnStreamHandlers";
import type { TurnDeps } from "./useTurnState";

/** このターンでプランが出たときに、応答の行へ載せる分。 */
function planFields({ turn }: TurnDeps) {
  const hasPlan = turn.planThisTurnRef.current;
  return {
    hasPlan,
    proposalPlan:
      hasPlan && turn.receivedPlanRef.current?.proposal_no && isNewProposal(turn.receivedPlanRef.current)
        ? turn.receivedPlanRef.current
        : undefined,
  };
}

/** ターンの始まり：画面の状態を「考え中」へ戻し、利用者の発話を並べる。 */
function beginTurn(deps: TurnDeps, raw: string, retry: ChatMessage | undefined): TurnContext {
  const { turn, typewriter, session, composer } = deps;
  deps.reveal.setRevealRequest(null);
  deps.anchor.anchorLatestUser();
  deps.anchor.freeAnswerAnchorRef.current = false;
  const userMessage: ChatMessage = { role: "user", text: raw.trim() };
  const clientTurnId = createClientTurnId();
  turn.setCancelNote(false);
  turn.setRetrying(retry !== undefined);
  turn.turnRef.current = {
    text: raw,
    clientTurnId,
    user: userMessage,
    conversationId: session.conversationId,
    messageId: null,
    serverDone: false,
  };
  session.setMessages((m) =>
    retry
      ? m
          .filter((item, index) => !(item.role === "assistant" && item.failed && m[index - 1] === retry))
          .map((item) => (item === retry ? userMessage : item))
      : [...m, userMessage],
  );
  if (!retry) composer.setInput("");
  deps.setFreeAnswer(false);
  turn.setQueuePosition(null);
  turn.setThinkingStatus("thinking");
  turn.setPending(true);
  turn.setLiveThought({});
  turn.setForceTrace(false);
  typewriter.begin();
  // 読み取りも同じログに積み、最初のツールか本文で完了にする。
  turn.toolTraceRef.current = initialTrace(clientTurnId);
  turn.setToolTrace(turn.toolTraceRef.current);
  turn.planThisTurnRef.current = false;
  turn.setPlanThisTurn(false);
  turn.answerRef.current = "";
  turn.replacedRef.current = null;
  turn.revisedNoteRef.current = true;
  const controller = new AbortController();
  turn.abortRef.current = controller;
  return { clientTurnId, controller, userMessage };
}

/** 受信が終わったあと：本文を吐き切るのを待ち、確定した応答のバブルへ差し替える。 */
async function completeTurn(deps: TurnDeps, ctx: TurnContext, done: DonePayload, emptyAnswer: string) {
  const { turn, typewriter, session } = deps;
  if (!isCurrentTurn(deps, ctx)) return;
  if (turn.turnRef.current) turn.turnRef.current.serverDone = true;
  turn.setLiveThought({ thought: done.thought, elapsed_ms: done.elapsed_ms });
  turn.setThinkingStatus("done");
  // 受信は完了しても、段が畳まれるまでは停止ボタンと同じターンを保つ。
  if (!typewriter.isAnswerVisible()) await typewriter.waitDrained();
  if (!isCurrentTurn(deps, ctx)) return;
  typewriter.startFinalizing();
  // 吐き切りを待ってから確定バブルへ差し替える。これが無いと done の瞬間に未表示分が飛ぶ。
  if (typewriter.hasUndisplayed()) {
    typewriter.ensure();
    await typewriter.waitDrained();
  }
  if (!session.mountedRef.current || ctx.controller.signal.aborted) return;
  // あとからのツール呼び出しで外した「まとめています」が、本文が一括で差し替わって戻らないことがある。
  // ツールを使ったターンなら、確定時に必ず「まとめました」を（言い直しの行の前に）置く。
  turn.toolTraceRef.current = traceOnFinish(turn.toolTraceRef.current, {
    replaced: turn.replacedRef.current !== null && turn.revisedNoteRef.current,
  });
  turn.setToolTrace(turn.toolTraceRef.current);
  typewriter.setStreamingText(null);
  session.setMessages((m) => [
    ...m,
    {
      role: "assistant",
      text: turn.answerRef.current || emptyAnswer,
      toolTrace: turn.toolTraceRef.current,
      replayThought: true,
      highlights: parseHighlights(done.highlights),
      cards: parseCards(done.cards),
      thought: done.thought,
      elapsed_ms: done.elapsed_ms,
      citations: done.citations ?? [],
      finishReason: done.finish_reason,
      ...planFields(deps),
    },
  ]);
}

/** 同じ発話はもうサーバに届いている（二重送信）。エラーも再送もせず、会話を読み直して保存済みの応答を出す。 */
async function recoverDuplicate(deps: TurnDeps, ctx: TurnContext) {
  const { turn, typewriter, session, io } = deps;
  const stale = turn.turnRef.current;
  turn.turnRef.current = null;
  turn.setThinkingStatus("done");
  typewriter.setStreamingText(null);
  try {
    // 会話 id がまだ無い（新規会話の 1 通目）なら、できたばかりの最新の会話を読む（停止の読み直しと同じ）
    const detail = await (stale?.conversationId == null ? io.loadLatest() : io.loadConversation(stale.conversationId));
    if (session.mountedRef.current && !ctx.controller.signal.aborted && detail) {
      session.setMessages(restoredMessages(detail));
      session.setConversationId(detail.conversation.id);
      session.setConversationTitle(detail.conversation.title);
      io.onConversation?.(detail.conversation.id);
      if (detail.plan) deps.planner.receive(detail.plan);
      session.setRefreshKey((k) => k + 1);
    }
  } catch (reload) {
    if (reload instanceof AuthError) io.onAuthError?.();
  }
}

/** 送信が失敗した：断られた発話は入力欄へ戻し、通信失敗は会話に残して再送できるようにする。 */
async function failTurn(
  deps: TurnDeps,
  ctx: TurnContext,
  e: unknown,
  raw: string,
  retry: ChatMessage | undefined,
  errorText: string,
) {
  const { turn, typewriter, session, composer, io } = deps;
  if (!session.mountedRef.current || ctx.controller.signal.aborted || (e instanceof Error && e.name === "AbortError"))
    return;
  if (!isCurrentTurn(deps, ctx)) return;
  if (e instanceof ApiError && e.code === "turn_already_sent") return recoverDuplicate(deps, ctx);
  if (e instanceof ApiError && (e.code === "too_long" || e.status === 413 || e.status === 422)) {
    // 断られた発話は失敗の吹き出しにしない。発話を取り下げ、文を入力欄へ戻して直せるようにする
    typewriter.setStreamingText(null);
    session.setMessages((m) =>
      retry ? m.map((item) => (item === ctx.userMessage ? retry : item)) : m.filter((item) => item !== ctx.userMessage),
    );
    composer.setInput(raw);
    composer.setRejected({ long: e.code === "too_long" || e.status === 413, text: e.message });
    return;
  }
  if (e instanceof ApiError && e.code === "model_switching") deps.bumpModelRefresh();
  turn.setThinkingStatus("done");
  if (e instanceof AuthError) {
    // セッション切れ。失敗の吹き出しは出さず、App がログイン画面へ戻す。
    typewriter.setStreamingText(null);
    io.onAuthError?.();
    return;
  }
  // 通信失敗は会話に残し、その利用者の発話から同じ文を再送できる。
  // 「まとめています」のまま残さない（途中で切れたターンでも進行中の行にしない）。
  turn.toolTraceRef.current = settleScaffold(turn.toolTraceRef.current);
  typewriter.setStreamingText(null);
  session.setMessages((m) => [
    ...m.map((item) => (item === ctx.userMessage ? { ...item, failed: true } : item)),
    {
      role: "assistant",
      text: displayText(e, errorText),
      toolTrace: turn.toolTraceRef.current,
      replayThought: true,
      failed: true,
      ...planFields(deps),
    },
  ]);
}

export function useSubmitTurn(deps: TurnDeps) {
  const { turn, session, io } = deps;
  const { t } = useLang();
  const resendCheckRef = useRef(false);
  const busy = turn.pending || deps.blocked;

  /** 再送の前に、まだサーバが生成中でないか確かめる。生成中に取り消すと、返事だけが残って発話が消える。 */
  const resendBlocked = async (): Promise<boolean> => {
    if (resendCheckRef.current) return true;
    resendCheckRef.current = true;
    const latest = await io.loadConversation(session.conversationId!).catch(() => null);
    resendCheckRef.current = false;
    // 生成中なら再送せず「返答を作っています」に戻す（読み直しが返事を表示する）。
    if (latest?.generating && session.mountedRef.current) {
      session.setMessages(restoredMessages(latest, { offerResend: true }));
      return true;
    }
    return false;
  };

  return async (raw: string, retry?: ChatMessage) => {
    const text = raw.trim();
    if (!text || busy || turn.abortRef.current || session.loadState !== "ready" || [...text].length > MAX_MESSAGE_CHARS)
      return;
    const resend = retry?.serverId != null && session.conversationId != null;
    if (resend && (await resendBlocked())) return;
    deps.composer.setRejected(null);
    const firstTurn = !session.messages.some((message) => message.role === "user");
    const ctx = beginTurn(deps, raw, retry);
    try {
      // 再読み込みで戻した発話の再送：サーバに返事のない古い発話が残っているので、先に取り消す
      // （再送は新しい発話になるため、そのままだと同じ文が 2 つ並ぶ）。取り消せなくても送信は続ける。
      if (resend) {
        try {
          await cancelUnansweredMessage(session.conversationId!, retry.serverId!);
        } catch (e) {
          if (e instanceof AuthError) throw e;
        }
      }
      const done = await io.onSend(text, makeStreamHandlers(deps, ctx));
      await completeTurn(deps, ctx, done, t("chat.empty_answer"));
    } catch (e) {
      await failTurn(deps, ctx, e, raw, retry, t("chat.error"));
    } finally {
      if (
        firstTurn &&
        turn.turnRef.current?.conversationId != null &&
        session.mountedRef.current &&
        !ctx.controller.signal.aborted
      )
        session.setRefreshKey((k) => k + 1);
      if (turn.abortRef.current === ctx.controller && session.mountedRef.current) {
        turn.abortRef.current = null;
        turn.setPending(false);
        turn.setRetrying(false);
        turn.setToolTrace([]);
        turn.setPlanThisTurn(false);
      }
    }
  };
}
