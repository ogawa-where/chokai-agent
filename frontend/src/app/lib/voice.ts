import { useEffect, useRef, useState } from "react";
import { API_BASE } from "./api";
import { useLang, type TKey } from "./i18n";

export type SilenceState = { smoothed: number; heard: boolean; lastSpeech: number };
/** Sample every 100ms. Smooth brief noise while retaining a short speech onset. */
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
        : next.heard && elapsed - next.lastSpeech >= 2000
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
  const [state, setState] = useState<
    "idle" | "requesting" | "recording" | "transcribing"
  >("idle");
  const [elapsed, setElapsed] = useState(0);
  const [level, setLevel] = useState<number | null>(null);
  const [error, setError] = useState<TKey | null>(null);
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
  useEffect(() => {
    if (!error) return;
    const timer = setTimeout(() => setError(null), 6000);
    return () => clearTimeout(timer);
  }, [error]);

  async function tap() {
    if (disabledRef.current) return;
    setError(null);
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
      // Keep creation and resume inside the initiating user gesture (iOS Safari).
      try {
        const Audio =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext?: typeof AudioContext })
            .webkitAudioContext;
        if (Audio) {
          context = new Audio();
          void context.resume().catch(() => {});
        }
      } catch {
        if (context) void context.close().catch(() => {});
        context = undefined;
      }
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!valid()) {
        release();
        return;
      }
      const mimeType = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/ogg;codecs=opus",
        "audio/mp4",
      ].find((type) => MediaRecorder.isTypeSupported?.(type));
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
          const response = await fetch(`${API_BASE}/stt?lang=${lang}`, {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": blob.type || "audio/webm" },
            body: blob,
            signal: controller.signal,
          });
          if (!response.ok) throw { status: response.status };
          const data = await response.json();
          if (typeof data.text !== "string" || !data.text.trim())
            throw new Error("empty");
          if (valid()) onTextRef.current(data.text.trim());
        } catch (e) {
          if (valid()) {
            const status = (e as { status?: number }).status;
            setError(
              status === 429
                ? "voice.too_many"
                : status === 503
                  ? "voice.unavailable"
                  : "voice.failed",
            );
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
          const rms = Math.sqrt(
            samples.reduce((sum, value) => sum + value * value, 0) / samples.length,
          );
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
        const name = (e as { name?: string }).name;
        setError(
          name === "NotAllowedError" || name === "SecurityError"
            ? "voice.permission"
            : name === "NotFoundError"
              ? "voice.no_device"
              : "voice.failed",
        );
        setState("idle");
        session.current = null;
      }
    }
  }
  const status = error
    ? t(error)
    : state === "recording"
      ? `${t("voice.listening")} ${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, "0")}`
      : state === "transcribing"
        ? t("voice.transcribing")
        : state === "requesting"
          ? t("voice.requesting")
          : "";
  return { state, level, status, tap };
}
