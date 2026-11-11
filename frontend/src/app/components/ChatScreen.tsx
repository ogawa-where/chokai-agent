import { AreaMapSheet } from "./AreaMapSheet";
import { keepHyphenated } from "../lib/nowrap";
import { ProposalComparison } from "./ProposalComparison";
import { VoiceInputButton } from "./VoiceInputButton";
import { ModelBadge } from "./ModelBadge";
import { ApiError } from "../lib/api";
import { originHereAction } from "../lib/geo";
import { PlanChips } from "./PlanPanel";
import { NoPlanDetails } from "./PlanItinerary";
import { revealKind, type RevealKind } from "../lib/revealTiming";
import { ExperienceOptions } from "./ExperienceOptions";
// 丸い入力欄と吹き出しで会話を整える。
import { InlineAnswer } from "./InlineAnswer";
import { questionBody, intakeBubble } from "../lib/intakeDisplay";
import { QuestionCard } from "./QuestionCard";
import { ConditionSummary } from "./ConditionList";
// チャット画面（oc2026 frontend/src/app/components/ChatScreen.tsx の移植・06編 §5 Step 6）。
//
// 残したもの: メッセージ列・composer（日本語 IME 対策込み）・タイプライター・
// スクロールアンカリング＆末尾スペーサー・最下部ボタン・思考中表示・
// エラーの会話内表示・空状態の挨拶とスターター。
// 落としたもの: 認証（publicId）・推薦カード・プラン案・
// 初期嗜好パネル・縮退帯（oc2026 固有。06編 §2.4）。
// 足したもの: サイドバーでの会話切替・ツール実行トレース（FR-1.4）・出典リスト。
// 会話はサーバが持つ（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §4）。
// 起動時に GET /conversations/latest で最新の会話（発話・プラン・会話の id）を並べ直し、
// 送信は今回の発話だけ（履歴・プランの状態はサーバが会話から組み立てる）。
// Stage 2（docs/21 §8・D4）: 1日プラン。/chat の `plan` イベントでプランを受け取り、
// パソコンは右のパネル、スマホは会話の中の要約カード＋全画面で見せる。チップ・外す・
// 固定・前提の変更は /plan へ送り（LLM を通さない）、変化の1行を
// 「（プランを更新しました：…）」として会話に出す（§7.2。保存はサーバが行う）。
// ログイン（spec §3.3・計画2 Task 4）: 右上に名前・ID・「ログアウト」。401 は onAuthError で
// App へ返し、ログイン画面へ戻す。最新の会話を読み終えるまでは入力できない。
// 登録とマイプラン（spec §5.1・計画3 Task 3）: 登録したプランはサイドバーから開く。名前・ID・
// 「ログアウト」は ID のボタン（44px）で開く小さなメニューへ移した（390px 幅に収めるため）。
// 「このプランを登録」は今のプランの plan.snapshot_id を POST /plans/saved へ送る（/plan・/chat・
// 会話の読み込みのどれもサーバが plan に snapshot_id を載せる。計画3 最終レビュー M1）。
// 英語（spec §7・計画6 Task 5）: 固定の文は lib/i18n の t。UserMenu の中に JA | EN（44px）を置き、
// 押したら PUT /auth/lang → 画面の言語を替える（切り替えの案内文は出さない。研究者 2026-10-29）。
// 表示中のプラン・会話の文（payload）は組んだときの言語のまま（Review Focus 5）。
import { BeechThinking } from "./BeechThinking";
import { statusFromTool, type BeechStatus } from "../lib/beech";

import { useRoute } from "../lib/useRoute";
import { Sidebar } from "./Sidebar";
import { HomeForest } from "./HomeForest";
import type { KeyboardEvent as ReactKeyboardEvent } from "react";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from "lucide-react";

import {
  CHAT_ANCHOR_TOP_OFFSET,
  COMPOSER_GAP,
  DEFAULT_COMPOSER_INSET,
  calculateChatTailSpacerHeight,
  isFarFromChatBottom,
  prefersReducedMotion,
  resolveScrollBehavior,
  takeTypewriterStep,
} from "../lib/chat-layout";
import { createClientTurnId, parseCards, parseHighlights, type AnswerCard } from "../lib/chat-stream";
import { AnswerCards } from "./AnswerCards";
import type {
  ChatStreamHandlers,
  Citation,
  DonePayload,
  FinishReason,
  Highlight,
} from "../lib/chat-stream";
import { AuthError, setLangApi, type User } from "../lib/auth";
import { t, useLang, type Lang, type TKey } from "../lib/i18n";
import {
  createConversation,
  getLatestConversation,
  getConversation,
  getProposals,
  type Proposal,
  getConversationOrNull,
  isPlanNote,
  type ConversationDetail,
} from "../lib/conversations";
import { savePlan as defaultSavePlan, type SaveResult } from "../lib/savedPlans";
import { postPlan as defaultPostPlan, cancelTurn, planUpdateNote, type PlanAction, type PlanPayload } from "../lib/plan";
import { useIsDesktop, useIsWide } from "../lib/useIsDesktop";
import { usePlan, type PostPlanFn } from "../lib/usePlan";
import { AssistantAnswer } from "./AssistantAnswer";
import {
  NewConversationSuggest,
  PlanOverlay,
  PlanPanel,
  PlanSummaryCard,
  type PlanControls,
  type SaveState,
} from "./PlanPanel";
import { ToolTrace, planTraceEntries, type ToolTraceEntry } from "./ToolTrace";


export interface ChatMessage {
  proposalPlan?: PlanPayload;
  role: "user" | "assistant";
  text: string;
  /** そのターンのツール実行トレース（表示専用。LLM へは送らない）。 */
  toolTrace?: ToolTraceEntry[];
  revealId?: string;
  replayThought?: boolean;
  highlights?: Highlight[];
  /** 答えの下のカード（天気・場所。計画83）。done と保存された meta の cards。 */
  cards?: AnswerCard[];
  thought?: string | null;
  elapsed_ms?: number | null;
  /** done.citations（04編 §4.5-4）。データとして保持し、画面には表示しない。 */
  citations?: Citation[];
  finishReason?: FinishReason;
  /** 通信・サーバ側の失敗を会話の中に置いたバブル（表示専用。サーバには残らない）。 */
  failed?: boolean;
  /**
   * /plan の操作の「（プランを更新しました：…）」の1行（role は user・meta.kind plan_note）。
   * 画面には表示せず、プランを移動するアンカーとして保持する。会話への保存はサーバが行う（§7.2）。
   */
  note?: boolean;
  /** このターンで plan イベントを受け取った（聞き返しの表示判定に使う）。 */
  hasPlan?: boolean;
  /** サーバが answer_replace で本文を直した（トレースに記録）。 */
}

