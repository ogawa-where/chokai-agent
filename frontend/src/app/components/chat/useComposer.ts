// 入力欄の状態：文字・送信を断られたときの 1 行・高さの自動調整・完了後のフォーカス。
import { useEffect, useLayoutEffect, useRef, useState } from "react";

/** サーバーが発話を断った（413・422）。長さが原因（too_long・413）なら long、それ以外はサーバの文（辞書の文）。 */
interface RejectedInput {
  long: boolean;
  text: string;
}

export function useComposer(questionKey: string) {
  const [input, setInput] = useState("");
  // 質問カードの「自分の言葉で答える」を選んだ（入力欄が回答用になる）。質問が替わったら戻る。
  const [freeAnswer, setFreeAnswer] = useState(false);
  // 「鳥海国定公園について聞く」を選んだ（入力欄が質問用になる）。
  const [askMode, setAskMode] = useState(false);
  useEffect(() => setFreeAnswer(false), [questionKey]);
  const [rejected, setRejected] = useState<RejectedInput | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // 入力欄は打った分だけ伸びる（composer-input の max-height で頭打ち）。
  // 高さは中身にしか依存しないので、描画前に測って詰める。
  useLayoutEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [input]);

  return {
    input,
    setInput,
    rejected,
    setRejected,
    inputRef,
    freeAnswer,
    setFreeAnswer,
    askMode,
    setAskMode,
    inputChars: [...input].length,
    onChange(value: string) {
      setInput(value);
      setRejected(null);
    },
  };
}

export type Composer = ReturnType<typeof useComposer>;

/**
 * 応答の完了・エラー・409 のあと、入力欄へフォーカスを戻す（送信中は disabled でフォーカスが body に落ちる）。
 * タッチ端末では戻さない（ソフトキーボードが開いて応答が隠れる）。
 */
export function useRefocusWhenIdle(busy: boolean, inputRef: { readonly current: HTMLTextAreaElement | null }) {
  const wasBusyRef = useRef(false);
  useEffect(() => {
    if (wasBusyRef.current && !busy && !window.matchMedia?.("(pointer: coarse)").matches) {
      const active = document.activeElement;
      if (!active || active === document.body) inputRef.current?.focus({ preventScroll: true });
    }
    wasBusyRef.current = busy;
  }, [busy, inputRef]);
}
