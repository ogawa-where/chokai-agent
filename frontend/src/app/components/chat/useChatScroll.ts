// 会話ログのスクロール制御：発話のアンカーと末尾スペーサー（useLatestUserAnchor）、重なる入力欄の実高さの測定、
// 最下部ボタンの表示判定、プランの先頭の表示。
import { useEffect, useLayoutEffect, useRef, useState } from "react";

import {
  CHAT_ANCHOR_TOP_OFFSET as TOP_OFFSET,
  prefersReducedMotion,
  resolveScrollBehavior,
} from "../../lib/chat-layout";
import type { PlanPayload } from "../../lib/plan";
import type { ToolTraceEntry } from "../../lib/toolTrace";
import type { ChatMessage } from "../chatMessages";
import type { ChatAnchor } from "./useChatAnchor";
import type { LoadState } from "./useChatSession";
import { useLatestUserAnchor } from "./useLatestUserAnchor";
import { useComposerInset, useScrollBottomVisible, useViewportEpoch } from "./useScrollMetrics";
import type { RevealRequest } from "./usePlanReveal";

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
  const { anchor, messages, pending, desktopEmptyLayout, plan, revealRequest, revealing } = options;
  const { scrollContainerRef, hasSubmittedRef, revealPlanRef, restoreScrollRef, pinnedRef } = anchor;
  const [tailSpacerHeight, setTailSpacerHeight] = useState(0);
  const latestUserRef = useRef<HTMLDivElement>(null);
  const planBlockRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const composerBarRef = useRef<HTMLDivElement>(null);
  const composerInset = useComposerInset(composerBarRef, desktopEmptyLayout);
  const composerInsetRef = useRef(composerInset);
  composerInsetRef.current = composerInset;
  const viewportEpoch = useViewportEpoch(scrollContainerRef, desktopEmptyLayout);

  // アンカーが動かしたあとに最下部ボタンを測る（レイアウト効果は宣言の順に走る）。
  useLatestUserAnchor({
    ...options,
    latestUserRef,
    bottomRef,
    composerInset,
    tailSpacerHeight,
    setTailSpacerHeight,
    viewportEpoch,
  });
  const showScrollBottom = useScrollBottomVisible(scrollContainerRef, {
    messages,
    pending,
    tailSpacerHeight,
    relayoutKey: desktopEmptyLayout,
  });

  // 過去の会話を開いた直後（読み込み・再読み込み）は、最後の発話をヘッダーの下に合わせる。
  // 最下部より下になるときは最下部で止まる。先頭（最初の発話）に着地して最新のプランや答えが画面外になるのを防ぐ。
  // 送信後の追従（useLatestUserAnchor）とは別で、読み込みの 1 回だけ。
  useLayoutEffect(() => {
    if (!restoreScrollRef.current || messages.length === 0) return;
    const box = scrollContainerRef.current;
    if (!box) return;
    restoreScrollRef.current = false;
    // アンカーと同じ発話（latestUserRef の行）。後から上の高さが変わっても、利用者が触れるまでその位置に保つ（pin）。
    const users = box.querySelectorAll<HTMLElement>('[data-testid="chat-message-user"]');
    const latest =
      latestUserRef.current?.querySelector<HTMLElement>('[data-testid="chat-message-user"]') ?? users[users.length - 1];
    pinnedRef.current = Boolean(latest);
    const max = Math.max(0, box.scrollHeight - box.clientHeight);
    const dest = latest
      ? box.scrollTop + latest.getBoundingClientRect().top - box.getBoundingClientRect().top - TOP_OFFSET
      : max;
    box.scrollTop = Math.max(0, Math.min(max, dest));
  }, [messages, plan, restoreScrollRef, pinnedRef, scrollContainerRef]);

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
    // 文のあとに要約カードが出たら、カードの末尾ではなく頭（日付と最初の行）まで送る。
    // 末尾まで送ると返答の文とカードの頭が上へ流れ、行がふわっと出るところが見えない（390×844）。
    const card = revealing ? null : block.querySelector('[data-testid="plan-summary"]');
    if (card)
      overflow = Math.min(
        overflow,
        Math.max(0, card.getBoundingClientRect().top - box.getBoundingClientRect().top - TOP_OFFSET),
      );
    if (overflow > 0) box.scrollTop += overflow;
  }, [revealing, revealRequest, plan, composerInset, hasSubmittedRef, scrollContainerRef]);

  return {
    showScrollBottom,
    tailSpacerHeight,
    setTailSpacerHeight,
    composerInset,
    latestUserRef,
    planBlockRef,
    bottomRef,
    composerBarRef,
  };
}
