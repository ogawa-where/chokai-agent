import { useEffect, useState } from "react";
import { beatMs, INTAKE_BEAT_MS, PLAN_TEXT_MS, TEXT_REVEAL_MS, planRowMs, type RevealKind } from "./revealTiming";

/** ライブの応答だけに間を置く。保存された会話には request がない。 */
export function useReveal(request: { text: string; kind?: RevealKind; rowCount?: number } | null) {
  const [state, setState] = useState<{ request: typeof request; count: number; phase: "beat" | "text" | "done" }>({
    request: null,
    count: 0,
    phase: "done",
  });
  const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  useEffect(() => {
    if (!request || reduced) return;
    setState({ request, count: 0, phase: "beat" });
    let interval: ReturnType<typeof setInterval> | undefined;
    const beat = setTimeout(
      () => {
        let count = 0;
        const length = Array.from(request.text).length;
        setState({ request, count, phase: "text" });
        interval = setInterval(
          () => {
            count++;
            const visible =
              request.kind === "plan" ? Math.floor((length * count) / 30) : count * Math.max(1, Math.ceil(length / 30));
            const done = request.kind === "plan" ? count >= 30 : visible >= length;
            setState({ request, count: visible, phase: done ? "done" : "text" });
            if (done) clearInterval(interval);
          },
          (request.kind === "plan" ? PLAN_TEXT_MS : TEXT_REVEAL_MS) / 30,
        );
      },
      beatMs(request.kind ?? "intake", request.rowCount ?? 0),
    );
    return () => {
      clearTimeout(beat);
      clearInterval(interval);
    };
  }, [request, reduced]);
  if (!request || reduced) return { phase: "done" as const, text: request?.text ?? "", done: true };
  const current = state.request === request ? state : { count: 0, phase: "beat" as const };
  return {
    phase: current.phase,
    text: Array.from(request.text).slice(0, current.count).join(""),
    done: current.phase === "done",
  };
}

/** 木の横で1行ずつ進める。最初のプランでは running を1行分保ち、次へ進む。 */
export function useTraceBeat(request: object | null, count: number, active: boolean, kind: RevealKind = "intake") {
  const [tick, setTick] = useState({ request, step: 0 });
  useEffect(() => {
    if (!request || !active || !count) return;
    setTick({ request, step: 0 });
    let step = 0;
    const timer = setInterval(
      () => {
        step += kind === "plan" ? 2 : 1;
        setTick({ request, step });
      },
      kind === "plan" ? planRowMs(count) : INTAKE_BEAT_MS / (count * 2),
    );
    return () => clearInterval(timer);
  }, [request, count, active, kind]);
  return active ? (tick.request === request ? tick.step : 0) : count * 2;
}
