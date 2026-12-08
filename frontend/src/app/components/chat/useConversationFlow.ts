// 会話の読み込みと切り替え：起動時の復元・生成中の読み直し・新しい会話・サイドバーからの切り替え。
import { useEffect, useRef } from "react";

import { AuthError } from "../../lib/auth";
import { useLang } from "../../lib/i18n";
import { showNotice } from "../../lib/toasts";
import type { UsePlan } from "../../lib/usePlan";
import { restoredMessages } from "../chatMessages";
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

/** 生成中の読み直しの間隔と、打ち切りまでの回数（約 2 分）。 */
const POLL_INTERVAL_MS = 3000;
const POLL_GIVE_UP = 40;

export function useConversationFlow({ session, planner, anchor, io, busy, resetForNew, resetForOpened, closeDrawer }: Options) {
  const { t } = useLang();
  const { messages, conversationId, loadState, loadEpoch, selectedIdRef, reconcileRef, mountedRef } = session;
  const { setMessages, setConversationId, setConversationTitle, setLoadState, setLoadEpoch, setRefreshKey } = session;

  // 起動時に最新の会話を読む（spec §4）。無ければ（null）空の状態から始め、最初の /chat でサーバが会話を作る。
  // 読み終える前に送信が始まっていたら上書きしない。「再読み込み」は loadEpoch を進めて読み直す。
  useEffect(() => {
    if (reconcileRef.current) {
      void reconcileRef.current();
      return;
    }
    let cancelled = false;
    let fellBack = false;
    const restoration = selectedIdRef.current != null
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
        setConversationId(detail.conversation.id);
        io.onConversation?.(detail.conversation.id);
        // plan.snapshot_id はサーバが会話の最新 snapshot の id を載せている（§5.1・M1）。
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
      void latest.loadConversation(conversationId).then((detail) => {
        if (stale || !mountedRef.current || !detail) return;
        setMessages(restoredMessages(polls >= POLL_GIVE_UP ? { ...detail, generating: false } : detail, { offerResend: true }));
        if (detail.plan) latest.planner.receive(detail.plan);
      }).catch((e: unknown) => {
        if (!stale && e instanceof AuthError) latest.onAuthError?.();
      }).finally(() => { reading = false; });
    }, POLL_INTERVAL_MS);
    return () => { stale = true; clearInterval(timer); };
  }, [working, conversationId, mountedRef, setMessages]);

  // 別の日の相談は新しい会話で（設計書 2026-10-17 §5.3）。会話を作って切り替え、発話とプランを消す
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
