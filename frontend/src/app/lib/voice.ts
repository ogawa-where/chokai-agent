import { useEffect, useRef, useState } from "react";
import { API_BASE, detailMessage, safeJson } from "./api";
import { errorText, useLang, type TKey } from "./i18n";

export type SilenceState = { smoothed: number; heard: boolean; lastSpeech: number };
/** 100ms ごとに測る。短い雑音はならし、話し始めは残す */
export function voiceDecision(state: SilenceState, rms: number, elapsed: number) {
  const smoothed = state.smoothed * 0.6 + rms * 0.4;
  const speech = smoothed >= 0.02;
  const next = {
    smoothed,
    heard: state.heard || speech,
    lastSpeech: speech ? elapsed : state.lastSpeech,
  };
  const action =
    elapsed >= 30000
      ? "send"
      : !next.heard && elapsed >= 8000
        ? "discard"
        : next.heard && elapsed - next.lastSpeech >= 3000
          ? "send"
          : "continue";
  return { ...next, action };
}
export function voiceSupported() {
  return (
    typeof window !== "undefined" &&
    typeof navigator !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia &&
    !!window.MediaRecorder
  );
}

export function useVoiceInput(disabled: boolean, onText: (text: string) => void) {
  const { lang, t } = useLang();
  const [state, setState] = useState<"idle" | "requesting" | "recording" | "transcribing">("idle");
  const [elapsed, setElapsed] = useState(0);
  const [level, setLevel] = useState<number | null>(null);
  const [error, setError] = useState<TKey | null>(null);
  // backend の code（stt_too_long など）から作った文。429・503 と code の無い失敗は error（固定の文）を使う。
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const session = useRef<{
    cancel: () => void;
    stop: (discard?: boolean) => void;
  } | null>(null);
  const generation = useRef(0);
  const onTextRef = useRef(onText);
  onTextRef.current = onText;
  const disabledRef = useRef(disabled);
  disabledRef.current = disabled;
  useEffect(() => {
    if (disabled) {
      generation.current++;
      session.current?.cancel();
      session.current = null;
      setState("idle");
      setLevel(null);
    }
  }, [disabled]);
  useEffect(
    () => () => {
      generation.current++;
      session.current?.cancel();
    },
    [],
  );

  async function tap() {
    if (disabledRef.current) return;
    setError(null);
    setErrorMessage(null);
    if (state === "recording") {
      session.current?.stop();
      return;
    }
    if (state !== "idle") return;
    const id = ++generation.current;
    const valid = () => generation.current === id && !disabledRef.current;
    setState("requesting");
    let stream: MediaStream | undefined;
    let recorder: MediaRecorder | undefined;
    let context: AudioContext | undefined;
    let timer: ReturnType<typeof setInterval> | undefined;
    let chunks: Blob[] = [];
    let discarded = false;
    const controller = new AbortController();
    const release = () => {
      clearInterval(timer);
      stream?.getTracks().forEach((track) => track.stop());
      stream = undefined;
      if (context) {
        void context.close().catch(() => {});
        context = undefined;
      }
    };
    const stop = (discard = false) => {
      discarded ||= discard;
      release();
      if (recorder && recorder.state !== "inactive") recorder.stop();
    };
    session.current = {
      stop,
      cancel: () => {
        controller.abort();
        stop(true);
        chunks = [];
      },
    };
    try {
      // 作成と再開は、利用者の操作の中で行う（iOS Safari）
      context = openAudioContext();
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!valid()) {
        release();
        return;
      }
      const mimeType = pickMimeType();
      recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      recorder.ondataavailable = (event) => {
        if (!discarded && event.data.size) chunks.push(event.data);
      };
      recorder.onstop = async () => {
        release();
        if (!valid()) return;
        setLevel(null);
        if (discarded) {
          chunks = [];
          setState("idle");
          return;
        }
        setState("transcribing");
        try {
          const blob = new Blob(chunks, {
            type: recorder?.mimeType || chunks[0]?.type || "audio/webm",
          });
          chunks = [];
          const text = await requestTranscript(blob, lang, controller.signal);
          if (valid()) onTextRef.current(text);
        } catch (e) {
          if (valid()) {
            const { status, shown } = e as { status?: number; shown?: string };
            if (status !== 429 && status !== 503 && shown) setErrorMessage(shown);
            else setError(status === 429 ? "voice.too_many" : status === 503 ? "voice.unavailable" : "voice.failed");
          }
        } finally {
          if (valid()) {
            setState("idle");
            session.current = null;
          }
        }
      };
      recorder.onerror = () => {
        stop(true);
        if (valid()) setError("voice.failed");
      };
      const tapped = attachAnalyser(context, stream);
      const { analyser, samples } = tapped;
      context = tapped.context;
      recorder.start();
      setElapsed(0);
      setState("recording");
      const started = Date.now();
      let silence: SilenceState = { smoothed: 0, heard: false, lastSpeech: 0 };
      timer = setInterval(() => {
        const ms = Date.now() - started;
        setElapsed(Math.floor(ms / 1000));
        if (context?.state === "running" && analyser && samples) {
          analyser.getFloatTimeDomainData(samples);
          const rms = rmsOf(samples);
          const decision = voiceDecision(silence, rms, ms);
          silence = decision;
          setLevel(Math.min(1, decision.smoothed * 8));
          if (decision.action !== "continue") {
            if (decision.action === "discard") setError("voice.no_speech");
            stop(decision.action === "discard");
          }
        } else {
          setLevel(null);
          if (ms >= 30000) stop();
        }
      }, 100);
    } catch (e) {
      release();
      chunks = [];
      if (valid()) {
        setError(micErrorKey((e as { name?: string }).name));
        setState("idle");
        session.current = null;
      }
    }
  }
  const status = voiceStatusText({ error, errorMessage, state, elapsed, t });
  return { state, level, status, tap };
}

