// チャット画面。状態と副作用は components/chat/ の hook に分け、ここは組み立てだけを行う
//   useChatSession（発話の列・会話の id）／useConversationFlow（会話の読み込み・生成中の読み直し・切り替え）／
//   useChatTurn（送信・停止）／usePlanActions（/plan の操作）／usePlanPanel・usePlanView（プランの表示）／
//   useChatScroll（アンカー・スペーサー）／useComposer（入力欄）
// 起動時に GET /conversations/latest で最新の会話を並べ直し、送信は今回の発話だけ（履歴・プランの状態はサーバが会話から組み立てる）
// プランはパソコンは右のパネル、スマホは会話の中の要約カード＋全画面で見せる。チップ・外す・固定・前提の変更は
// /plan へ送り（LLM を通さない）、変化の1行を「（プランを更新しました：…）」として会話に出す
// 401 は onAuthError で App へ返す。最新の会話を読み終えるまでは入力できない
// 名前・ID・「ログアウト」・JA | EN は ID のボタン（44px）で開く小さなメニューに置く（390px 幅に収めるため）
// 表示中のプラン・会話の文（payload）は組んだときの言語のまま
import { useState } from "react";

import type { ChatStreamHandlers, DonePayload } from "../lib/chat-stream";
import { setLangApi, type User } from "../lib/auth";
import { rememberLang } from "../lib/langPref";
import { useLang, type Lang } from "../lib/i18n";
import {
  createConversation,
  getConversationOrNull,
  getLatestConversation,
  type ConversationDetail,
} from "../lib/conversations";
import { savePlan as defaultSavePlan, type SaveResult } from "../lib/savedPlans";
import type { PlanControls } from "./PlanPanel";
import { useIsDesktop, useIsWide } from "../lib/useIsDesktop";
import { useMobileDrawer } from "../lib/useMobileDrawer";
import { usePlan, type PostPlanFn } from "../lib/usePlan";
import { useRebuildingNotice } from "../lib/useRebuildingNotice";
import { useRoute } from "../lib/useRoute";
import { AreaMapSheet } from "./AreaMapSheet";
import { GreetingBlock, LoadFailedBlock, ScrollBottomButton, StartersBlock } from "./ChatBlocks";
import type { ChatMessage } from "./chatMessages";
import { ChatHeader } from "./chat/ChatHeader";
import { Composer } from "./chat/Composer";
import { MessageList } from "./chat/MessageList";
import { PlanBlock } from "./chat/PlanBlock";
import { PlanPanels } from "./chat/PlanPanels";
import { useChatAnchor } from "./chat/useChatAnchor";
import { useChatScroll } from "./chat/useChatScroll";
import { useChatSession, type ChatIo } from "./chat/useChatSession";
import { useChatTurn } from "./chat/useChatTurn";
import { useComposer, useRefocusWhenIdle } from "./chat/useComposer";
import { useConversationFlow } from "./chat/useConversationFlow";
import { useConversationLoader } from "./chat/useConversationLoader";
import { useOverlay } from "./chat/useOverlay";
import { usePlanActions } from "./chat/usePlanActions";
import { useStartPlan } from "./chat/useStartPlan";
import { usePlanPanel } from "./chat/usePlanPanel";
import { usePlanReveal } from "./chat/usePlanReveal";
import { usePlanView } from "./chat/usePlanView";
import { useTypewriter } from "./chat/useTypewriter";
import { Sidebar } from "./Sidebar";

interface ChatScreenProps {
  /**
   * 1ターン送信する（今回の発話だけ）。会話の id は呼び出し側が持ち、新しい会話ならサーバが作った id を
   * `handlers.onConversation` で返す。
   */
  onSend: (text: string, handlers: ChatStreamHandlers) => Promise<DonePayload>;
  /** POST /plan。テストで差し替える。既定は lib/plan.ts の postPlan。 */
  postPlan?: PostPlanFn;
  /** 起動時に最新の会話を読む。テストで差し替える。既定は lib/conversations.ts。 */
  loadLatest?: () => Promise<ConversationDetail | null>;
  /** 起動時に復元する会話の id。無ければ最新の会話を読む。 */
  initialConversationId?: number | null;
  /** id で会話を読む。404 は null。既定は getConversationOrNull。テストで差し替える。 */
  loadConversation?: (id: number) => Promise<ConversationDetail | null>;
  /** 今の会話の id が決まった（復元した・サーバが作った）ことを親へ知らせる。 */
  onConversation?: (conversationId: number) => void;
  /** ログイン中の利用者。右上に名前と ID を出す。 */
  user?: User;
  /** 右上の「ログアウト」。 */
  onLogout?: () => void;
  /** 401（セッション切れ）を受けた（/chat・/plan・会話の読み込み）。App がログイン画面へ戻す。 */
  onAuthError?: () => void;
  /** サイドバーの登録したプラン（id があれば詳細へ）。 */
  onOpenPlans?: (id?: number) => void;
  /** POST /plans/saved。テストで差し替える。既定は lib/savedPlans.ts。 */
  savePlan?: (conversationId: number, snapshotId: number) => Promise<SaveResult>;
  /** POST /conversations（「新しい相談を始める」）。テストで差し替える。既定は lib/conversations.ts。 */
  newConversation?: () => Promise<ConversationDetail>;
}

