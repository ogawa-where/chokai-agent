// 入力欄（丸い入力欄・送る／止めるボタン・断られた理由・文字数）。空の画面と会話中で共用する。
import { ArrowUp } from "lucide-react";

import type { User } from "../../lib/auth";
import { useLang } from "../../lib/i18n";
import { COUNT_SHOWN_FROM, MAX_MESSAGE_CHARS } from "../../lib/limits";
import { useIsNarrow } from "../../lib/useIsDesktop";
import { ModelBadge } from "../ModelBadge";
import { VoiceInputButton } from "../VoiceInputButton";
import type { Composer as ComposerState } from "./useComposer";

interface Props {
  composer: ComposerState;
  /** 送信中か、最新の会話を読み終えていない間は入力できない。 */
  locked: boolean;
  /** 応答の生成中か /plan の処理中（送るボタンが止めるボタンになる）。 */
  generating: boolean;
  /** 声の入力も止める（送信中）。 */
  voiceDisabled: boolean;
  user?: User;
  modelRefresh: number;
  onSubmit: () => void;
  onStop: () => void;
}

export function Composer({ composer, locked, generating, voiceDisabled, user, modelRefresh, onSubmit, onStop }: Props) {
  const { t } = useLang();
  const narrow = useIsNarrow();
  const { input, inputChars, inputRef, rejected, freeAnswer, askMode } = composer;
  return (
    <>
      <div className="composer">
        <textarea
          ref={inputRef}
          rows={1}
          value={input}
          onChange={(e) => composer.onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || e.shiftKey) return;
            // 日本語 IME の変換確定も Enter を投げる。ここで送信すると未変換の
            // かな（「まるいけ」等）がそのまま飛ぶ。
            // Safari は確定の Enter を isComposing=false・keyCode 229 で送る。
            if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return;
            e.preventDefault();
            onSubmit();
          }}
          disabled={locked}
          placeholder={t(
            freeAnswer
              ? narrow
                ? "chat.free_answer_placeholder_short"
                : "chat.free_answer_placeholder"
              : askMode
                ? narrow
                  ? "chat.ask_placeholder_short"
                  : "chat.ask_placeholder"
                : narrow
                  ? "chat.placeholder_short"
                  : "chat.placeholder",
          )}
          aria-label={t("chat.placeholder")}
          data-testid="chat-input"
          className="composer-input disabled:opacity-60"
          style={{ fontSize: "1rem", lineHeight: 1.6 }}
        />
        <div className="composer-actions">
          {/* 実験では参加者のモデルを固定するので、選択肢は管理者にだけ見せる */}
          {user?.is_admin && <ModelBadge isAdmin refreshKey={modelRefresh} />}
          <VoiceInputButton disabled={voiceDisabled} inputRef={inputRef} setInput={composer.setInput} />
          <button
            onClick={() => {
              if (generating) onStop();
              else onSubmit();
            }}
            disabled={!generating && (locked || input.trim().length === 0 || inputChars > MAX_MESSAGE_CHARS)}
            aria-label={t(generating ? "chat.stop" : "chat.send")}
            data-testid={generating ? "chat-stop" : "chat-send"}
            className="composer-button bg-primary text-primary-foreground disabled:bg-[var(--primary-disabled)] disabled:text-[var(--primary-disabled-foreground)] disabled:border disabled:border-[var(--primary-disabled-border)] disabled:opacity-100"
          >
            {generating ? (
              <span aria-hidden className="composer-stop" />
            ) : (
              <ArrowUp aria-hidden size={20} strokeWidth={2.25} />
            )}
          </button>
        </div>
      </div>
      {rejected && (
        <p
          data-testid={rejected.long ? "chat-too-long" : "chat-rejected"}
          role="alert"
          className="text-destructive"
          style={{ fontSize: "0.875rem" }}
        >
          {rejected.long ? t("chat.too_long", { max: MAX_MESSAGE_CHARS }) : rejected.text}
        </p>
      )}
      {inputChars >= COUNT_SHOWN_FROM && (
        <p
          data-testid="chat-count"
          aria-live="polite"
          className={inputChars > MAX_MESSAGE_CHARS ? "text-destructive" : "text-muted-foreground"}
          style={{ fontSize: "0.875rem" }}
        >
          {inputChars > MAX_MESSAGE_CHARS
            ? t("chat.count_over", { n: inputChars - MAX_MESSAGE_CHARS, max: MAX_MESSAGE_CHARS })
            : t("chat.count_left", { n: MAX_MESSAGE_CHARS - inputChars })}
        </p>
      )}
    </>
  );
}