// 録音の入れ物に使える形式を、対応している順に選ぶ。
function pickMimeType(): string | undefined {
  return ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"].find((type) =>
    MediaRecorder.isTypeSupported?.(type),
  );
}

// 音量を測る AudioContext を作って再開する（作れなければ undefined）。
function openAudioContext(): AudioContext | undefined {
  let context: AudioContext | undefined;
  try {
    const Audio =
      window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (Audio) {
      context = new Audio();
      void context.resume().catch(() => {});
    }
  } catch {
    if (context) void context.close().catch(() => {});
    context = undefined;
  }
  return context;
}

// マイクの流れに音量計をつなぐ。つなげなければ context を閉じて、音量計なしで続ける。
function attachAnalyser(
  context: AudioContext | undefined,
  stream: MediaStream,
): { context: AudioContext | undefined; analyser?: AnalyserNode; samples?: Float32Array } {
  let analyser: AnalyserNode | undefined;
  let samples: Float32Array | undefined;
  try {
    if (context) {
      analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      context.createMediaStreamSource(stream).connect(analyser);
      samples = new Float32Array(analyser.fftSize);
    }
  } catch {
    if (context) {
      void context.close().catch(() => {});
      context = undefined;
    }
    analyser = undefined;
  }
  return { context, analyser, samples };
}

// 波形の二乗平均平方根（音の大きさ）。
function rmsOf(samples: Float32Array): number {
  return Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length);
}

// 録音を /stt へ送り、文字起こしを返す。失敗は { status, shown } を投げる。
async function requestTranscript(blob: Blob, lang: string, signal: AbortSignal): Promise<string> {
  const response = await fetch(`${API_BASE}/stt?lang=${lang}`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": blob.type || "audio/webm" },
    body: blob,
    signal,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    const body: unknown = text ? safeJson(text) : undefined;
    const code =
      body && typeof body === "object" && typeof (body as { code?: unknown }).code === "string"
        ? (body as { code: string }).code
        : undefined;
    throw {
      status: response.status,
      shown: code ? errorText(code, detailMessage(response.status, body)) : undefined,
    };
  }
  const data = await response.json();
  if (typeof data.text !== "string" || !data.text.trim()) throw new Error("empty");
  return data.text.trim();
}

// マイクを開けなかったときの理由から、出す文の鍵を決める。
function micErrorKey(name: string | undefined): TKey {
  return name === "NotAllowedError" || name === "SecurityError"
    ? "voice.permission"
    : name === "NotFoundError"
      ? "voice.no_device"
      : "voice.failed";
}

// 状態の行（エラー、録音中の経過時間、文字起こし中など）。
function voiceStatusText({
  error,
  errorMessage,
  state,
  elapsed,
  t,
}: {
  error: TKey | null;
  errorMessage: string | null;
  state: "idle" | "requesting" | "recording" | "transcribing";
  elapsed: number;
  t: (key: TKey) => string;
}): string {
  return error
    ? t(error)
    : errorMessage
      ? errorMessage
      : state === "recording"
        ? `${t("voice.listening")} ${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, "0")}`
        : state === "transcribing"
          ? t("voice.transcribing")
          : state === "requesting"
            ? t("voice.requesting")
            : "";
}
