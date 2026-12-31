// 送信した発話をヘッダー下へアンカーする仕組みの共有状態（実際のスクロールは useChatScroll が行う）。
// 送信・プラン操作・会話の切り替えが「アンカーしてよい」と知らせるための旗を持つ。
import { useRef, type KeyboardEvent as ReactKeyboardEvent } from "react";

export function useChatAnchor() {
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const hasSubmittedRef = useRef(false);
  const shouldAnchorUserRef = useRef(false);
  // 送信後は、利用者が自分でスクロールするまで最新の発話をヘッダー直下に保つ。
  const pinnedRef = useRef(false);
  // 末尾スペーサーの再調整回数（送信サイクルごとにリセット）。スクロール領域の高さが確定した今は1回で収束するが、
  // 将来レイアウトが崩れて「スペーサー追加→clientHeight増→スペーサー再拡大…」に戻ったときに
  // Maximum update depth まで走らせないための安全弁として残す。
  const spacerAdjustRunsRef = useRef(0);
  // 最新メッセージの後ろへ移動したプランの先頭をヘッダー下へ表示する。
  const revealPlanRef = useRef(false);
  const freeAnswerAnchorRef = useRef(false);
  // 過去の会話を読み込んだ直後に、最新の発話の位置へ一度だけ送る旗（useChatScroll が使う）。
  const restoreScrollRef = useRef(false);

  const anchorLatestUser = () => {
    hasSubmittedRef.current = true;
    shouldAnchorUserRef.current = true;
    pinnedRef.current = true;
    spacerAdjustRunsRef.current = 0;
    revealPlanRef.current = false;
  };
  // 利用者が自分でスクロールしたら、発話を固定する追従をやめる。
  const releasePin = () => {
    pinnedRef.current = false;
  };
  const releasePinByKey = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (
      ["PageUp", "PageDown", "Home", "End", "ArrowUp", "ArrowDown", " "].includes(e.key) &&
      !(e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLInputElement)
    )
      releasePin();
  };

  return {
    scrollContainerRef,
    hasSubmittedRef,
    shouldAnchorUserRef,
    pinnedRef,
    spacerAdjustRunsRef,
    revealPlanRef,
    freeAnswerAnchorRef,
    restoreScrollRef,
    anchorLatestUser,
    releasePin,
    releasePinByKey,
  };
}

export type ChatAnchor = ReturnType<typeof useChatAnchor>;
