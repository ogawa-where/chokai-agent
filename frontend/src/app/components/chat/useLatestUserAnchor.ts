// 送信した発話をヘッダー下へアンカーする（Claude / ChatGPT 型）。
// 最終ターンの下にスクロール余地（末尾スペーサー）を作ってから発話を上端へ送り、応答追加ではスペーサーだけ縮めて
// スクロール位置は動かさない ＝ 発話は上端に留まり、応答が下へ伸びていく。
import { useEffect, useLayoutEffect, useRef, type Dispatch, type RefObject, type SetStateAction } from "react";

import {
  CHAT_ANCHOR_TOP_OFFSET as TOP_OFFSET,
  calculateChatTailSpacerHeight,
  prefersReducedMotion,
  resolveScrollBehavior,
} from "../../lib/chat-layout";
import type { ToolTraceEntry } from "../../lib/toolTrace";
import type { ChatMessage } from "../chatMessages";
import type { ChatAnchor } from "./useChatAnchor";
import type { LoadState } from "./useChatSession";

const ANCHOR_DURATION_MS = 380;

/** アンカー対象の行：質問への自由回答なら最後の質問・回答・応答、そうでなければ最新の発話（無ければ、その後ろの最初の応答かプラン）。 */
function resolveLatestUser(container: HTMLElement | null, row: HTMLElement | null, freeAnswerAnchor: boolean) {
  const candidates = freeAnswerAnchor
    ? container?.querySelectorAll<HTMLElement>(
        '[data-testid="chat-question"], [data-testid="inline-answer"], [data-testid="chat-message-assistant"]',
      )
    : null;
  return candidates?.length
    ? candidates[candidates.length - 1]
    : (row?.querySelector<HTMLElement>('[data-testid="chat-message-user"]') ??
        (row &&
          Array.from(
            container!.querySelectorAll<HTMLElement>(
              '[data-testid="chat-message-assistant"], [data-testid="chat-plan-block"]',
            ),
          ).find((el) => Boolean(row.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING))) ??
        null);
}

interface AnimationRefs {
  animatingUntilRef: { current: number };
  cancelRef: { current: (() => void) | null };
}

/**
 * ブラウザ任せの smooth はストリーミング中のレイアウト変化で途中で止まることがあるため、
 * rAF で自前に動かす（約 380ms・ease-out）。利用者が触れたら止める。終点は毎フレーム測り直す。
 */
function animateAnchor(
  container: HTMLElement,
  target: HTMLElement,
  { animatingUntilRef, cancelRef }: AnimationRefs,
  onDone: () => void,
) {
  cancelRef.current?.();
  const start = container.scrollTop;
  const startedAt = performance.now();
  let frame = 0;
  let cancelled = false;
  const cancel = () => {
    cancelled = true;
    cancelAnimationFrame(frame);
    animatingUntilRef.current = 0;
    container.removeEventListener("wheel", cancel);
    container.removeEventListener("touchstart", cancel);
    cancelRef.current = null;
  };
  cancelRef.current = cancel;
  container.addEventListener("wheel", cancel, { passive: true });
  container.addEventListener("touchstart", cancel, { passive: true });
  const step = (now: number) => {
    if (cancelled) return;
    // 終点は毎フレーム測り直す（スペーサーや応答の伸びに追随）。
    const dest = Math.max(
      0,
      Math.min(
        container.scrollHeight - container.clientHeight,
        container.scrollTop + target.getBoundingClientRect().top - container.getBoundingClientRect().top - TOP_OFFSET,
      ),
    );
    const t = Math.min(1, (now - startedAt) / ANCHOR_DURATION_MS);
    const eased = 1 - Math.pow(1 - t, 3);
    container.scrollTop = start + (dest - start) * eased;
    if (t < 1) frame = requestAnimationFrame(step);
    else {
      cancel();
      onDone();
    }
  };
  frame = requestAnimationFrame(step);
}

interface Options {
  anchor: ChatAnchor;
  latestUserRef: RefObject<HTMLDivElement>;
  bottomRef: RefObject<HTMLDivElement>;
  loadState: LoadState;
  messages: ChatMessage[];
  pending: boolean;
  streamingText: string | null;
  toolTrace: ToolTraceEntry[];
  freeAnswer: boolean;
  composerInset: number;
  tailSpacerHeight: number;
  setTailSpacerHeight: Dispatch<SetStateAction<number>>;
  viewportEpoch: number;
}

