// 「止める」：進行中の /plan を止めるか、/chat のターンを段階に応じて止める
// （サーバが保存し終えた・本文が出始めた・まだ何も出ていない）。
import { AuthError } from "../../lib/auth";
import { getConversation, getLatestConversation, isPlanNote } from "../../lib/conversations";
import { cancelTurn } from "../../lib/plan";
import { restoredMessages } from "../chatMessages";
import type { TurnDeps, TurnRecord } from "./useTurnState";

/** 本文が出始めたあとに止めた：そこまでの返答を「保存されない」注記つきで残し、サーバへ取り消しを送る。 */
function stopWithPartialAnswer(deps: TurnDeps, controller: AbortController, record: TurnRecord) {
  const { turn, typewriter, session } = deps;
  controller.abort();
  turn.abortRef.current = null;
  typewriter.halt();
  session.setMessages((m) => [
    ...m,
    {
      role: "assistant",
      text: turn.answerRef.current,
      toolTrace: turn.toolTraceRef.current,
      hasPlan: turn.planThisTurnRef.current,
      stopped: true,
    },
  ]);
  typewriter.setStreamingText(null);
  turn.setPending(false);
  turn.setPlanThisTurn(false);
  void cancelTurn({ clientTurnId: record.clientTurnId }).catch(() => {});
}

/** 取り消せたか分からないとき、保存された履歴を読み直して画面と入力欄を合わせる（失敗したら読み込みをやり直せる状態にする）。 */
function makeReconcile(deps: TurnDeps, record: TurnRecord): () => Promise<void> {
  const { turn, session, planner, composer, io } = deps;
  const reconcile = async () => {
    try {
      const detail = await (record.conversationId === null
        ? getLatestConversation()
        : getConversation(record.conversationId));
      if (!session.mountedRef.current || session.reconcileRef.current !== reconcile) return;
      session.setMessages(detail ? restoredMessages(detail) : []);
      session.setConversationId(detail?.conversation.id ?? null);
      if (detail) io.onConversation?.(detail.conversation.id);
      if (detail?.plan) planner.receive(detail.plan);
      else planner.clear();
      const present = detail?.messages.some(
        (m) =>
          m.role === "user" &&
          !isPlanNote(m) &&
          (record.messageId !== null ? m.id === record.messageId : m.content === record.text.trim()),
      );
      composer.setInput(present ? "" : record.text);
      turn.setCancelNote(Boolean(present));
      session.reconcileRef.current = null;
      session.setLoadState("ready");
      // 読み直した履歴の末尾（残った発話と注記）が見えるように下へ送る
      requestAnimationFrame(() => {
        const el = deps.anchor.scrollContainerRef.current;
        if (el && typeof el.scrollTo === "function") el.scrollTo({ top: el.scrollHeight });
      });
    } catch (e) {
      if (!session.mountedRef.current || session.reconcileRef.current !== reconcile) return;
      if (e instanceof AuthError) io.onAuthError?.();
      session.setLoadState("failed");
    }
  };
  return reconcile;
}

/** まだ本文が出ていないうちに止めた：発話ごと取り消す。取り消せたか分からなければ履歴を読み直す。 */
async function stopBeforeAnswer(deps: TurnDeps, controller: AbortController, record: TurnRecord) {
  const { turn, typewriter, session, composer } = deps;
  controller.abort();
  if (session.messages.filter((m) => m.role === "user").length === 1 && record.conversationId !== null)
    session.setRefreshKey((k) => k + 1);
  turn.abortRef.current = null;
  typewriter.halt();
  typewriter.setStreamingText(null);
  turn.setToolTrace([]);
  turn.toolTraceRef.current = [];
  turn.setPlanThisTurn(false);
  if (turn.planThisTurnRef.current) {
    session.setMessages((m) => m.map((message) => (message === record.user ? { ...message, hasPlan: true } : message)));
    return;
  }
  const reconcile = makeReconcile(deps, record);
  let deleted = false;
  try {
    const result = await cancelTurn({ clientTurnId: record.clientTurnId });
    // pending なら、送信中の発話が保存された時点で削除される
    deleted = result.deleted === true || result.pending === true;
  } catch {
    /* Reconcile uncertain cancellation with persisted history. */
  }
  if (!session.mountedRef.current) return;
  if (deleted) {
    session.setMessages((m) => m.filter((message) => message !== record.user));
    composer.setInput(record.text);
  } else {
    session.reconcileRef.current = reconcile;
    await reconcile();
  }
}

export function useStopTurn(deps: TurnDeps) {
  const { turn, typewriter, session, planner, reveal, composer } = deps;
  return async () => {
    if (planner.busy) {
      planner.cancel();
      return;
    }
    const controller = turn.abortRef.current;
    const record = turn.turnRef.current;
    if (!controller || !record) return;
    turn.setForceTrace(true);
    typewriter.markAnswerVisible();
    const rowCount = session.messages.length;
    reveal.setSettledRows((rows) => new Set([...rows, rowCount]));
    turn.setThinkingStatus("done");
    if (record.serverDone) {
      // アニメーションを終わらせる。最後の吹き出しの作成と後始末は submit 側
      typewriter.showAll(turn.answerRef.current);
      return;
    }
    if (turn.answerRef.current) {
      stopWithPartialAnswer(deps, controller, record);
      return;
    }
    await stopBeforeAnswer(deps, controller, record);
    if (!session.mountedRef.current) return;
    turn.setPending(false);
    composer.inputRef.current?.focus();
  };
}
