// 会話の読み込み：起動時（と「再読み込み」）の復元と、生成中の発話の読み直し。
import { useEffect, useRef } from "react";

import { AuthError } from "../../lib/auth";
import { showNotice } from "../../lib/toasts";
import type { UsePlan } from "../../lib/usePlan";
import { restoredMessages } from "../chatMessages";
import type { ChatAnchor } from "./useChatAnchor";
import type { ChatIo, ChatSession } from "./useChatSession";

/** 生成中の読み直しの間隔と、打ち切りまでの回数（約 2 分）。 */
const POLL_INTERVAL_MS = 3000;
const POLL_GIVE_UP = 40;

export function useConversationLoader({
  session,
  planner,
  anchor,
  io,
}: {
  session: ChatSession;
  planner: UsePlan;
  anchor: ChatAnchor;
  io: ChatIo;
}) {
  const { messages, conversationId, loadEpoch, selectedIdRef, reconcileRef, mountedRef } = session;
  const { setMessages, setConversationId, setConversationTitle, setLoadState } = session;

  // 起動時に最新の会話を読む。無ければ（null）空の状態から始め、最初の /chat でサーバが会話を作る。
  // 読み終える前に送信が始まっていたら上書きしない。「再読み込み」は loadEpoch を進めて読み直す。
  useEffect(() => {
    if (reconcileRef.current) {
      void reconcileRef.current();
      return;
    }
    let cancelled = false;
    let fellBack = false;
    const restoration =
      selectedIdRef.current != null
        ? io.loadConversation(selectedIdRef.current).then(async (detail) => {
            if (detail || cancelled) return detail;
            // 古い会話 id が無い（404）ときは最新の会話へ。切り替わったときだけ、そのことを 1 行で知らせる。
            const latest = await io.loadLatest();
            fellBack = latest != null;
            return latest;
          })
        : io.loadLatest();
    restoration.then(
      (detail) => {
        if (cancelled) return;
        setLoadState("ready");
        if (!detail || anchor.hasSubmittedRef.current) return;
        if (fellBack) showNotice("chat.conversation_missing");
        setConversationTitle(detail.conversation.title);
        setMessages(restoredMessages(detail, { offerResend: true }));
        anchor.restoreScrollRef.current = true;
        setConversationId(detail.conversation.id);
        io.onConversation?.(detail.conversation.id);
        // plan.snapshot_id はサーバが会話の最新 snapshot の id を載せている。
        if (detail.plan) planner.receive(detail.plan);
      },
      (e: unknown) => {
        if (cancelled) return;
        if (e instanceof AuthError) io.onAuthError?.();
        else setLoadState("failed");
      },
    );
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 起動時（と「再読み込み」）に1回だけ読む
  }, [loadEpoch]);

  // 生成中（別タブ・送信直後の再読み込み）の発話は、数秒おきに会話を読み直して、返事が来たら表示する。
  // タブが見えない間は読まない。約 2 分で打ち切り、そのときは返事が来なかった発話として再送を出す。
  const working = messages.at(-1)?.working === true;
  const pollLatestRef = useRef({ loadConversation: io.loadConversation, onAuthError: io.onAuthError, planner });
  pollLatestRef.current = { loadConversation: io.loadConversation, onAuthError: io.onAuthError, planner };
  useEffect(() => {
    if (!working || conversationId === null) return;
    let polls = 0;
    let reading = false;
    let stale = false; // 会話の切り替え・完了・アンマウントのあとに届いた古い応答で、今の画面を上書きしない
    const timer = setInterval(() => {
      if (document.hidden || reading) return;
      reading = true;
      polls += 1;
      const latest = pollLatestRef.current;
      void latest
        .loadConversation(conversationId)
        .then((detail) => {
          if (stale || !mountedRef.current || !detail) return;
          setMessages(
            restoredMessages(polls >= POLL_GIVE_UP ? { ...detail, generating: false } : detail, { offerResend: true }),
          );
          if (detail.plan) latest.planner.receive(detail.plan);
        })
        .catch((e: unknown) => {
          if (!stale && e instanceof AuthError) latest.onAuthError?.();
        })
        .finally(() => {
          reading = false;
        });
    }, POLL_INTERVAL_MS);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [working, conversationId, mountedRef, setMessages]);
}
