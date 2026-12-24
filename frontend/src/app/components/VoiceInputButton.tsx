import { Mic } from "lucide-react";
import { type RefObject } from "react";
import { useLang } from "../lib/i18n";
import { useVoiceInput, voiceSupported } from "../lib/voice";

type Props = {
  disabled: boolean;
  inputRef: RefObject<HTMLTextAreaElement>;
  setInput: (text: string) => void;
};
export function VoiceInputButton(props: Props) {
  return voiceSupported() ? <SupportedVoiceInput {...props} /> : null;
}
function SupportedVoiceInput({ disabled, inputRef, setInput }: Props) {
  const { t } = useLang();
  const voice = useVoiceInput(disabled, (text) => {
    const el = inputRef.current;
    if (!el) return;
    const start = el.selectionStart;
    const end = el.selectionEnd;
    const prefix = start > 0 && !/\s/.test(el.value[start - 1]!) ? " " : "";
    const insertion = prefix + text;
    setInput(el.value.slice(0, start) + insertion + el.value.slice(end));
    requestAnimationFrame(() => {
      if (!el.isConnected) return;
      el.focus();
      el.setSelectionRange(start + insertion.length, start + insertion.length);
    });
  });
  const recording = voice.state === "recording";
  return (
    <>
      <button
        type="button"
        data-testid="voice-button"
        className={`voice-button${recording ? " is-recording" : ""}`}
        aria-label={t(recording ? "voice.stop" : "voice.input")}
        aria-pressed={recording}
        aria-busy={voice.state === "transcribing" || voice.state === "requesting"}
        disabled={
          disabled || voice.state === "transcribing" || voice.state === "requesting"
        }
        onClick={() => void voice.tap()}
      >
        <Mic aria-hidden size={20} strokeWidth={2.25} />
        {recording && voice.level !== null && (
          <span className="voice-meter" aria-hidden>
            <span style={{ transform: `scaleX(${voice.level})` }} />
          </span>
        )}
      </button>
      <span
        className="voice-status"
        data-testid="voice-status"
        role="status"
        aria-live="polite"
      >
        {voice.status}
      </span>
    </>
  );
}
