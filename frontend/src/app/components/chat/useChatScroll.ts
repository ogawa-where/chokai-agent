// 会話ログのスクロール制御：送信した発話のヘッダー下へのアンカー、末尾スペーサー、
// 重なる入力欄の実高さの測定、最下部ボタンの表示判定、プランの先頭の表示。
import { useEffect, useLayoutEffect, useRef, useState } from "react";

import {
  CHAT_ANCHOR_TOP_OFFSET,
  COMPOSER_GAP,
  DEFAULT_COMPOSER_INSET,
  calculateChatTailSpacerHeight,
  contentScrollHeight,
  isFarFromChatBottom,
  prefersReducedMotion,
  resolveScrollBehavior,
} from "../../lib/chat-layout";
import type { PlanPayload } from "../../lib/plan";
import type { ToolTraceEntry } from "../../lib/toolTrace";
import type { ChatMessage } from "../chatMessages";
import type { ChatAnchor } from "./useChatAnchor";
import type { LoadState } from "./useChatSession";
import type { RevealRequest } from "./usePlanReveal";

/** 固定ヘッダー（56px）の下へ発話をアンカーするための上端余白。 */
const TOP_OFFSET = CHAT_ANCHOR_TOP_OFFSET;
const ANCHOR_DURATION_MS = 380;

interface Options {
  anchor: ChatAnchor;
  messages: ChatMessage[];
  pending: boolean;
  streamingText: string | null;
  toolTrace: ToolTraceEntry[];
  freeAnswer: boolean;
  loadState: LoadState;
  /** デスクトップの空状態（挨拶と入力欄を縦中央に置く）。切り替わるとスクロール領域の要素が変わる。 */
  desktopEmptyLayout: boolean;
  plan: PlanPayload | null;
  revealRequest: RevealRequest | null;
  revealing: boolean;
}

