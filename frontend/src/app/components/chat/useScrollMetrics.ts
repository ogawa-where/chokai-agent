// 会話ログの寸法の測定：重なる入力欄の高さ、スクロール領域の高さの変化、最下部から離れているか。
import { useEffect, useLayoutEffect, useState, type RefObject } from "react";

import type { ChatMessage } from "../chatMessages";
import { COMPOSER_GAP, DEFAULT_COMPOSER_INSET, contentScrollHeight, isFarFromChatBottom } from "../../lib/chat-layout";

/**
 * composer は会話ログの上に重なる（absolute）。覆われた分をスクロール領域の padding-bottom として実測で確保する
 * （入力欄は打つほど伸びるので固定値では最終行が composer の下に隠れる）。
 */
export function useComposerInset(composerBarRef: RefObject<HTMLDivElement>, relayoutKey: boolean) {
  const [composerInset, setComposerInset] = useState(DEFAULT_COMPOSER_INSET);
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
  }, [relayoutKey, composerBarRef]);
  return composerInset;
}

/** スクロール領域の高さが変わったら（回転・ソフトキーボード・ウィンドウ変形）増える数。末尾スペーサーを測り直すきっかけ。 */
export function useViewportEpoch(scrollContainerRef: RefObject<HTMLDivElement>, relayoutKey: boolean) {
  const [viewportEpoch, setViewportEpoch] = useState(0);
  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => setViewportEpoch((n) => n + 1));
    observer.observe(container);
    return () => observer.disconnect();
  }, [relayoutKey, scrollContainerRef]);
  return viewportEpoch;
}

/**
 * 最下部ボタンの表示判定。スクロールイベント（passive で登録し、読み進める操作を妨げない。空状態から会話表示へ
 * 切り替わる際は要素へ登録し直す）と、メッセージ追加で scrollHeight が変わったときに行う。
 * 応答時に行うのは判定だけで、スクロール位置自体は変更しない。
 */
export function useScrollBottomVisible(
  scrollContainerRef: RefObject<HTMLDivElement>,
  {
    messages,
    pending,
    tailSpacerHeight,
    relayoutKey,
  }: { messages: ChatMessage[]; pending: boolean; tailSpacerHeight: number; relayoutKey: boolean },
) {
  const [visible, setVisible] = useState(false);
  const measure = (container: HTMLElement) =>
    setVisible(
      messages.length > 0 &&
        isFarFromChatBottom(contentScrollHeight(container), container.clientHeight, container.scrollTop),
    );
  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container) return;
    const update = () => measure(container);
    update();
    container.addEventListener("scroll", update, { passive: true });
    return () => container.removeEventListener("scroll", update);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 件数が変わったときだけ登録し直す
  }, [relayoutKey, messages.length, scrollContainerRef]);
  useLayoutEffect(() => {
    const container = scrollContainerRef.current;
    if (container) measure(container);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- メッセージ・送信中・スペーサーの高さが変わるたびに測る
  }, [relayoutKey, messages, pending, tailSpacerHeight, scrollContainerRef]);
  return visible;
}