interface ChatScreenProps {
  /**
   * 1ターン送信する（今回の発話だけ）。会話の id は呼び出し側が持ち、新しい会話なら
   * サーバが作った id を `handlers.onConversation` で返す。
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
  /** ログイン中の利用者。右上に名前と ID を出す（spec §3.3）。 */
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

// 質問の入口を選んだ後の例文。押すとそのまま送信する。
const QUESTION_EXAMPLES: TKey[] = ["chat.starter3", "chat.starter4", "chat.season_question"];

/** 固定ヘッダー（56px）の下へ発話をアンカーするための上端余白。 */
const TOP_OFFSET = CHAT_ANCHOR_TOP_OFFSET;
const ANCHOR_DURATION_MS = 380;

const NOTE_SILENT_REASONS = new Set(["caveat", "duplicate", "plan_updated"]);

/** 保存された会話を画面のメッセージ列に戻す。
 * cancelled assistant messages are normal replies, including their durable plan anchor. */
function restoredMessages(detail: ConversationDetail): ChatMessage[] {
  const replied = new Set(detail.messages.filter(m => m.role === "assistant")
    .map(m => (m.meta?.plan_payload as PlanPayload | undefined)?.snapshot_id).filter(Boolean));
  return detail.messages.map((m) =>
    isPlanNote(m)
      ? typeof m.meta.answer === "string"
        ? { role: "user", text: m.meta.answer, hasPlan: true, proposalPlan: replied.has((m.meta.plan_payload as PlanPayload | undefined)?.snapshot_id) ? undefined : m.meta.plan_payload as PlanPayload | undefined }
        : { role: "user", text: m.content, note: true, proposalPlan: replied.has((m.meta.plan_payload as PlanPayload | undefined)?.snapshot_id) ? undefined : m.meta.plan_payload as PlanPayload | undefined }
      : { role: m.role, text: m.content, proposalPlan: m.meta?.plan_payload as PlanPayload | undefined, toolTrace: planTraceEntries(m.meta?.trace), highlights: parseHighlights(m.meta?.highlights), cards: parseCards(m.meta?.cards), thought: typeof m.meta?.thought === "string" ? m.meta.thought : undefined, elapsed_ms: typeof m.meta?.elapsed_ms === "number" ? m.meta.elapsed_ms : undefined, hasPlan: m.meta?.plan === true || m.meta?.kind === "plan_reply" || m.meta?.kind === "plan_question" },
  );
}

/** 末尾の余白（chat-tail-spacer）を除いた高さ。余白だけが下に残っているときは「下に内容がある」と見なさない。 */
function contentScrollHeight(container: HTMLElement): number {
  const spacer = container.querySelector<HTMLElement>('[data-testid="chat-tail-spacer"]');
  return container.scrollHeight - (spacer?.offsetHeight ?? 0);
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
  const { t, lang, setLang } = useLang();
  // 言語を切り替えた直後の1行（切り替え先の言語。Review Focus 5）。
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<number | null>(null);
  // 最新の会話の読み込み。読み終えるまで入力欄・スターターは押せない（読み込みと
  // 競って新しい会話を作らせない）。失敗したら空の会話ではなく「再読み込み」を出す。
  const [loadState, setLoadState] = useState<"loading" | "ready" | "failed">("loading");
  const [loadEpoch, setLoadEpoch] = useState(0);
  const selectedIdRef = useRef(initialConversationId);
  const [conversationTitle, setConversationTitle] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const menuRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!drawerOpen) return;
    drawerRef.current?.querySelector<HTMLButtonElement>('[data-testid="sidebar-new"]')?.focus();
    const close = (event: KeyboardEvent) => { if (event.key === "Escape" && !event.defaultPrevented) setDrawerOpen(false); };
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("keydown", close); menuRef.current?.focus(); };
  }, [drawerOpen]);
  const [cancelNote, setCancelNote] = useState(false);
  const reconcileRef = useRef<(() => Promise<void>) | null>(null);
  const planner = usePlan(conversationId, postPlan);
  const [revealRequest, setRevealRequest] = useState<{ text: string; payload: PlanPayload; kind: RevealKind; rowCount: number; id: string } | null>(null);
  // 履歴はすぐ表示し、ライブの本文・カードだけを ToolTrace の確定通知まで保留する。
  const [settledRows, setSettledRows] = useState<Set<number>>(new Set());
  const [settledPlan, setSettledPlan] = useState<Set<string>>(new Set());
  const [forceTrace, setForceTrace] = useState(false);
  const answerVisibleRef = useRef(false);
  const planTrace = planTraceEntries(revealRequest?.payload.trace);

  useEffect(() => { setRevealRequest(null); setSettledRows(new Set()); setSettledPlan(new Set()); }, [conversationId]);
  // 進行中のターンで plan イベントを受け取ったか（要約カードを応答の下に出す）。
  const [planThisTurn, setPlanThisTurn] = useState(false);
  const planThisTurnRef = useRef(false);
  const receivedPlanRef = useRef<PlanPayload | undefined>(undefined);
  const [panelOpen, setPanelOpen] = useState(true);
  const [overlayOpen, setOverlayOpen] = useState(false);
  const [freeAnswer, setFreeAnswer] = useState(false);
  const questionIdentity = JSON.stringify([conversationId, planner.plan?.status, planner.plan?.question]);
  useEffect(() => setFreeAnswer(false), [questionIdentity]);
  const handleFreeAnswer = () => {
    anchorLatestUser();
    freeAnswerAnchorRef.current = true;
    setFreeAnswer(true);
    inputRef.current?.focus({ preventScroll: true });
  };
  const [askMode, setAskMode] = useState(false);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const [thinkingStatus, setThinkingStatus] = useState<BeechStatus>("thinking");
  const [locatingOrigin, setLocatingOrigin] = useState(false);
  const busy = pending || planner.busy || locatingOrigin || Boolean(revealRequest && !settledPlan.has(revealRequest.id));
  const [streamingText, setStreamingText] = useState<string | null>(null);
  const [liveThought, setLiveThought] = useState<Pick<DonePayload, "thought" | "elapsed_ms">>({});
  const [queuePosition, setQueuePosition] = useState<number | null>(null);
  const [toolTrace, setToolTrace] = useState<ToolTraceEntry[]>([]);
  const desktop = useIsDesktop();
  const wide = useIsWide();
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [tailSpacerHeight, setTailSpacerHeight] = useState(0);
  // composer は会話ログの上に重なる（absolute）。覆われた分をスクロール領域の
  // padding-bottom として実測で確保する（入力欄は打つほど伸びるので固定値では
  // 最終行が composer の下に隠れる）。
  const [composerInset, setComposerInset] = useState(DEFAULT_COMPOSER_INSET);
  // 画面サイズ・ソフトキーボードでスクロール領域の高さが変わったら、末尾の
  // スペーサーを測り直すための再計算トリガー。
  const [viewportEpoch, setViewportEpoch] = useState(0);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const latestUserRef = useRef<HTMLDivElement>(null);
  const freeAnswerAnchorRef = useRef(false);
  useEffect(() => () => anchorCancelRef.current?.(), []);
  // 利用者が自分でスクロールしたら、発話を固定する追従をやめる。
  const releasePin = () => { pinnedRef.current = false; };
  const releasePinByKey = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (["PageUp", "PageDown", "Home", "End", "ArrowUp", "ArrowDown", " "].includes(e.key) && !(e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLInputElement)) releasePin();
  };
  const preservedScrollTopRef = useRef<number | null>(null);
  const anchorLatestUser = () => {
    hasSubmittedRef.current = true;
    shouldAnchorUserRef.current = true;
    pinnedRef.current = true;
    spacerAdjustRunsRef.current = 0;
    revealPlanRef.current = false;
  };
  const planBlockRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const composerBarRef = useRef<HTMLDivElement>(null);
  const shouldAnchorUserRef = useRef(false);
  // 送信後は、利用者が自分でスクロールするまで最新の発話をヘッダー直下に保つ。
  const pinnedRef = useRef(false);
  const anchorAnimatingUntilRef = useRef(0);
  const anchorCancelRef = useRef<(() => void) | null>(null);
  const hasSubmittedRef = useRef(false);
  const turnRef = useRef<{ text: string; clientTurnId: string; user: ChatMessage; conversationId: number | null; messageId: number | null; serverDone: boolean } | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const streamBufferRef = useRef("");
  const answerRef = useRef("");
  // answer_replace で届いた本文（届いたら以後の token は捨てる）。
  const replacedRef = useRef<string | null>(null);
  const revisedNoteRef = useRef(true);
  const toolTraceRef = useRef<ToolTraceEntry[]>([]);
  const typewriterTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const finalizingRef = useRef(false);
  const drainedRef = useRef<(() => void) | null>(null);
  const mountedRef = useRef(true);
  // 末尾スペーサーの再調整回数（送信サイクルごとにリセット）。スクロール領域の
  // 高さが確定した今は1回で収束するが、将来レイアウトが崩れて
  // 「スペーサー追加→clientHeight増→スペーサー再拡大…」に戻ったときに
  // Maximum update depth まで走らせないための安全弁として残す。
  const spacerAdjustRunsRef = useRef(0);

  const ensureTypewriter = () => {
    if (!answerVisibleRef.current || typewriterTimerRef.current !== null) return;
    typewriterTimerRef.current = setInterval(() => {
      const [next, rest] = takeTypewriterStep(
        streamBufferRef.current,
        finalizingRef.current,
      );
      streamBufferRef.current = rest;
      if (next) setStreamingText((current) => `${current ?? ""}${next}`);
      if (!rest) {
        clearInterval(typewriterTimerRef.current!);
        typewriterTimerRef.current = null;
        drainedRef.current?.();
        drainedRef.current = null;
      }
    }, 16);
  };

  useEffect(
    () => () => {
      mountedRef.current = false;
      abortRef.current?.abort();
      if (typewriterTimerRef.current !== null) clearInterval(typewriterTimerRef.current);
      drainedRef.current?.();
      drainedRef.current = null;
    },
    [],
  );

  // 起動時に最新の会話を読む（spec §4）。無ければ（null）空の状態から始め、最初の
  // /chat でサーバが会話を作る。読み終える前に送信が始まっていたら上書きしない。
  // 「再読み込み」は loadEpoch を進めて読み直す。
  useEffect(() => {
    if (reconcileRef.current) {
      void reconcileRef.current();
      return;
    }
    let cancelled = false;
    const restoration = selectedIdRef.current != null
      ? loadConversation(selectedIdRef.current).then((detail) => detail ?? (cancelled ? null : loadLatest()))
      : loadLatest();
    restoration.then(
      (detail) => {
        if (cancelled) return;
        setLoadState("ready");
        if (!detail || hasSubmittedRef.current) return;
        setConversationTitle(detail.conversation.title);
        setMessages(restoredMessages(detail));
        setConversationId(detail.conversation.id);
        onConversation?.(detail.conversation.id);
        // plan.snapshot_id はサーバが会話の最新 snapshot の id を載せている（§5.1・M1）。
        if (detail.plan) planner.receive(detail.plan);
      },
      (e: unknown) => {
        if (cancelled) return;
        if (e instanceof AuthError) onAuthError?.();
        else setLoadState("failed");
      },
    );
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 起動時（と「再読み込み」）に1回だけ読む
  }, [loadEpoch]);

  // 入力欄は打った分だけ伸びる（composer-input の max-height で頭打ち）。
  // 高さは中身にしか依存しないので、描画前に測って詰める。
  useLayoutEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [input]);

  const resolveLatestUser = () => {
    const container = scrollContainerRef.current;
    const row = latestUserRef.current;
    const candidates = freeAnswerAnchorRef.current
      ? container?.querySelectorAll<HTMLElement>('[data-testid="chat-question"], [data-testid="inline-answer"], [data-testid="chat-message-assistant"]')
      : null;
    return candidates?.length ? candidates[candidates.length - 1]
      : row?.querySelector<HTMLElement>('[data-testid="chat-message-user"]')
        ?? (row && Array.from(container!.querySelectorAll<HTMLElement>('[data-testid="chat-message-assistant"], [data-testid="chat-plan-block"]')).find(el => Boolean(row.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)))
        ?? null;
  };
  // アンカー済みの発話がヘッダー直下からずれていたら、スクロール位置だけ直す。
  const pinLatestUser = () => {
    const container = scrollContainerRef.current;
    const latestUser = resolveLatestUser();
    if (!pinnedRef.current || !container || !latestUser || shouldAnchorUserRef.current || Date.now() < anchorAnimatingUntilRef.current) return;
    const delta = latestUser.getBoundingClientRect().top - container.getBoundingClientRect().top - TOP_OFFSET;
    if (Math.abs(delta) > 1) container.scrollTop += delta;
  };
  // 上のブロックの高さが（質問の挿入・画像の読み込みなどで）後から変わっても、位置を保つ。
  useEffect(() => {
    const content = scrollContainerRef.current?.firstElementChild;
    if (!content || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(pinLatestUser);
    observer.observe(content);
    return () => observer.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- pinLatestUser は ref だけを読む
  }, [loadState]);

  // 最終ターンの下にスクロール余地を作ってから、送信した発話をヘッダー下へ
  // アンカーする（Claude / ChatGPT 型）。応答追加ではスペーサーだけ縮め、
  // スクロール位置は動かさない ＝ 発話は上端に留まり、応答が下へ伸びていく。
  useLayoutEffect(() => {
    const container = scrollContainerRef.current;
    const latestUser = resolveLatestUser();
    const tail = bottomRef.current;
    if (!hasSubmittedRef.current || !container || !latestUser || !tail) return;

    if (preservedScrollTopRef.current !== null) {
      // 滑らかに動かしている最中（約 0.8 秒）は位置を戻さない：戻すと動きが途中で止まる（実機 2026-10-31）。
      if (!pinnedRef.current && Date.now() >= anchorAnimatingUntilRef.current && container.scrollTop !== preservedScrollTopRef.current) container.scrollTop = preservedScrollTopRef.current;
      preservedScrollTopRef.current = null;
    }
    // 縮小で scrollTop が最大値に丸められないだけの余地も残す。
    const nextSpacerHeight = Math.max(calculateChatTailSpacerHeight(
      container.clientHeight,
      TOP_OFFSET,
      Math.max(0, tail.offsetTop - latestUser.offsetTop),
      composerInset,
    ), shouldAnchorUserRef.current || container.scrollHeight === 0 ? 0 : tailSpacerHeight + container.scrollTop + container.clientHeight - container.scrollHeight);
    if (
      Math.abs(nextSpacerHeight - tailSpacerHeight) > 1 &&
      // 動かしている最中はスペーサーを縮めない（終点が手前に引き戻される）。
      !(nextSpacerHeight < tailSpacerHeight && Date.now() < anchorAnimatingUntilRef.current) &&
      spacerAdjustRunsRef.current < 3
    ) {
      // スペーサーを先に DOM へ反映させ、再実行された回でアンカーする
      // （余地が無い状態で飛ばすと最下部で止まり、発話が上端に着かない）。
      spacerAdjustRunsRef.current += 1;
      preservedScrollTopRef.current = container.scrollTop;
      setTailSpacerHeight(nextSpacerHeight);
      return;
    }
    spacerAdjustRunsRef.current = 0;

    if (!shouldAnchorUserRef.current) {
      pinLatestUser();
      return;
    }
    shouldAnchorUserRef.current = false;
    // scroll-margin-top（= TOP_OFFSET）ぶん手前で止まるので、固定ヘッダーに
    // 潜り込まない。ブラウザ任せにすることで、スクロール可能な祖先の取り違えや
    // 端数の計算ずれを持ち込まない。
    latestUser.style.scrollMarginTop = `${TOP_OFFSET}px`;
    if (prefersReducedMotion()) {
      anchorAnimatingUntilRef.current = 0;
      latestUser.scrollIntoView({ behavior: resolveScrollBehavior(true), block: "start" });
      return;
    }
    // ブラウザ任せの smooth はストリーミング中のレイアウト変化で途中で止まる
    // ことがあるため、rAF で自前に動かす（約 380ms・ease-out）。利用者が
    // 触れたら止める。
    anchorAnimatingUntilRef.current = Date.now() + ANCHOR_DURATION_MS + 120;
    animateAnchor(container, latestUser);
  }, [
    composerInset,
    freeAnswer,
    messages,
    pending,
    streamingText,
    tailSpacerHeight,
    toolTrace,
    viewportEpoch,
  ]);

  const animateAnchor = (container: HTMLElement, target: HTMLElement) => {
    anchorCancelRef.current?.();
    const start = container.scrollTop;
    const startedAt = performance.now();
    let frame = 0;
    let cancelled = false;
    const cancel = () => {
      cancelled = true;
      cancelAnimationFrame(frame);
      anchorAnimatingUntilRef.current = 0;
      container.removeEventListener("wheel", cancel);
      container.removeEventListener("touchstart", cancel);
      anchorCancelRef.current = null;
    };
    anchorCancelRef.current = cancel;
    container.addEventListener("wheel", cancel, { passive: true });
    container.addEventListener("touchstart", cancel, { passive: true });
    const step = (now: number) => {
      if (cancelled) return;
      // 終点は毎フレーム測り直す（スペーサーや応答の伸びに追随）。
      const dest = Math.max(0, Math.min(
        container.scrollHeight - container.clientHeight,
        container.scrollTop + target.getBoundingClientRect().top - container.getBoundingClientRect().top - TOP_OFFSET,
      ));
      const t = Math.min(1, (now - startedAt) / ANCHOR_DURATION_MS);
      const eased = 1 - Math.pow(1 - t, 3);
      container.scrollTop = start + (dest - start) * eased;
      if (t < 1) frame = requestAnimationFrame(step);
      else {
        cancel();
        pinLatestUser();
      }
    };
    frame = requestAnimationFrame(step);
  };

  const submit = async (raw: string, retry?: ChatMessage) => {
    const text = raw.trim();
    if (!text || busy || abortRef.current || loadState !== "ready") return;
    setRevealRequest(null);
    const firstTurn = !messages.some((message) => message.role === "user");
    anchorLatestUser();
    freeAnswerAnchorRef.current = false;
    const userMessage: ChatMessage = { role: "user", text };
    const clientTurnId = createClientTurnId();
    setCancelNote(false);
    turnRef.current = { text: raw, clientTurnId, user: userMessage, conversationId, messageId: null, serverDone: false };
    setMessages((m) => retry ? m.filter((item, index) => !(item.role === "assistant" && item.failed && m[index - 1] === retry))
      .map(item => item === retry ? userMessage : item) : [...m, userMessage]);
    if (!retry) setInput("");
    setFreeAnswer(false);
    setQueuePosition(null);
    setThinkingStatus("thinking");
    setPending(true);
    setLiveThought({});
    setForceTrace(false);
    answerVisibleRef.current = false;
    setStreamingText(null);
    // 読み取りも同じログに積み、最初のツールか本文で完了にする。
    toolTraceRef.current = [{ id: `${clientTurnId}-read`, tool: "_read", label: "", status: "running" }];
    setToolTrace(toolTraceRef.current);
    planThisTurnRef.current = false;
    setPlanThisTurn(false);
    streamBufferRef.current = "";
    answerRef.current = "";
    replacedRef.current = null;
    revisedNoteRef.current = true;
    finalizingRef.current = false;
    let pendingDecisions: ToolTraceEntry["decisions"];
    let pendingPlanStatus: ToolTraceEntry["planStatus"];

    const controller = new AbortController();
    abortRef.current = controller;
    const isCurrentTurn = () => !controller.signal.aborted && turnRef.current?.clientTurnId === clientTurnId;
    try {
      const done = await onSend(
        text,
        {
          clientTurnId,
          signal: controller.signal,
          onQueue: (position) => { if (isCurrentTurn()) setQueuePosition(position); },
          onTurn: ({ user_message_id, question_message }) => {
            if (isCurrentTurn() && question_message) {
              setMessages(messages => messages.flatMap((m, index) => m === userMessage && !(messages[index - 1]?.role === "assistant" && messages[index - 1]?.text === question_message)
                ? [{ role: "assistant" as const, text: question_message }, m] : [m]));
            }
            if (isCurrentTurn() && turnRef.current) turnRef.current.messageId = user_message_id;
          },
          onDone: () => {
            if (!isCurrentTurn()) return;
            setThinkingStatus("done");
            if (turnRef.current) turnRef.current.serverDone = true;
          },
          onConversation: (id) => {
            if (!isCurrentTurn()) return;
            if (turnRef.current) turnRef.current.conversationId = id;
            setConversationId(id);
            onConversation?.(id);
          },
          onPlan: (payload) => {
            if (!isCurrentTurn()) return;
            const decisions = payload.status === "ok" ? payload.decisions : undefined;
            const planEntry = [...toolTraceRef.current].reverse().find((entry) => entry.tool === "plan_day");
            if (planEntry) {
              toolTraceRef.current = toolTraceRef.current.map((entry) =>
                entry.id === planEntry.id ? { ...entry, decisions, planStatus: payload.status } : entry,
              );
              setToolTrace(toolTraceRef.current);
            } else {
              pendingDecisions = decisions;
              pendingPlanStatus = payload.status;
            }

            receivedPlanRef.current = payload;
            planner.receive(payload);
            planThisTurnRef.current = true;
            setPlanThisTurn(true);
            setPanelOpen(true);
          },
          onToken: (token) => {
            if (!isCurrentTurn()) return;
            if (replacedRef.current !== null) return;
            setThinkingStatus("generating");
            toolTraceRef.current = toolTraceRef.current.map((entry) => entry.tool === "_read" ? { ...entry, status: "done" } : entry);
            if (toolTraceRef.current.length > 0 && !toolTraceRef.current.some((entry) => entry.tool === "_compose")) {
              toolTraceRef.current = [...toolTraceRef.current, { id: "compose", tool: "_compose", label: "", status: "running" }];
              setToolTrace(toolTraceRef.current);
            }
            answerRef.current += token;
            setStreamingText((current) => current ?? "");
            streamBufferRef.current += token;
            ensureTypewriter();
          },
          onAnswerReplace: ({ text: replaced, reasons }) => {
            if (!isCurrentTurn()) return;
            // 注意の書き足し・重複の除去・プランの更新だけなら「直しました」は出さない（表現を直していない）
            const rs = reasons ?? [];
            revisedNoteRef.current = rs.length === 0 || rs.some((r) => !NOTE_SILENT_REASONS.has(r));
            // 流した本文をサーバが直した。まだ吐き出していない分は捨て、表示中の
            // バブルの中身だけを差し替える（バブルは作り直さない＝ちらつかない）。
            replacedRef.current = replaced;
            answerRef.current = replaced;
            streamBufferRef.current = "";
            setStreamingText(replaced);
          },
          onToolStart: (payload) => {
            if (!isCurrentTurn()) return;
            setThinkingStatus(statusFromTool(payload.tool));
            // 行は積む（消さない）。同一ターンで同じツールが何度も呼ばれるので
            // 対応付けは id（= run_id）で行う（04編 §4.5-2）。
            // 前置きの本文のあとにまたツールを呼んだら、「まとめています」の行はいったん外し、
            // 次の本文で末尾に足し直す（行を時間の順に保つ。実機 2026-10-20）。
            toolTraceRef.current = [
              ...toolTraceRef.current.filter((entry) => entry.tool !== "_compose").map((entry) => entry.tool === "_read" ? { ...entry, status: "done" as const } : entry),
              {
                ...payload,
                status: "running",
                ...(payload.tool === "plan_day"
                  ? { decisions: pendingDecisions, planStatus: pendingPlanStatus }
                  : {}),
              },
            ];
            if (payload.tool === "plan_day") {
              pendingDecisions = undefined;
              pendingPlanStatus = undefined;
            }
            setToolTrace(toolTraceRef.current);
          },
          onToolEnd: (payload) => {
            if (!isCurrentTurn()) return;
            if (
              payload.tool === "plan_day" &&
              (pendingDecisions || pendingPlanStatus) &&
              !toolTraceRef.current.some((entry) => entry.id === payload.id)
            ) {
              toolTraceRef.current = [...toolTraceRef.current, {
                id: payload.id, tool: payload.tool, label: "", status: "running", decisions: pendingDecisions,
                planStatus: pendingPlanStatus,
              }];
              pendingDecisions = undefined;
              pendingPlanStatus = undefined;
            }
            toolTraceRef.current = toolTraceRef.current.map((entry) =>
              entry.id === payload.id
                ? { ...entry, status: "done", result: payload }
                : entry,
            );
            setToolTrace(toolTraceRef.current);
          },
        },
      );
      if (!isCurrentTurn()) return;
      if (turnRef.current) turnRef.current.serverDone = true;
      setLiveThought({ thought: done.thought, elapsed_ms: done.elapsed_ms });
      setThinkingStatus("done");
      // 受信は完了しても、段が畳まれるまでは停止ボタンと同じターンを保つ。
      if (!answerVisibleRef.current) {
        await new Promise<void>(resolve => { drainedRef.current = resolve; });
      }
      if (!isCurrentTurn()) return;
      finalizingRef.current = true;
      // 吐き切りを待ってから確定バブルへ差し替える。これが無いと done の瞬間に
      // 未表示分が飛ぶ。
      if (answerVisibleRef.current && (streamBufferRef.current || typewriterTimerRef.current !== null)) {
        ensureTypewriter();
        await new Promise<void>((resolve) => {
          drainedRef.current = resolve;
        });
      }
      if (!mountedRef.current || controller.signal.aborted) return;
      // あとからのツール呼び出しで外した「まとめています」が、本文が一括で差し替わって戻らないことがある。
      // ツールを使ったターンなら、確定時に必ず「まとめました」を（言い直しの行の前に）置く（実機 2026-10-20）。
      const usedTools = toolTraceRef.current.some((entry) => !entry.tool.startsWith("_"));
      toolTraceRef.current = toolTraceRef.current.map((entry) => (entry.tool === "_compose" || entry.tool === "_read") ? { ...entry, status: "done" } : entry);
      if (usedTools && !toolTraceRef.current.some((entry) => entry.tool === "_compose")) {
        toolTraceRef.current = [...toolTraceRef.current, { id: "compose", tool: "_compose", label: "", status: "done" }];
      }
      if (replacedRef.current !== null && revisedNoteRef.current) {
        toolTraceRef.current = [...toolTraceRef.current, { id: "revise", tool: "_revise", label: "", status: "done" }];
      }
      setToolTrace(toolTraceRef.current);
      setStreamingText(null);
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          text: answerRef.current || t("chat.empty_answer"),
          toolTrace: toolTraceRef.current,
          replayThought: true,
          highlights: parseHighlights(done.highlights),
          cards: parseCards(done.cards),
          thought: done.thought,
          elapsed_ms: done.elapsed_ms,
          citations: done.citations ?? [],
          finishReason: done.finish_reason,
          hasPlan: planThisTurnRef.current,
          proposalPlan: planThisTurnRef.current && receivedPlanRef.current?.proposal_no ? receivedPlanRef.current : undefined,
        },
      ]);
    } catch (e) {
      if (!mountedRef.current || controller.signal.aborted || (e instanceof Error && e.name === "AbortError")) return;
      if (!isCurrentTurn()) return;
      if (e instanceof ApiError && e.status === 503 && /モデルを切り替え|switching.*model|model.*switch/i.test(e.message)) {
        setModelRefresh(k => k + 1);
      }
      setThinkingStatus("done");
      if (e instanceof AuthError) {
        // セッション切れ。失敗の吹き出しは出さず、App がログイン画面へ戻す。
        setStreamingText(null);
        onAuthError?.();
        return;
      }
      // 通信失敗は会話に残し、その利用者の発話から同じ文を再送できる。
      // 「まとめています」のまま残さない（途中で切れたターンでも進行中の行にしない）。
      toolTraceRef.current = toolTraceRef.current.map((entry) =>
        (entry.tool === "_compose" || entry.tool === "_read") ? { ...entry, status: "done" } : entry,
      );
      setStreamingText(null);
      setMessages((m) => [
        ...m.map(item => item === userMessage ? { ...item, failed: true } : item),
        {
          role: "assistant",
          text: e instanceof Error && e.message ? e.message : t("chat.error"),
          toolTrace: toolTraceRef.current,
          replayThought: true,
          failed: true,
          hasPlan: planThisTurnRef.current,
          proposalPlan: planThisTurnRef.current && receivedPlanRef.current?.proposal_no ? receivedPlanRef.current : undefined,
        },
      ]);
    } finally {
      if (firstTurn && turnRef.current?.conversationId != null && mountedRef.current && !controller.signal.aborted) setRefreshKey((k) => k + 1);
      if (abortRef.current === controller && mountedRef.current) {
        abortRef.current = null;
        setPending(false);
        setToolTrace([]);
        setPlanThisTurn(false);
      }
    }
  };

  const stop = async () => {
    if (planner.busy) { planner.cancel(); return; }
    const controller = abortRef.current;
    const turn = turnRef.current;
    if (!controller || !turn) return;
    setForceTrace(true);
    answerVisibleRef.current = true;
    setSettledRows(rows => new Set([...rows, messages.length]));
    setThinkingStatus("done");
    if (turn.serverDone) {
      // Finish the animation; submit owns final bubble creation and cleanup.
      if (typewriterTimerRef.current !== null) clearInterval(typewriterTimerRef.current);
      typewriterTimerRef.current = null;
      streamBufferRef.current = "";
      setStreamingText(answerRef.current);
      drainedRef.current?.();
      drainedRef.current = null;
      return;
    }
    if (answerRef.current) {
      controller.abort();
      abortRef.current = null;
      if (typewriterTimerRef.current !== null) clearInterval(typewriterTimerRef.current);
      typewriterTimerRef.current = null;
      streamBufferRef.current = "";
      drainedRef.current?.();
      drainedRef.current = null;
      setMessages(m => [...m, { role: "assistant", text: answerRef.current, toolTrace: toolTraceRef.current, hasPlan: planThisTurnRef.current }]);
      setStreamingText(null);
      setPending(false);
      setPlanThisTurn(false);
      void cancelTurn({ clientTurnId: turn.clientTurnId }).catch(() => {});
      return;
    }
    controller.abort();
    if (messages.filter((m) => m.role === "user").length === 1 && turn.conversationId !== null) setRefreshKey((k) => k + 1);
    abortRef.current = null;
    if (typewriterTimerRef.current !== null) clearInterval(typewriterTimerRef.current);
    typewriterTimerRef.current = null;
    streamBufferRef.current = "";
    drainedRef.current?.();
    drainedRef.current = null;
    setStreamingText(null);
    setToolTrace([]);
    toolTraceRef.current = [];
    setPlanThisTurn(false);
    if (planThisTurnRef.current) {
      setMessages((m) => m.map((message) => message === turn.user ? { ...message, hasPlan: true } : message));
    } else {
      const reconcile = async () => {
        try {
          const detail = await (turn.conversationId === null ? getLatestConversation() : getConversation(turn.conversationId));
          if (!mountedRef.current || reconcileRef.current !== reconcile) return;
          setMessages(detail ? restoredMessages(detail) : []);
          setConversationId(detail?.conversation.id ?? null);
          if (detail) onConversation?.(detail.conversation.id);
          if (detail?.plan) planner.receive(detail.plan);
          else planner.clear();
          const present = detail?.messages.some((m) => m.role === "user" && !isPlanNote(m) &&
            (turn.messageId !== null ? m.id === turn.messageId : m.content === turn.text.trim()));
          setInput(present ? "" : turn.text);
          setCancelNote(Boolean(present));
          reconcileRef.current = null;
          setLoadState("ready");
          // 読み直した履歴の末尾（残った発話と注記）が見えるように下へ送る（実機 2026-10-21）
          requestAnimationFrame(() => {
            const el = scrollContainerRef.current;
            if (el && typeof el.scrollTo === "function") el.scrollTo({ top: el.scrollHeight });
          });
        } catch (e) {
          if (!mountedRef.current || reconcileRef.current !== reconcile) return;
          if (e instanceof AuthError) onAuthError?.();
          setLoadState("failed");
        }
      };
      let deleted = false;
      try {
        const result = await cancelTurn({ clientTurnId: turn.clientTurnId });
        // Pending guarantees deletion once the in-flight prompt is saved.
        deleted = result.deleted === true || result.pending === true;
      }
      catch { /* Reconcile uncertain cancellation with persisted history. */ }
      if (!mountedRef.current) return;
      if (deleted) {
        setMessages((m) => m.filter((message) => message !== turn.user));
        setInput(turn.text);
      } else {
        reconcileRef.current = reconcile;
        await reconcile();
      }
    }
    if (!mountedRef.current) return;
    setPending(false);
    inputRef.current?.focus();
  };

  // --- プランの操作（/plan。LLM を通さない） ---------------------------------
  // 変化の1行はサーバが会話に保存する（plan_note）。ここでは非表示のアンカーとして保持する。
  const appendPlanNote = (changeNote: string) => {
    const text = planUpdateNote(changeNote);
    if (text === null) return; // 変化の文が空ならサーバも保存しない
    revealPlanRef.current = true;
    setMessages((m) => [...m, { role: "user", text, note: true }]);
  };
  // 組み直しは普段 0.2 秒ほどで終わる（実機 2026-10-20）。すぐ出すと一瞬のちらつきになるので、
  // 0.3 秒を超えて待つときだけ「組み直しています…」を出す。
  // 出したあとは最短 0.5 秒は残す（0.3〜0.5 秒の組み直しで 0.1 秒だけ出るのもちらつき）。
  const [showRebuilding, setShowRebuilding] = useState(false);
  const rebuildShownAtRef = useRef(0);
  useEffect(() => {
    if (planner.busy) {
      const id = window.setTimeout(() => {
        rebuildShownAtRef.current = Date.now();
        setShowRebuilding(true);
      }, 300);
      return () => window.clearTimeout(id);
    }
    const hide = () => {
      rebuildShownAtRef.current = 0;
      setShowRebuilding(false);
    };
    const remaining = rebuildShownAtRef.current
      ? 500 - (Date.now() - rebuildShownAtRef.current)
      : 0;
    if (remaining <= 0) {
      hide();
      return;
    }
    const id = window.setTimeout(hide, remaining);
    return () => window.clearTimeout(id);
  }, [planner.busy]);
  // 最新メッセージの後ろへ移動したプランの先頭をヘッダー下へ表示する。
  const revealPlanRef = useRef(false);
  useEffect(() => {
    if (!revealPlanRef.current) return;
    revealPlanRef.current = false;
    const block = planBlockRef.current;
    const box = scrollContainerRef.current;
    if (!block || !box) return;
    // 上へは戻さない：プランの先頭が画面の下に隠れているときだけ、先頭が見えるところまで下へ送る。
    const top = block.getBoundingClientRect().top;
    const visibleBottom = box.getBoundingClientRect().bottom - composerInset - 56;
    if (top > visibleBottom - 48) {
      block.scrollIntoView({
        behavior: resolveScrollBehavior(prefersReducedMotion()),
        block: "start",
      });
    }
  }, [messages]);

  const handlePlanAction = useCallback(
    async (action: PlanAction, answer?: string) => {
      if (busy) return;
      if (action.kind === "chip" && action.chip_id === "origin:here") {
        setLocatingOrigin(true);
        action = await originHereAction();
        setLocatingOrigin(false);
        if (!mountedRef.current) return;
        answer = t("origin.answer");
      }
      const quiet = answer === undefined && action.kind === "set_condition" && ["origin", "destination", "destination_same"].includes(action.key);
      const bubble: ChatMessage | undefined = answer === undefined ? undefined : { role: "user", text: answer, hasPlan: true };
      if (bubble) {
        anchorLatestUser();
        freeAnswerAnchorRef.current = false;
        setMessages(messages => [...messages, bubble]);
      }
      const removeBubble = () => { if (bubble && mountedRef.current) setMessages(messages => messages.filter(m => m !== bubble)); };
      let storedReply = false;
      void planner.apply(action, answer, (payload) => {
        if (!mountedRef.current || (quiet && !payload.request_message)) return;
        const text = payload.status === "ok" ? payload.reply_message
          : payload.status === "need_question" || payload.status === "need_experience" ? payload.question?.text
          : payload.reply_message ?? payload.notes[0];
        const reply = payload.reply_message ?? (payload.status === "ok" && payload.proposal_no && payload.change_note ? "" : undefined);
        const revealId = createClientTurnId();
        // /chat のストリーミングと保存された会話は、この /plan の間合いに入れない。
        if ((answer !== undefined || payload.request_message || payload.trace?.length) && text) setRevealRequest({ id: revealId, text, payload, kind: revealKind(planner.plan, payload), rowCount: planTraceEntries(payload.trace).length });
        if (!bubble) {
          const requestMessage = payload.request_message;
          if (requestMessage) {
            storedReply = true;
            anchorLatestUser();
            freeAnswerAnchorRef.current = false;
            setMessages(messages => [...messages, { role: "user", text: requestMessage, hasPlan: true }]);
          }
          if (reply !== undefined) {
            storedReply = true;
            setMessages(messages => [...messages, { role: "assistant", text: reply, proposalPlan: payload.proposal_no ? payload : undefined, revealId, highlights: parseHighlights(payload.reply_highlights), hasPlan: true, thought: payload.thought, elapsed_ms: payload.elapsed_ms, toolTrace: planTraceEntries(payload.trace), replayThought: !!reply }]);
          }
          return;
        }
        setMessages(messages => messages.flatMap((m, index) => m === bubble ? [
          ...(payload.question_message && !(messages[index - 1]?.role === "assistant" && messages[index - 1]?.text === payload.question_message) ? [{ role: "assistant" as const, text: payload.question_message, hasPlan: true, thought: planner.plan?.thought, elapsed_ms: planner.plan?.elapsed_ms, toolTrace: planTraceEntries(planner.plan?.trace) }] : []),
          m,
          ...(reply !== undefined ? [{ role: "assistant" as const, text: reply, proposalPlan: payload.proposal_no ? payload : undefined, revealId, highlights: parseHighlights(payload.reply_highlights), hasPlan: true, thought: payload.thought, elapsed_ms: payload.elapsed_ms, toolTrace: planTraceEntries(payload.trace), replayThought: !!reply }] : []),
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [busy, planner.apply, planner.plan, onAuthError],
  );

  // 「プランを見る」の開閉で会話のスクロール位置が動かないように、開くときの位置を覚えて閉じたら戻す
  // （実機 2026-10-21：戻ると 12 → 316 に動いた）。
  const overlayScrollRef = useRef<number | null>(null);
  const openOverlay = useCallback(() => {
    overlayScrollRef.current = scrollContainerRef.current?.scrollTop ?? null;
    setOverlayOpen(true);
  }, []);
  const closeOverlay = useCallback(() => setOverlayOpen(false), []);
  useLayoutEffect(() => {
    if (overlayOpen || overlayScrollRef.current === null) return;
    const top = overlayScrollRef.current;
    overlayScrollRef.current = null;
    const restore = () => {
      const el = scrollContainerRef.current;
      if (el) el.scrollTop = top;
    };
    restore();
    requestAnimationFrame(restore);
  }, [overlayOpen]);

  // 別の日の相談は新しい会話で（設計書 2026-10-17 §5.3）。会話を作って切り替え、発話とプランを消す
  const handleNewConversation = async () => {
    if (busy || loadState === "loading") return;
    setDrawerOpen(false);
    // 前の会話の再照合を、新しい会話へ適用しない。
    reconcileRef.current = null;
    setLoadState("loading");
    try {
      const detail = await newConversation();
      if (!mountedRef.current) return;
      setAskMode(false);
      setMessages([]);
      hasSubmittedRef.current = false;
      selectedIdRef.current = detail.conversation.id;
      setConversationTitle(detail.conversation.title);
      setRefreshKey((k) => k + 1);
      setCancelNote(false);
      setTailSpacerHeight(0);
      setPanelOpen(true);
      setConversationId(detail.conversation.id);
      onConversation?.(detail.conversation.id);
      planner.clear();
      planThisTurnRef.current = false;
      setPlanThisTurn(false);
      setOverlayOpen(false);
    } catch (e) {
      if (e instanceof AuthError) onAuthError?.();
      else setMessages((m) => [...m, { role: "assistant", text: t("chat.error"), failed: true }]);
    } finally { if (mountedRef.current) setLoadState("ready"); }
  };
  const plan = planner.plan;
  const [comparing, setComparing] = useState(false);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  // 案の一覧の取得：失敗を黙って隠さず、1行と「もう一度」を出す（2026-11-06 B7）。
  const [proposalsState, setProposalsState] = useState<"loading" | "ready" | "error">("loading");
  const [proposalsRetry, setProposalsRetry] = useState(0);
  const [selectedProposal, setSelectedProposal] = useState<PlanPayload | null>(null);
  useEffect(() => {
    let active = true;
    setSelectedProposal(null);
    setComparing(false);
    setProposals([]);
    setProposalsState("loading");
    if (conversationId !== null && plan?.proposal_no) getProposals(conversationId).then(rows => {
      if (active) { setProposals(rows); setProposalsState("ready"); }
    }).catch(e => {
      if (!active) return;
      if (e instanceof AuthError) onAuthError?.();
      else setProposalsState("error");
    });
    return () => { active = false; };
  }, [conversationId, plan?.snapshot_id, plan?.proposal_no, proposalsRetry]);
  const displayedPlan = selectedProposal ?? plan;
  const historical = !!selectedProposal && selectedProposal.snapshot_id !== plan?.snapshot_id;
  const openProposal = (payload: PlanPayload) => {
    setComparing(false);
    setSelectedProposal(payload.snapshot_id === plan?.snapshot_id ? null : payload);
    setPanelOpen(true);
    if (!overlayOpen) openOverlay();
  };
  const proposalIndex = proposals.findIndex(p => p.proposal_no === displayedPlan?.proposal_no);
  // 計画89：見出しの右に小さく「案2 ‹ › 比べる」。過去の案を見ているときだけ「最新へ」
  const proposalNavigation = displayedPlan?.proposal_no ? (
    <div className="proposal-nav" data-testid="proposal-navigation">
      <span>{t("proposal.label", { n: displayedPlan.proposal_no })}</span>
      <button type="button" className="proposal-nav-arrow" aria-label={t("proposal.previous")} disabled={proposalIndex <= 0} onClick={() => openProposal(proposals[proposalIndex - 1].payload)}><ChevronLeft size={20} aria-hidden /></button>
      <button type="button" className="proposal-nav-arrow" aria-label={t("proposal.next")} disabled={proposalIndex < 0 || proposalIndex >= proposals.length - 1} onClick={() => openProposal(proposals[proposalIndex + 1].payload)}><ChevronRight size={20} aria-hidden /></button>
      {proposals.length >= 2 && <button type="button" className="plan-text-button" aria-pressed={comparing} onClick={() => setComparing(c => !c)}>{t("compare.title")}</button>}
      {proposalsState === "error" && <>
        <span role="status">{t("proposal.load_failed")}</span>
        <button type="button" className="plan-text-button" onClick={() => setProposalsRetry(n => n + 1)}>{t("proposal.retry")}</button>
      </>}
      {historical && <button type="button" className="plan-text-button" onClick={() => setSelectedProposal(null)}>{t("proposal.latest")}</button>}
    </div>
  ) : null;

  // --- 「このプランを登録」（§5.1。POST /plans/saved） ---------------------------
  // 今のプランの snapshot の id（サーバが送る plan はどれも snapshot_id を持つ。M1）。
  const currentSnapshotId = displayedPlan?.snapshot_id ?? null;
  // 登録の状態はどの snapshot のものかと組で持ち、今の snapshot のものだけ出す。応答が届く前に
  // プランが変わったら、古い結果（「登録しました」）は新しいプランに出さない（計画3 最終レビュー M2）。
  const [save, setSave] = useState<{ snapshotId: number | null; state: SaveState }>({
    snapshotId: null,
    state: "idle",
  });
  const saveState: SaveState = save.snapshotId === currentSnapshotId ? save.state : "idle";
  // 送信中の snapshot の id。同じフレームの2回押しで2回 POST しない（M2）。
  const savingRef = useRef<number | null>(null);
  const handleSave = useCallback(() => {
    // 押した時点の id を掴む（応答はこの id の結果として扱う）。
    const snapshotId = currentSnapshotId;
    if (conversationId === null || snapshotId === null) return;
    if (savingRef.current === snapshotId) return;
    savingRef.current = snapshotId;
    setSave({ snapshotId, state: "saving" });
    const settle = (state: SaveState) => {
      if (savingRef.current === snapshotId) savingRef.current = null;
      if (!mountedRef.current) return;
      // 別の snapshot の表示になっていたら何もしない（saveState がその snapshot の分だけ出す）。
      setSave((cur) => (cur.snapshotId === snapshotId ? { snapshotId, state } : cur));
    };
    savePlan(conversationId, snapshotId).then(
      (r) => { settle(r.duplicate ? "duplicate" : "saved"); if (mountedRef.current) setRefreshKey((k) => k + 1); },
      (e: unknown) => {
        if (e instanceof AuthError) {
          if (savingRef.current === snapshotId) savingRef.current = null;
          if (mountedRef.current) onAuthError?.();
        } else settle("error");
      },
    );
  }, [conversationId, currentSnapshotId, savePlan, onAuthError]);

  const traceWaiting = revealRequest?.payload === plan && !settledPlan.has(revealRequest.id);
  const chatTraceWaiting = pending ? planThisTurn && !settledRows.has(messages.length) : messages.at(-1)?.hasPlan && messages.at(-1)?.replayThought && !settledRows.has(messages.length - 1);
  const revealing = traceWaiting;
  useEffect(() => {
    if (hasSubmittedRef.current || !revealRequest || revealRequest.payload !== plan) return;
    const box = scrollContainerRef.current;
    const block = planBlockRef.current;
    if (!box || !block) return;
    let overflow = block.getBoundingClientRect().bottom - (box.getBoundingClientRect().bottom - composerInset - 56);
    // 計画38：文のあとに要約カードが出たら、カードの末尾ではなく頭（日付と最初の行）まで送る。
    // 末尾まで送ると返答の文とカードの頭が上へ流れ、行がふわっと出るところが見えない（実機 390×844）。
    const card = revealing ? null : block.querySelector('[data-testid="plan-summary"]');
    if (card) overflow = Math.min(overflow, Math.max(0, card.getBoundingClientRect().top - box.getBoundingClientRect().top - TOP_OFFSET));
    if (overflow > 0) box.scrollTop += overflow;
  }, [revealing, revealRequest, plan, composerInset]);
  const planReady = plan !== null && plan.status === "ok" && !revealing && !chatTraceWaiting;
  const planControls: PlanControls | null = plan
    ? {
        plan,
        busy: busy || revealing,
        error: planner.error,
        onAction: handlePlanAction,
        onNewConversation: () => void handleNewConversation(),
      }
    : null;
  const panelControls = planControls && displayedPlan ? { ...planControls, plan: displayedPlan, historical, proposalNavigation, comparison: comparing ? <ProposalComparison key={conversationId} proposals={proposals} current={displayedPlan.proposal_no ?? 1} onBack={() => setComparing(false)} onOpen={openProposal} onSave={async p => {
    if (conversationId === null) return;
    try { await savePlan(conversationId, p.snapshot_id); setProposals(rows => rows.map(row => row.snapshot_id === p.snapshot_id ? { ...row, saved: true } : row)); setRefreshKey(k => k + 1); }
    catch (e) { if (e instanceof AuthError) onAuthError?.(); throw e; }
  }} /> : undefined } : null;
  const panelReady = displayedPlan?.status === "ok" && !revealing && !chatTraceWaiting;
  const showPanel = wide && panelOpen && panelReady && planControls !== null;
  const latestReply = messages.reduce((last, m, i) => m.role === "assistant" || m.note || m.hasPlan ? i : last, -1);
  const lastPlanReply = messages.reduce((last, m, i) => m.hasPlan || m.note ? i : last, -1);
  // 聞き取り中は文だけの返事の後にも回答できるようにする。送信中と完成したプランの位置は維持する。
  const intake = plan !== null && (plan.status.startsWith("need_") || plan.status === "day_over");
  const planAnchor = !pending && intake ? latestReply : lastPlanReply;
  // 聞き返し（日付・出発時刻など）は、プランの区画が問いの文とチップを出す。同じ問いで始まる吹き出しは、
  // その問いの段落を除いた残り（同じターンの事実の段落。chat_turn は「説明文\n\n事実」でつなぐ）だけを出し、
  // 何も残らなければ吹き出しを出さない（スマホで同じ文が2回並ぶのを避ける。履歴の本文はそのまま。計画6 Task 6）。
  const askInBlock = plan !== null && plan.status !== "ok" ? (plan.status === "need_question" ? plan.question?.text ?? "" : plan.notes[0] ?? "") : "";
  const cardQuestion = plan?.question && intake && messages[latestReply]?.text
    ? { ...plan.question, text: questionBody(plan.question), lead: "" } : plan?.question;
  const withoutAsk = (text: string): string => {
    if (intake && plan?.question && plan.status === "need_question") return intakeBubble(text, plan.question);
    if (askInBlock === "" || !text.startsWith(askInBlock)) return text;
    const cut = text.indexOf("\n\n");
    return cut < 0 ? "" : text.slice(cut + 2).trim();
  };

  const started = messages.some((m) => !m.note);
  const empty = !started && !pending;
  // 送信中か、最新の会話を読み終えていない間は入力できない。
  const inputLocked = busy || loadState !== "ready";

  // 入力欄は空の画面と会話中で共用する。
  const [modelRefresh, setModelRefresh] = useState(0);

  const composerBox = (
    <>
      <div className="composer">
        <textarea
          ref={inputRef}
          rows={1}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || e.shiftKey) return;
            // 日本語 IME の変換確定も Enter を投げる。ここで送信すると未変換の
            // かな（「まるいけ」等）がそのまま飛ぶ。
            // Safari は確定の Enter を isComposing=false・keyCode 229 で送る。
            if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return;
            e.preventDefault();
            void submit(input);
          }}
          disabled={inputLocked}
          placeholder={t(freeAnswer ? "chat.free_answer_placeholder" : askMode ? "chat.ask_placeholder" : "chat.placeholder")}
          aria-label={t("chat.placeholder")}
          data-testid="chat-input"
          className="composer-input disabled:opacity-60"
          style={{ fontSize: "16px", lineHeight: 1.6 }}
        />
        <div className="composer-actions">
          {/* 実験では参加者のモデルを固定するので、選択肢は管理者にだけ見せる */}
          {user?.is_admin && <ModelBadge isAdmin refreshKey={modelRefresh} />}
          <VoiceInputButton disabled={inputLocked || pending} inputRef={inputRef} setInput={setInput} />
          <button
            onClick={() => (pending || planner.busy) ? stop() : void submit(input)}
            disabled={!pending && !planner.busy && (inputLocked || input.trim().length === 0)}
            aria-label={t((pending || planner.busy) ? "chat.stop" : "chat.send")}
            data-testid={(pending || planner.busy) ? "chat-stop" : "chat-send"}
            className="composer-button bg-primary text-primary-foreground disabled:bg-[var(--primary-disabled)] disabled:text-[var(--primary-disabled-foreground)] disabled:border disabled:border-[var(--primary-disabled-border)] disabled:opacity-100"
          >
            {(pending || planner.busy) ? <span aria-hidden className="composer-stop" /> : <ArrowUp aria-hidden size={20} strokeWidth={2.25} />}
          </button>
        </div>
      </div>
    </>
  );

  const greetingBlock = (
    <div className="empty-greeting w-full text-center">
      <HomeForest showRidge={empty && plan === null}>
      <h1 className="text-foreground balanced-text font-bold" style={{ fontSize: "24px" }}>
        {t("app.name")}
      </h1>
      <p
        className="empty-guidance mt-3 text-muted-foreground leading-[1.8] whitespace-pre-line balanced-text"
        style={{ fontSize: "16px" }}
      >
        {t("chat.greeting")}
      </p>
      <p data-testid="empty-scope" className="empty-scope mt-2 text-muted-foreground leading-[1.7] balanced-text" style={{ fontSize: "14px" }}>
        {t("chat.scope")}
      </p>
      </HomeForest>

    </div>
  );

  const [areaMapOpen, setAreaMapOpen] = useState(false);
  const startPlan = async (areas: string[] = []) => {
    if (inputLocked) return;
    setPending(true);
    try {
      let id = conversationId;
      if (id === null) {
        const detail = await newConversation();
        id = detail.conversation.id;
        selectedIdRef.current = id;
        setConversationTitle(detail.conversation.title);
        setConversationId(id);
        onConversation?.(id);
      }
      const action: PlanAction = { kind: "chip", key: "start_plan", ...(areas.length ? { areas } : {}) };
      const payload = await (postPlan ? postPlan(id, action) : defaultPostPlan(id, action));
      planner.receive(payload);
      setRefreshKey(k => k + 1);
      hasSubmittedRef.current = true;
      const text = payload.reply_message ?? payload.question?.text ?? payload.notes[0] ?? "";
      setMessages([{ role: "assistant", text, hasPlan: true }]);
    } catch (e) {
      if (e instanceof AuthError) onAuthError?.();
      else setMessages([{ role: "assistant", text: t("chat.error"), failed: true }]);
    } finally {
      setPending(false);
    }
  };

  const startersBlock = (
    <div className="mt-8 w-full">
      <div className="starters" role="group" aria-label={t("chat.examples")}>
        <button className="starter" disabled={inputLocked} onClick={() => setAreaMapOpen(true)}>
          <span>{t("chat.plan_entry")}</span>
          <span className="entry-description">{t("chat.plan_description")}</span>
        </button>
        <button className="starter" disabled={inputLocked} onClick={() => { setAskMode(true); inputRef.current?.focus(); }}>
          <span>{t("chat.ask_entry")}</span>
          <span className="entry-description">{t("chat.ask_description")}</span>
        </button>
      </div>
      {askMode && <div className="question-examples" role="group" aria-label={t("chat.ask_entry")}>
        {QUESTION_EXAMPLES.map(key => <button key={key} className="starter" disabled={inputLocked} onClick={() => void submit(t(key))}>{t(key)}</button>)}
      </div>}
    </div>
  );

  // 最新の会話を読めなかった（401 以外）。空の会話に見せず、読み直しを促す。
  const loadFailedBlock = (
    <div className="flex flex-col items-center gap-3" data-testid="chat-load-failed">
      <p role="alert" className="text-muted-foreground" style={{ fontSize: "14px" }}>
        {t("chat.load_failed")}
      </p>
      <button
        type="button"
        onClick={() => {
          setLoadState("loading");
          setLoadEpoch((n) => n + 1);
        }}
        className="rounded-lg border border-border bg-card text-foreground px-4 py-2"
        style={{ fontSize: "14px" }}
      >
        {t("chat.reload")}
      </button>
    </div>
  );

  // デスクトップの空状態は挨拶＋composer を画面の縦中央に in-flow で置く。
  // 会話が始まったら／モバイルでは従来どおり bottom 固定（下の分岐）。
  const desktopEmptyLayout = empty && desktop;

  // 重なっている composer の実高さを測り、スクロール領域の下端余白にする。
  // 入力欄が伸びても最終行が隠れない（固定 padding では隠れる）。
  useLayoutEffect(() => {
    const bar = composerBarRef.current;
    if (!bar) return;
    const measure = () => {
      const height = bar.offsetHeight;
      // jsdom は 0 を返す。測れないうちは既定値のままにする。
      if (height > 0) setComposerInset(height + COMPOSER_GAP);
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(bar);
    return () => observer.disconnect();
  }, [desktopEmptyLayout]);

  // スクロール領域の高さが変わったら（回転・ソフトキーボード・ウィンドウ変形）
  // スペーサーを測り直す。
  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => setViewportEpoch((n) => n + 1));
    observer.observe(container);
    return () => observer.disconnect();
  }, [desktopEmptyLayout]);

  // スクロールイベントは表示状態の判定だけを行う。passive で登録し、読み進める
  // 操作を妨げない。空状態から会話表示へ切り替わる際は要素へ登録し直す。
  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container) return;
    const update = () => {
      setShowScrollBottom(
        messages.length > 0 && isFarFromChatBottom(
          contentScrollHeight(container),
          container.clientHeight,
          container.scrollTop,
        ),
      );
    };
    update();
    container.addEventListener("scroll", update, { passive: true });
    return () => container.removeEventListener("scroll", update);
  }, [desktopEmptyLayout, messages.length]);

  // メッセージ追加で scrollHeight が変わっても、スクロールイベント無しでボタンを
  // 更新する。応答時に行うのは判定だけで、スクロール位置自体は変更しない。
  useLayoutEffect(() => {
    const container = scrollContainerRef.current;
    if (!container) return;
    setShowScrollBottom(
      messages.length > 0 && isFarFromChatBottom(
        contentScrollHeight(container),
        container.clientHeight,
        container.scrollTop,
      ),
    );
  }, [desktopEmptyLayout, messages, pending, tailSpacerHeight]);

  const guidedVisible = !historical && ((!pending && planAnchor === latestReply) || (pending && planThisTurn));

  const planBlock =
    plan && planControls ? (
      <div
        ref={planBlockRef}
        className="flex flex-col gap-3"
        data-testid="chat-plan-block"
        style={{ scrollMarginTop: `${TOP_OFFSET}px`, scrollMarginBottom: `${composerInset + 56}px` }}
      >
        {revealRequest && !messages.some(m => m.role === "assistant" && (m.toolTrace?.length || m.thought) && m.revealId === revealRequest.id) && <ToolTrace key={revealRequest.id} entries={planTrace} thought={plan.thought} elapsed_ms={plan.elapsed_ms} collapsed replay onSettled={() => setSettledPlan(ids => ids.has(revealRequest.id) ? ids : new Set([...ids, revealRequest.id]))} />}
        {!revealing && !chatTraceWaiting && <div className="contents">
        {!revealRequest && !messages.some(m => m.role === "assistant" && (m.toolTrace?.length || m.thought) && (m.text === plan.question?.text || m.text === plan.reply_message || m.text === plan.notes[0])) && <ToolTrace entries={planTraceEntries(plan.trace)} thought={plan.thought} elapsed_ms={plan.elapsed_ms} collapsed />}
        {/* 待たせるときは、チップが薄くなるだけでは分からない（実機の確認 2026-10-20）。 */}
        {planner.queuePosition != null && !pending && <ToolTrace entries={[]} queuePosition={planner.queuePosition} />}
        {showRebuilding && !pending && planner.queuePosition == null && (
          <p
            role="status"
            className="chat-progress"
            data-testid="chat-plan-busy"
          >
            {t("chat.rebuilding")}
          </p>
        )}
        {plan.status === "ok" ? (
          <>
            {(!wide || plan.proposal_no) && !messages.some(m => m.proposalPlan && m.proposalPlan.snapshot_id === plan.snapshot_id) && (
              <PlanSummaryCard animateRows={revealRequest?.payload === plan && revealRequest.kind === "plan" && !revealing} plan={plan} onOpen={() => openProposal(plan)} onAction={historical ? undefined : handlePlanAction} busy={planControls.busy} />
            )}
            {/* 案のカード（「プランを見る」）が出るプランでは、同じ意味の「プランを開く」は出さない（研究者 2026-11-06） */}
            {wide && !panelOpen && !plan.proposal_no && (
              <button
                type="button"
                className="plan-action self-start"
                onClick={() => setPanelOpen(true)}
              >
                {t("chat.open_plan")}
              </button>
            )}
          </>
        ) : (
          plan.status !== "no_plan" && plan.status !== "need_experience" && plan.status !== "need_question" && plan.notes.length > 0 && (
            <p
              className="bubble-assistant"
              aria-live={revealRequest?.payload === plan ? "polite" : undefined}
              data-testid="chat-plan-notes"
            >
              {keepHyphenated(plan.notes.join(lang === "en" ? " " : "　"))}
            </p>
          )
        )}
        {plan.status === "no_plan" && <>
          {!pending && plan.reply_message && !messages.some(m => m.role === "assistant" && m.text === plan.reply_message) && <p className="bubble-assistant">{keepHyphenated(plan.reply_message)}</p>}
          <NoPlanDetails plan={plan} />
          {!historical && <ConditionSummary plan={plan} disabled={planControls.busy} onAction={handlePlanAction} />}
          {!historical && <PlanChips plan={plan} disabled={busy} onAction={handlePlanAction} />}
        </>}
        {plan.status === "need_experience" && plan.question && !messages.some(m => m.role === "assistant" && m.text === plan.question?.text) && <p className="bubble-assistant" aria-live="polite">{keepHyphenated(plan.question.text)}</p>}
        {guidedVisible && plan.status === "need_experience" && plan.question && <ExperienceOptions question={plan.question} disabled={busy} onAction={handlePlanAction} onFreeAnswer={handleFreeAnswer} />}
        {locatingOrigin && <p role="status" className="text-sm text-muted-foreground">{t("route.locating")}</p>}
        {guidedVisible && <InlineAnswer plan={plan} disabled={busy} onAction={handlePlanAction} onFreeAnswer={handleFreeAnswer} />}
        {guidedVisible && (plan.status === "ok" || plan.status === "need_question") && plan.question && <QuestionCard question={cardQuestion ?? plan.question} disabled={busy} onAction={handlePlanAction} onFreeAnswer={handleFreeAnswer} />}
        {!historical && !showPanel && <NewConversationSuggest controls={planControls} />}
        {planner.error && !showPanel && !overlayOpen && (
          <p role="alert" className="text-destructive" style={{ fontSize: "14px" }}>
            {planner.error}
          </p>
        )}

        </div>}
      </div>
    ) : null;

  // JA | EN（UserMenu）。PUT /auth/lang が通ったら画面の言語を替える。
  const changeLang = async (next: Lang) => {
    await setLangApi(next);
    setLang(next);
  };

  const openConversation = (id: number) => {
    if (busy || loadState === "loading") return;
    setDrawerOpen(false);
    selectedIdRef.current = id;
    hasSubmittedRef.current = false;
    // 前の会話の再照合を、切り替え先へ適用しない。
    reconcileRef.current = null;
    setConversationId(null);
    setMessages([]);
    planner.clear();
    setOverlayOpen(false);
    setPanelOpen(true);
    setInput("");
    setCancelNote(false);
    setConversationTitle("");
    setPlanThisTurn(false);
    planThisTurnRef.current = false;
    setTailSpacerHeight(0);
    setLoadState("loading");
    setLoadEpoch((k) => k + 1);
  };
  const sidebar = <Sidebar isAdmin={user?.is_admin} onAdmin={() => navigate("/admin")} currentId={conversationId} busy={busy || loadState === "loading"} refreshKey={refreshKey} onCurrentTitle={setConversationTitle}
    onNew={() => void handleNewConversation()} onOpenConversation={openConversation}
    onOpenSaved={(id) => { if (busy || loadState === "loading") return; setDrawerOpen(false); onOpenPlans?.(id); }} />;

  return (
    // 高さは h-full で確定させる（min-h-full だと内容で伸び、flex-1 の
    // スクロール領域が内容高さのまま＝スクロールせず、はみ出しは親の
    // overflow-hidden に切られて下端が読めなくなる）。
    <div className="h-full flex overflow-hidden bg-background" data-testid="chat-layout">
      <AreaMapSheet open={areaMapOpen} onClose={() => setAreaMapOpen(false)} onApply={areas => { setAreaMapOpen(false); void startPlan(areas); }} />
      {desktop && sidebar}
      {!desktop && drawerOpen && <div data-testid="sidebar-drawer" className="fixed inset-0 z-50 bg-black/30" onClick={() => setDrawerOpen(false)}>
        <div ref={drawerRef} role="dialog" aria-modal="true" aria-label={t("side.menu")} className="h-full w-[min(78%,320px)] overflow-hidden bg-card border-r border-border [&>nav]:w-full" onClick={(event) => event.stopPropagation()}>{sidebar}</div>
      </div>}
      <div
        className="chat-column relative h-full flex-1 min-w-0 flex flex-col overflow-hidden bg-background"
        data-testid="chat-screen"
      >
        <header className="absolute top-0 left-0 right-0 z-20 h-14 flex items-center gap-2 px-2 bg-background">
          {desktop ? <span className="w-11 shrink-0" aria-hidden="true" /> : <button ref={menuRef} type="button" data-testid="sidebar-menu" aria-label={t("side.menu")} aria-expanded={drawerOpen} onClick={() => setDrawerOpen(true)} className="shrink-0 min-h-[44px] min-w-[44px] rounded-full hover:bg-surface-soft text-xl">≡</button>}
          <span className="flex-1 min-w-0 chat-header-title truncate whitespace-nowrap text-foreground text-center font-bold font-sans" style={{ fontSize: "16px" }}>
            {desktop ? conversationTitle || t("app.name_short") : t("app.name_short")}
          </span>
          <div
            className="shrink-0 flex items-center gap-3 max-sm:gap-1"
            data-testid="chat-header-actions"
          >
            {wide && planReady && !panelOpen && (
              <button
                type="button"
                className="plan-action"
                onClick={() => setPanelOpen(true)}
                data-testid="plan-reopen"
              >
                {t("chat.show_plan")}
              </button>
            )}
            {/* 右端に ID のボタン。押すと名前・ID・「ログアウト」のメニュー（spec §3.3）。 */}
            {user && (
              <UserMenu
                user={user}
                onLogout={onLogout}
                lang={lang}
                onChangeLang={changeLang}
              />
            )}
          </div>
        </header>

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
              ref={scrollContainerRef}
              data-testid="chat-scroll-container"
              onPointerDown={releasePin}
              onWheel={releasePin}
              onTouchMove={releasePin}
              onKeyDown={releasePinByKey}
              className="flex-1 min-h-0 overflow-y-auto px-5 pt-20"
              style={{ paddingBottom: `${composerInset}px`, overflowAnchor: "none" }}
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
                  {(pending ? [...messages, { role: "assistant" as const, text: streamingText ?? "" }] : messages).map((m, i) => (
                    <div key={i} className="contents" ref={i === messages.reduce((last, message, index) => message.role === "user" ? index : last, -1) ? latestUserRef : undefined}>
                      {/* 過去ターンのトレースも畳んだまま残す（事後に辿れて価値がある）。 */}
                      {m.role === "assistant" && (i === messages.length || (m.toolTrace?.length ?? 0) > 0 || !!m.thought || m.replayThought) && (
                        <ToolTrace key={m.revealId} entries={i === messages.length ? toolTrace : m.toolTrace ?? []} queuePosition={i === messages.length ? queuePosition : null} answerStarted={i === messages.length && streamingText !== null} status={i === messages.length ? thinkingStatus : undefined} thought={i === messages.length ? liveThought.thought : m.thought} elapsed_ms={i === messages.length ? liveThought.elapsed_ms : m.elapsed_ms} collapsed={i !== messages.length} replay={m.replayThought} immediate={forceTrace && (i === messages.length || (!pending && i === messages.length - 1 && !m.revealId))} onSettled={() => {
                          setSettledRows(rows => rows.has(i) ? rows : new Set([...rows, i]));
                          if (revealRequest && m.revealId === revealRequest.id) setSettledPlan(ids => ids.has(revealRequest.id) ? ids : new Set([...ids, revealRequest.id]));
                          if (i === messages.length && !answerVisibleRef.current) {
                            answerVisibleRef.current = true;
                            streamBufferRef.current = "";
                            setStreamingText(answerRef.current);
                            drainedRef.current?.();
                            drainedRef.current = null;
                          }
                        }} />
                      )}
                      {m.role === "assistant" && (m.revealId ? !settledPlan.has(m.revealId) : (i === messages.length || m.replayThought) && !settledRows.has(i)) ? null : i === messages.length && (streamingText === null || (planThisTurn && withoutAsk(m.text) === "")) ? null : revealing && i === planAnchor && m.role === "assistant" && m.text === revealRequest?.text ? null : i === planAnchor && m.role === "assistant" && withoutAsk(m.text) === "" ? null : m.note ? (
                        // 記録は state に残し、レイアウト上の余白も作らない。
                        <div data-testid="chat-plan-anchor" aria-hidden="true" hidden style={{ height: 0 }} />
                      ) : (
                        <div
                          aria-live={m.role === "assistant" && m.text === revealRequest?.text ? "polite" : undefined}
                          data-testid={i === messages.length ? "chat-streaming" : `chat-message-${m.role}`}
                          className={
                            m.role === "user" ? "bubble-user" : "bubble-assistant"
                          }
                          style={{
                            fontSize: "16px",
                            lineHeight: 1.75,
                            scrollMarginTop: `${TOP_OFFSET}px`,
                          }}
                        >
                          {/* アシスタントのみ Markdown 描画。ユーザー発話はプレーンのまま
                          ——本人の入力を勝手に解釈・装飾しない。 */}
                          {m.role === "assistant" ? (
                            <AssistantAnswer highlights={m.highlights?.map(h => h.text)}>{i === planAnchor || (i === messages.length && planThisTurn) ? withoutAsk(m.text) : m.text}</AssistantAnswer>
                          ) : (
                            <>{keepHyphenated(m.text)}{m.failed && <button type="button" disabled={busy}
                              className="mt-1 block min-h-11 min-w-11 text-sm underline disabled:opacity-50"
                              onClick={() => void submit(m.text, m)}>{t("chat.resend")}</button>}</>
                          )}
                        </div>
                      )}
                      {m.finishReason === "budget" && (
                        <p
                          data-testid="chat-budget-note"
                          className="text-muted-foreground"
                          style={{ fontSize: "14px" }}
                        >
                          {t("chat.budget")}
                        </p>
                      )}
                      {/* 計画83：答えの下のカード。プランが表示中（ok・最新の案）なら、入っていない体験に「プランに入れる」 */}
                      {m.role === "assistant" && i < messages.length && !!m.cards?.length && !(m.revealId ? !settledPlan.has(m.revealId) : m.replayThought && !settledRows.has(i)) && (
                        <AnswerCards
                          cards={m.cards}
                          busy={busy}
                          canAdd={(id) => !historical && plan?.status === "ok" && !plan.slots.some(s => s.activity_id === id)}
                          onAdd={(action) => void handlePlanAction(action)}
                        />
                      )}
                      {/* 案の札は当時の返答に残す。現在の条件・質問は最新のアンカーに置く。 */}
                      {m.proposalPlan?.status === "ok" && (m.proposalPlan.snapshot_id !== plan?.snapshot_id || (!revealing && !chatTraceWaiting)) && <PlanSummaryCard plan={m.proposalPlan} onOpen={() => openProposal(m.proposalPlan!)} {...(!historical && m.proposalPlan.snapshot_id === plan?.snapshot_id && planControls ? { onAction: handlePlanAction, busy: planControls.busy } : {})} />}
                      {i === planAnchor && !(pending && planThisTurn) && planBlock}
                    </div>
                  ))}

                  {/* 進行中のターンで届いたプラン（本文より先に届く：§7.1）。 */}
                  {pending && planThisTurn && planBlock}
                  {loadState === "failed" && !empty && loadFailedBlock}
                  {cancelNote && <p role="status" className="text-muted-foreground text-sm">{t("chat.cancel_failed")}</p>}
                  <div ref={bottomRef} data-testid="chat-tail-marker">
                    {hasSubmittedRef.current && (
                      <div
                        data-testid="chat-tail-spacer"
                        style={{ height: `${tailSpacerHeight}px` }}
                        aria-hidden
                      />
                    )}
                  </div>
                </div>
              </div>
            </div>

            {/* 下部の入力欄（画面の下辺はここの領分＝下部ナビは置かない） */}
            <div
              ref={composerBarRef}
              data-testid="chat-composer-bar"
              className="absolute bottom-0 left-0 right-0 z-30 px-4 pt-2 pb-3 bg-background group/composer"
            >
              {messages.length > 0 && showScrollBottom && (
                <>
                {/* 矢印の下地：本文の文字に矢印が重ならないよう、入力欄の上に背景色へ溶ける帯を重ねる */}
                <div
                  aria-hidden="true"
                  data-testid="chat-scroll-fade"
                  className="pointer-events-none absolute bottom-full left-0 right-0 h-[80px] max-lg:group-focus-within/composer:hidden"
                  style={{ background: "linear-gradient(to top, var(--background) 72%, transparent)" }}
                />
                <button
                  type="button"
                  onClick={() =>
                    scrollContainerRef.current?.scrollTo({
                      top: scrollContainerRef.current.scrollHeight,
                      behavior: "smooth",
                    })
                  }
                  aria-label={t("chat.scroll_bottom")}
                  data-testid="chat-scroll-bottom"
                  className="absolute bottom-[calc(100%+16px)] left-1/2 -translate-x-1/2 flex h-11 w-11 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--input-background)] text-foreground max-lg:group-focus-within/composer:hidden"
                >
                  <ArrowDown size={18} />
                </button>
                </>
              )}
              <div className="w-full max-w-[680px] mx-auto">
                {composerBox}
                {/* 免責は ChatGPT / Claude と同じく入力欄の下に 1 行だけ（2026-11-05） */}
                {started && (
                  <p
                    className="chat-disclaimer text-muted-foreground pt-1.5"
                    style={{ fontSize: "14px" }}
                  >
                    {t("chat.disclaimer")}
                  </p>
                )}
              </div>
            </div>
          </>
        )}
      </div>
      {showPanel && (
        <PlanPanel
          controls={panelControls!}
          onClose={() => { setPanelOpen(false); setSelectedProposal(null); }}
          onSave={handleSave}
          saveState={saveState}
          snapshotId={currentSnapshotId}
          conversationId={conversationId}
          onAuthError={onAuthError}
        />
      )}
      {!wide && overlayOpen && panelReady && planControls && (
        <PlanOverlay
          controls={panelControls!}
          onClose={() => { closeOverlay(); setSelectedProposal(null); }}
          onSave={handleSave}
          saveState={saveState}
          snapshotId={currentSnapshotId}
          conversationId={conversationId}
          onAuthError={onAuthError}
        />
      )}
    </div>
  );
}

