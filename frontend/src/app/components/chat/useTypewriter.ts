// 返答のタイプライター表示。届いた token をいったん貯め、16ms ごとに少しずつ吐き出して streamingText にする。
// 「考えました」の段が畳まれる（answerVisible）までは吐き出さない。
import { useEffect, useRef, useState } from "react";

import { takeTypewriterStep } from "../../lib/chat-layout";

export function useTypewriter() {
  const [streamingText, setStreamingText] = useState<string | null>(null);
  const bufferRef = useRef("");
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const finalizingRef = useRef(false);
  const drainedRef = useRef<(() => void) | null>(null);
  const answerVisibleRef = useRef(false);

  const flushDrained = () => {
    drainedRef.current?.();
    drainedRef.current = null;
  };
  const clearTimer = () => {
    if (timerRef.current !== null) clearInterval(timerRef.current);
    timerRef.current = null;
  };

  const ensure = () => {
    if (!answerVisibleRef.current || timerRef.current !== null) return;
    timerRef.current = setInterval(() => {
      const [next, rest] = takeTypewriterStep(bufferRef.current, finalizingRef.current);
      bufferRef.current = rest;
      if (next) setStreamingText((current) => `${current ?? ""}${next}`);
      if (!rest) {
        clearTimer();
        flushDrained();
      }
    }, 16);
  };

  useEffect(
    () => () => {
      clearTimer();
      flushDrained();
    },
    [],
  );

  return {
    streamingText,
    setStreamingText,
    /** 1 ターンの始まり：貯めた分と段の状態を捨てる。 */
    begin() {
      answerVisibleRef.current = false;
      setStreamingText(null);
      bufferRef.current = "";
      finalizingRef.current = false;
    },
    push(token: string) {
      bufferRef.current += token;
      ensure();
    },
    /** サーバが本文を直した：まだ吐き出していない分は捨てる。 */
    discardBuffered() {
      bufferRef.current = "";
    },
    isAnswerVisible: () => answerVisibleRef.current,
    markAnswerVisible() {
      answerVisibleRef.current = true;
    },
    /** 吐き切るまで待つ（吐き切ったとき、または halt・showAll で解決する）。 */
    waitDrained: () =>
      new Promise<void>((resolve) => {
        drainedRef.current = resolve;
      }),
    /** 確定に入る：残りは一度に出せる速さで吐き出す。 */
    startFinalizing() {
      finalizingRef.current = true;
    },
    hasUndisplayed: () => answerVisibleRef.current && Boolean(bufferRef.current || timerRef.current !== null),
    ensure,
    /** 止める：吐き出しをやめ、待っている処理を進める。 */
    halt() {
      clearTimer();
      bufferRef.current = "";
      flushDrained();
    },
    /** 段が畳まれた・止められた：本文をいま全部見せる。 */
    showAll(answer: string) {
      answerVisibleRef.current = true;
      clearTimer();
      bufferRef.current = "";
      setStreamingText(answer);
      flushDrained();
    },
  };
}

export type Typewriter = ReturnType<typeof useTypewriter>;