export function useLatestUserAnchor(o: Options) {
  const {
    anchor,
    latestUserRef,
    bottomRef,
    messages,
    pending,
    streamingText,
    toolTrace,
    freeAnswer,
    composerInset,
    tailSpacerHeight,
    viewportEpoch,
  } = o;
  const {
    scrollContainerRef,
    hasSubmittedRef,
    shouldAnchorUserRef,
    pinnedRef,
    spacerAdjustRunsRef,
    freeAnswerAnchorRef,
  } = anchor;
  const preservedScrollTopRef = useRef<number | null>(null);
  const animationRefs = { animatingUntilRef: useRef(0), cancelRef: useRef<(() => void) | null>(null) };
  const { animatingUntilRef, cancelRef } = animationRefs;

  useEffect(() => () => cancelRef.current?.(), [cancelRef]);

  const resolve = () =>
    resolveLatestUser(scrollContainerRef.current, latestUserRef.current, freeAnswerAnchorRef.current);
  // 下のアンカー用の effect は messages などが変わったときだけ走らせたい。そこで呼ぶ関数（毎回作り直される）は
  // 依存に入れず、最新のものをこの ref から呼ぶ（入れると描画のたびに効果が走り、スクロールが毎回動く）。
  const pinRef = useRef<() => void>(() => {});
  // アンカー済みの発話がヘッダー直下からずれていたら、スクロール位置だけ直す。
  pinRef.current = () => {
    const container = scrollContainerRef.current;
    const latestUser = resolve();
    if (
      !pinnedRef.current ||
      !container ||
      !latestUser ||
      shouldAnchorUserRef.current ||
      Date.now() < animatingUntilRef.current
    )
      return;
    const delta = latestUser.getBoundingClientRect().top - container.getBoundingClientRect().top - TOP_OFFSET;
    if (Math.abs(delta) > 1) container.scrollTop += delta;
  };
  // 上のブロックの高さが（質問の挿入・画像の読み込みなどで）後から変わっても、位置を保つ。
  useEffect(() => {
    const content = scrollContainerRef.current?.firstElementChild;
    if (!content || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => pinRef.current());
    observer.observe(content);
    return () => observer.disconnect();
  }, [o.loadState, scrollContainerRef]);

  useLayoutEffect(() => {
    const container = scrollContainerRef.current;
    const latestUser = resolve();
    const tail = bottomRef.current;
    if (!hasSubmittedRef.current || !container || !latestUser || !tail) return;

    if (preservedScrollTopRef.current !== null) {
      // 滑らかに動かしている最中（約 0.8 秒）は位置を戻さない：戻すと動きが途中で止まる。
      if (
        !pinnedRef.current &&
        Date.now() >= animatingUntilRef.current &&
        container.scrollTop !== preservedScrollTopRef.current
      )
        container.scrollTop = preservedScrollTopRef.current;
      preservedScrollTopRef.current = null;
    }
    // 縮小で scrollTop が最大値に丸められないだけの余地も残す。
    const nextSpacerHeight = Math.max(
      calculateChatTailSpacerHeight(
        container.clientHeight,
        TOP_OFFSET,
        Math.max(0, tail.offsetTop - latestUser.offsetTop),
        composerInset,
      ),
      shouldAnchorUserRef.current || container.scrollHeight === 0
        ? 0
        : tailSpacerHeight + container.scrollTop + container.clientHeight - container.scrollHeight,
    );
    if (
      Math.abs(nextSpacerHeight - tailSpacerHeight) > 1 &&
      // 動かしている最中はスペーサーを縮めない（終点が手前に引き戻される）。
      !(nextSpacerHeight < tailSpacerHeight && Date.now() < animatingUntilRef.current) &&
      spacerAdjustRunsRef.current < 3
    ) {
      // スペーサーを先に DOM へ反映させ、再実行された回でアンカーする
      // （余地が無い状態で飛ばすと最下部で止まり、発話が上端に着かない）。
      spacerAdjustRunsRef.current += 1;
      preservedScrollTopRef.current = container.scrollTop;
      o.setTailSpacerHeight(nextSpacerHeight);
      return;
    }
    spacerAdjustRunsRef.current = 0;

    if (!shouldAnchorUserRef.current) {
      pinRef.current();
      return;
    }
    shouldAnchorUserRef.current = false;
    // scroll-margin-top（= TOP_OFFSET）ぶん手前で止まるので、固定ヘッダーに潜り込まない。
    // ブラウザ任せにすることで、スクロール可能な祖先の取り違えや端数の計算ずれを持ち込まない。
    latestUser.style.scrollMarginTop = `${TOP_OFFSET}px`;
    if (prefersReducedMotion()) {
      animatingUntilRef.current = 0;
      latestUser.scrollIntoView({ behavior: resolveScrollBehavior(true), block: "start" });
      return;
    }
    animatingUntilRef.current = Date.now() + ANCHOR_DURATION_MS + 120;
    animateAnchor(container, latestUser, animationRefs, () => pinRef.current());
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 依存は意図して絞っている（上のコメントの通り。ref と毎回作り直される関数は入れない）
  }, [composerInset, freeAnswer, messages, pending, streamingText, tailSpacerHeight, toolTrace, viewportEpoch]);
}