export function useChatScroll(options: Options) {
  const { anchor, messages, pending, streamingText, toolTrace, freeAnswer, loadState, desktopEmptyLayout, plan, revealRequest, revealing } = options;
  const { scrollContainerRef, hasSubmittedRef, shouldAnchorUserRef, pinnedRef, spacerAdjustRunsRef, revealPlanRef, freeAnswerAnchorRef } = anchor;
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [tailSpacerHeight, setTailSpacerHeight] = useState(0);
  // composer は会話ログの上に重なる（absolute）。覆われた分をスクロール領域の padding-bottom として実測で確保する
  // （入力欄は打つほど伸びるので固定値では最終行が composer の下に隠れる）。
  const [composerInset, setComposerInset] = useState(DEFAULT_COMPOSER_INSET);
  const composerInsetRef = useRef(composerInset);
  composerInsetRef.current = composerInset;
  // 画面サイズ・ソフトキーボードでスクロール領域の高さが変わったら、末尾のスペーサーを測り直すための再計算トリガー。
  const [viewportEpoch, setViewportEpoch] = useState(0);
  const latestUserRef = useRef<HTMLDivElement>(null);
  const planBlockRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const composerBarRef = useRef<HTMLDivElement>(null);
  const preservedScrollTopRef = useRef<number | null>(null);
  const anchorAnimatingUntilRef = useRef(0);
  const anchorCancelRef = useRef<(() => void) | null>(null);

  useEffect(() => () => anchorCancelRef.current?.(), []);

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
  // 下のアンカー用の effect は messages などが変わったときだけ走らせたい。そこで呼ぶ 2 つの関数（毎回作り直される）は
  // 依存に入れず、最新のものをこの ref から呼ぶ（入れると描画のたびに効果が走り、スクロールが毎回動く）。
  const anchorFnsRef = useRef<{ pinLatestUser: () => void; animateAnchor: (container: HTMLElement, target: HTMLElement) => void } | null>(null);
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
    const observer = new ResizeObserver(() => anchorFnsRef.current?.pinLatestUser());
    observer.observe(content);
    return () => observer.disconnect();
  }, [loadState, scrollContainerRef]);

  // 最終ターンの下にスクロール余地を作ってから、送信した発話をヘッダー下へアンカーする（Claude / ChatGPT 型）。
  // 応答追加ではスペーサーだけ縮め、スクロール位置は動かさない ＝ 発話は上端に留まり、応答が下へ伸びていく。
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
      anchorFnsRef.current?.pinLatestUser();
      return;
    }
    shouldAnchorUserRef.current = false;
    // scroll-margin-top（= TOP_OFFSET）ぶん手前で止まるので、固定ヘッダーに潜り込まない。
    // ブラウザ任せにすることで、スクロール可能な祖先の取り違えや端数の計算ずれを持ち込まない。
    latestUser.style.scrollMarginTop = `${TOP_OFFSET}px`;
    if (prefersReducedMotion()) {
      anchorAnimatingUntilRef.current = 0;
      latestUser.scrollIntoView({ behavior: resolveScrollBehavior(true), block: "start" });
      return;
    }
    // ブラウザ任せの smooth はストリーミング中のレイアウト変化で途中で止まることがあるため、
    // rAF で自前に動かす（約 380ms・ease-out）。利用者が触れたら止める。
    anchorAnimatingUntilRef.current = Date.now() + ANCHOR_DURATION_MS + 120;
    anchorFnsRef.current?.animateAnchor(container, latestUser);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 依存は意図して絞っている（上のコメントの通り。ref と毎回作り直される関数は入れない）
  }, [composerInset, freeAnswer, messages, pending, streamingText, tailSpacerHeight, toolTrace, viewportEpoch]);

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
  anchorFnsRef.current = { pinLatestUser, animateAnchor };

  // プランの操作で足した行の後ろへ移ったプランの先頭を、画面の下に隠れているときだけ見える位置まで送る。
  useEffect(() => {
    if (!revealPlanRef.current) return;
    revealPlanRef.current = false;
    const block = planBlockRef.current;
    const box = scrollContainerRef.current;
    if (!block || !box) return;
    // 上へは戻さない：プランの先頭が画面の下に隠れているときだけ、先頭が見えるところまで下へ送る。
    const top = block.getBoundingClientRect().top;
    const visibleBottom = box.getBoundingClientRect().bottom - composerInsetRef.current - 56;
    if (top > visibleBottom - 48) {
      block.scrollIntoView({
        behavior: resolveScrollBehavior(prefersReducedMotion()),
        block: "start",
      });
    }
  }, [messages, revealPlanRef, scrollContainerRef]);

  // 返事の保留が解けてプランの札が出たら、札が隠れないところまで下へ送る。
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
  }, [revealing, revealRequest, plan, composerInset, hasSubmittedRef, scrollContainerRef]);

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

  // スクロール領域の高さが変わったら（回転・ソフトキーボード・ウィンドウ変形）スペーサーを測り直す。
  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => setViewportEpoch((n) => n + 1));
    observer.observe(container);
    return () => observer.disconnect();
  }, [desktopEmptyLayout, scrollContainerRef]);

  // スクロールイベントは表示状態の判定だけを行う。passive で登録し、読み進める操作を妨げない。
  // 空状態から会話表示へ切り替わる際は要素へ登録し直す。
  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container) return;
    const update = () => {
      setShowScrollBottom(
        messages.length > 0 && isFarFromChatBottom(contentScrollHeight(container), container.clientHeight, container.scrollTop),
      );
    };
    update();
    container.addEventListener("scroll", update, { passive: true });
    return () => container.removeEventListener("scroll", update);
  }, [desktopEmptyLayout, messages.length, scrollContainerRef]);

  // メッセージ追加で scrollHeight が変わっても、スクロールイベント無しでボタンを更新する。
  // 応答時に行うのは判定だけで、スクロール位置自体は変更しない。
  useLayoutEffect(() => {
    const container = scrollContainerRef.current;
    if (!container) return;
    setShowScrollBottom(
      messages.length > 0 && isFarFromChatBottom(contentScrollHeight(container), container.clientHeight, container.scrollTop),
    );
  }, [desktopEmptyLayout, messages, pending, tailSpacerHeight, scrollContainerRef]);

  return {
    showScrollBottom, tailSpacerHeight, setTailSpacerHeight, composerInset,
    latestUserRef, planBlockRef, bottomRef, composerBarRef,
  };
}