/**
 * 右上の ID のボタンと小さなメニュー（名前・ID・JA | EN・「ログアウト」）。390px 幅では「マイプラン」と
 * 名前・ID・ログアウトを横に並べきれないので、ID だけを見せてメニューに畳む（計画3 Task 3）。
 * 言語の切り替えもここ（ヘッダーを 390px に収めたまま。計画6 Task 5）。
 */
function UserMenu({
  user,
  onLogout,
  lang,
  onChangeLang,
}: {
  user: User;
  onLogout?: () => void;
  lang: Lang;
  onChangeLang: (lang: Lang) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [langBusy, setLangBusy] = useState(false);
  const [langFailed, setLangFailed] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const menuId = useId();

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        toggleRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={wrapRef} className="relative">
      <button
        ref={toggleRef}
        type="button"
        className="min-h-[44px] min-w-11 max-w-[30vw] truncate whitespace-nowrap px-2 font-[family-name:var(--font-sans)] text-muted-foreground rounded-full hover:bg-surface-soft"
        style={{ fontSize: "14px" }}
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={t("chat.account", { name: user.display_name })}
        data-testid="chat-user-menu"
        onClick={() => setOpen((v) => !v)}
      >
        {user.display_name}
      </button>
      {open && (
        <div
          id={menuId}
          className="absolute right-0 top-full mt-1 w-56 max-w-[calc(100vw-16px)] rounded-[16px] border border-border-soft bg-card p-3"
          data-testid="chat-user-menu-panel"
        >
          <div className="flex flex-col gap-0.5 text-muted-foreground" data-testid="chat-user">
            <span className="whitespace-normal text-foreground" style={{ fontSize: "14px" }}>
              {user.display_name}
            </span>
          </div>
          <div
            role="group"
            aria-label={t("chat.language")}
            className="mt-2 flex items-center gap-1"
            data-testid="chat-lang-switch"
          >
            {(["ja", "en"] as const).map((l, i) => (
              <span key={l} className="contents">
                {i > 0 && (
                  <span aria-hidden className="text-muted-foreground">
                    |
                  </span>
                )}
                <button
                  type="button"
                  aria-pressed={lang === l}
                  disabled={langBusy}
                  onClick={() => {
                    if (lang === l) return;
                    setLangBusy(true);
                    setLangFailed(false);
                    onChangeLang(l).then(
                      () => setLangBusy(false),
                      () => {
                        setLangBusy(false);
                        setLangFailed(true);
                      },
                    );
                  }}
                  className={
                    "flex-1 rounded-[12px] border disabled:opacity-60 " +
                    (lang === l
                      ? "border-primary bg-[var(--surface-cream-strong)] text-[var(--primary-active)]"
                      : "border-input-border bg-card text-foreground")
                  }
                  style={{ fontSize: "14px", minHeight: "44px" }}
                >
                  {l.toUpperCase()}
                </button>
              </span>
            ))}
          </div>
          {langFailed && (
            <p role="alert" className="mt-1 text-destructive" style={{ fontSize: "14px" }}>
              {t("chat.lang_failed")}
            </p>
          )}
          {onLogout && (
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                onLogout();
              }}
              className="mt-2 min-h-[44px] w-full rounded-lg border border-input-border text-foreground"
              style={{ fontSize: "14px" }}
            >
              {t("chat.logout")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