export function ChatScreen({
  onSend,
  postPlan,
  loadLatest = getLatestConversation,
  initialConversationId,
  loadConversation = getConversationOrNull,
  onConversation,
  user,
  onLogout,
  onAuthError,
  onOpenPlans,
  savePlan = defaultSavePlan,
  newConversation = createConversation,
}: ChatScreenProps) {
  const { navigate } = useRoute();
  const { t, setLang } = useLang();
  const desktop = useIsDesktop();
  const wide = useIsWide();
  const io: ChatIo = { onSend, loadLatest, loadConversation, newConversation, onConversation, onAuthError };
  const session = useChatSession(initialConversationId);
  const { messages, conversationId, loadState } = session;
  const planner = usePlan(conversationId, postPlan);
  const plan = planner.plan;
  const reveal = usePlanReveal(conversationId);
  const anchor = useChatAnchor();
  const typewriter = useTypewriter();
  const composer = useComposer(JSON.stringify([conversationId, plan?.status, plan?.question]));
  const { drawerOpen, setDrawerOpen, menuRef, drawerRef } = useMobileDrawer();
  const overlay = useOverlay(anchor.scrollContainerRef, messages.length);
  const panel = usePlanPanel({
    session,
    plan,
    onAuthError,
    savePlan,
    overlayOpen: overlay.overlayOpen,
    openOverlay: overlay.openOverlay,
  });
  const [modelRefresh, setModelRefresh] = useState(0);
  const [areaMapOpen, setAreaMapOpen] = useState(false);

  const turn = useChatTurn({
    typewriter,
    session,
    planner,
    anchor,
    composer,
    reveal,
    io,
    blocked: planner.busy || reveal.locatingOrigin || reveal.waiting,
    openPanel: () => panel.setPanelOpen(true),
    setFreeAnswer: composer.setFreeAnswer,
    bumpModelRefresh: () => setModelRefresh((k) => k + 1),
  });
  const { busy, pending } = turn;
  // 送信中か、最新の会話を読み終えていない間は入力できない。
  const inputLocked = busy || loadState !== "ready";
  useRefocusWhenIdle(busy, composer.inputRef);
  const showRebuilding = useRebuildingNotice(planner.busy);

  const view = usePlanView({ plan, messages, pending, planThisTurn: turn.planThisTurn, reveal, panel, wide });
  const started = messages.some((m) => !m.note);
  const empty = !started && !pending;
  // デスクトップの空状態は挨拶＋composer を画面の縦中央に in-flow で置く。会話が始まったら／モバイルでは bottom 固定。
  const desktopEmptyLayout = empty && desktop;
  const scroll = useChatScroll({
    anchor,
    messages,
    pending,
    streamingText: typewriter.streamingText,
    toolTrace: turn.toolTrace,
    freeAnswer: composer.freeAnswer,
    loadState,
    desktopEmptyLayout,
    plan,
    revealRequest: reveal.revealRequest,
    revealing: view.revealing,
  });

  useConversationLoader({ session, planner, anchor, io });
  const flow = useConversationFlow({
    session,
    planner,
    anchor,
    io,
    busy,
    resetForNew: () => {
      composer.setAskMode(false);
      turn.setCancelNote(false);
      scroll.setTailSpacerHeight(0);
      panel.setPanelOpen(true);
      turn.clearPlanThisTurn();
      overlay.resetOverlay();
    },
    resetForOpened: () => {
      overlay.resetOverlay();
      panel.setPanelOpen(true);
      composer.setInput("");
      turn.setCancelNote(false);
      turn.clearPlanThisTurn();
      scroll.setTailSpacerHeight(0);
    },
    closeDrawer: () => setDrawerOpen(false),
  });
  const actions = usePlanActions({ session, planner, reveal, anchor, composer, io, busy });
  const startPlan = useStartPlan({ session, planner, anchor, io, postPlan, inputLocked, setPending: turn.setPending });

  const planControls: PlanControls | null = plan
    ? {
        plan,
        busy: busy || view.revealing,
        error: planner.error,
        onAction: actions.handlePlanAction,
        onNewConversation: () => void flow.startNewConversation(),
      }
    : null;
  const handleRowSettled = (index: number, message: ChatMessage) => {
    reveal.markRowSettled(index);
    if (reveal.revealRequest && message.revealId === reveal.revealRequest.id)
      reveal.markPlanSettled(reveal.revealRequest.id);
    if (index === messages.length && !typewriter.isAnswerVisible()) typewriter.showAll(turn.answerRef.current);
  };
  // JA | EN（UserMenu）。PUT /auth/lang が通ったら画面の言語を替える。
  const changeLang = async (next: Lang) => {
    await setLangApi(next);
    rememberLang(next, false);
    setLang(next);
  };

  const planBlock =
    plan && planControls ? (
      <PlanBlock
        plan={plan}
        controls={planControls}
        view={view}
        reveal={reveal}
        panel={panel}
        planner={planner}
        messages={messages}
        conversationId={conversationId}
        pending={pending}
        busy={busy}
        wide={wide}
        overlayOpen={overlay.overlayOpen}
        showRebuilding={showRebuilding}
        composerInset={scroll.composerInset}
        planBlockRef={scroll.planBlockRef}
        onAction={actions.handlePlanAction}
        onFreeAnswer={actions.handleFreeAnswer}
      />
    ) : null;
  const composerBox = (
    <Composer
      composer={composer}
      locked={inputLocked}
      generating={pending || planner.busy}
      voiceDisabled={inputLocked || pending}
      user={user}
      modelRefresh={modelRefresh}
      onSubmit={() => void turn.submit(composer.input)}
      onStop={() => void turn.stop()}
    />
  );
  const greetingBlock = <GreetingBlock t={t} showRidge={empty && plan === null} />;
  const startersBlock = (
    <StartersBlock
      t={t}
      inputLocked={inputLocked}
      askMode={composer.askMode}
      onPlanEntry={() => setAreaMapOpen(true)}
      onAskEntry={() => {
        composer.setAskMode(true);
        composer.inputRef.current?.focus();
      }}
      onExample={(text) => void turn.submit(text)}
    />
  );
  // 最新の会話を読めなかった（401 以外）。空の会話に見せず、読み直しを促す。
  const loadFailedBlock = (
    <LoadFailedBlock
      t={t}
      onReload={() => {
        session.setLoadState("loading");
        session.setLoadEpoch((n) => n + 1);
      }}
    />
  );
  const sidebar = (
    <Sidebar
      isAdmin={user?.is_admin}
      onAdmin={() => navigate("/admin")}
      currentId={conversationId}
      busy={busy || loadState === "loading"}
      refreshKey={session.refreshKey}
      onCurrentTitle={session.setConversationTitle}
      onAuthError={onAuthError}
      onSavedChanged={panel.reset}
      onNew={() => void flow.startNewConversation()}
      onOpenConversation={flow.openConversation}
      onOpenSaved={(id) => {
        if (busy || loadState === "loading") return;
        setDrawerOpen(false);
        onOpenPlans?.(id);
      }}
    />
  );

  return (
    // 高さは h-full で確定させる（min-h-full だと内容で伸び、flex-1 の
    // スクロール領域が内容高さのまま＝スクロールせず、はみ出しは親の
    // overflow-hidden に切られて下端が読めなくなる）。
    <div className="h-full flex overflow-hidden bg-background" data-testid="chat-layout">
      <AreaMapSheet
        open={areaMapOpen}
        onClose={() => setAreaMapOpen(false)}
        onApply={(areas) => {
          setAreaMapOpen(false);
          void startPlan(areas);
        }}
      />
      {desktop && sidebar}
      {!desktop && drawerOpen && (
        <div
          data-testid="sidebar-drawer"
          className="fixed inset-0 z-50 bg-black/30"
          onClick={() => setDrawerOpen(false)}
        >
          <div
            ref={drawerRef}
            role="dialog"
            aria-modal="true"
            aria-label={t("side.menu")}
            className="h-full w-[min(78%,320px)] overflow-hidden bg-card border-r border-border [&>nav]:w-full"
            onClick={(event) => event.stopPropagation()}
          >
            {sidebar}
          </div>
        </div>
      )}
      <div
        className="chat-column relative h-full flex-1 min-w-0 flex flex-col overflow-hidden bg-background"
        data-testid="chat-screen"
      >
        <ChatHeader
          desktop={desktop}
          menuRef={menuRef}
          drawerOpen={drawerOpen}
          onOpenDrawer={() => setDrawerOpen(true)}
          conversationTitle={session.conversationTitle}
          showPlanReopen={wide && view.planReady && !panel.panelOpen}
          onReopenPlan={() => panel.setPanelOpen(true)}
          user={user}
          onLogout={onLogout}
          onChangeLang={changeLang}
        />

        {desktopEmptyLayout ? (
          <div className="flex-1 flex items-center justify-center px-5">
            <div className="w-full max-w-[680px] flex flex-col items-center text-center">
              {loadState === "failed" ? loadFailedBlock : greetingBlock}
              <div className="mt-8 w-full">{composerBox}</div>
              {loadState !== "failed" && startersBlock}
            </div>
          </div>
        ) : (
          <>
            {/* 上余白はヘッダー（56px）を避ける。下余白は composer の実測値
              （composerInset）で、伸びた入力欄にも追随する。min-h-0 が無いと
              flex アイテムが内容高さより縮めず、スクロールが効かない。 */}
            <div
              ref={anchor.scrollContainerRef}
              data-testid="chat-scroll-container"
              onPointerDown={anchor.releasePin}
              onWheel={anchor.releasePin}
              onTouchMove={anchor.releasePin}
              onKeyDown={anchor.releasePinByKey}
              className="flex-1 min-h-0 overflow-y-auto px-5 pt-20"
              style={{ paddingBottom: `${scroll.composerInset}px`, overflowAnchor: "none" }}
            >
              {/* デスクトップでは本文を中央の読み幅カラムへ寄せる。モバイルは全幅。 */}
              <div className={`w-full max-w-[680px] mx-auto ${empty ? "empty-column" : ""}`}>
                {empty && (
                  <div className="empty-mobile flex flex-col items-center text-center">
                    {loadState === "failed" ? (
                      loadFailedBlock
                    ) : (
                      <>
                        {greetingBlock}
                        {startersBlock}
                      </>
                    )}
                  </div>
                )}

                <div className="flex flex-col gap-4">
                  <MessageList
                    messages={messages}
                    turn={turn}
                    streamingText={typewriter.streamingText}
                    reveal={reveal}
                    view={view}
                    panel={panel}
                    plan={plan}
                    controls={planControls}
                    conversationId={conversationId}
                    busy={busy}
                    latestUserRef={scroll.latestUserRef}
                    planBlock={planBlock}
                    onAction={actions.handlePlanAction}
                    onResend={(m) => void turn.submit(m.text, m)}
                    onRowSettled={handleRowSettled}
                  />

                  {/* 進行中のターンで届いたプラン（本文より先に届く）。 */}
                  {pending && turn.planThisTurn && planBlock}
                  {loadState === "failed" && !empty && loadFailedBlock}
                  {turn.cancelNote && (
                    <p role="status" className="text-muted-foreground text-sm">
                      {t("chat.cancel_failed")}
                    </p>
                  )}
                  <div ref={scroll.bottomRef} data-testid="chat-tail-marker">
                    {anchor.hasSubmittedRef.current && (
                      <div
                        data-testid="chat-tail-spacer"
                        style={{ height: `${scroll.tailSpacerHeight}px` }}
                        aria-hidden
                      />
                    )}
                  </div>
                </div>
              </div>
            </div>

            {/* 下部の入力欄（画面の下辺はここの領分＝下部ナビは置かない） */}
            <div
              ref={scroll.composerBarRef}
              data-testid="chat-composer-bar"
              className="absolute bottom-0 left-0 right-0 z-30 px-4 pt-2 pb-3 bg-background group/composer"
            >
              {messages.length > 0 && scroll.showScrollBottom && (
                <ScrollBottomButton t={t} scrollContainerRef={anchor.scrollContainerRef} />
              )}
              <div className="w-full max-w-[680px] mx-auto">
                {composerBox}
                {/* 免責は ChatGPT / Claude と同じく入力欄の下に 1 行だけ */}
                {started && (
                  <p className="chat-disclaimer text-muted-foreground pt-1.5" style={{ fontSize: "0.875rem" }}>
                    {t("chat.disclaimer")}
                  </p>
                )}
              </div>
            </div>
          </>
        )}
      </div>
      <PlanPanels
        panel={panel}
        controls={planControls}
        conversationId={conversationId}
        showPanel={view.showPanel}
        showOverlay={!wide && overlay.overlayOpen && view.panelReady && planControls !== null}
        onCloseOverlay={overlay.closeOverlay}
        savePlan={savePlan}
        onSaved={() => session.setRefreshKey((k) => k + 1)}
        onAuthError={onAuthError}
      />
    </div>
  );
}
