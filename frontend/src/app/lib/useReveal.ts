import { useEffect, useState } from "react";

/** Only an explicit live response starts pacing; restored content has no request. */
export function useReveal(request: { text: string } | null) {
  const [state, setState] = useState<{ request: typeof request; count: number; phase: "beat" | "text" | "done" }>({ request: null, count: 0, phase: "done" });
  const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  useEffect(() => {
    if (!request || reduced) return;
    setState({ request, count: 0, phase: "beat" });
    let interval: ReturnType<typeof setInterval> | undefined;
    const beat = setTimeout(() => {
      let count = 0;
      const step = Math.max(1, Math.ceil(Array.from(request.text).length / 30));
      setState({ request, count, phase: "text" });
      interval = setInterval(() => {
        count += step;
        const done = count >= Array.from(request.text).length;
        setState({ request, count, phase: done ? "done" : "text" });
        if (done) clearInterval(interval);
      }, 40);
    }, 800);
    return () => { clearTimeout(beat); clearInterval(interval); };
  }, [request, reduced]);
  if (!request || reduced) return { phase: "done" as const, text: request?.text ?? "", done: true };
  const current = state.request === request ? state : { count: 0, phase: "beat" as const };
  return { phase: current.phase, text: Array.from(request.text).slice(0, current.count).join(""), done: current.phase === "done" };
}

/** Each row runs, finishes, then the next grows beside the tree within 800ms. */
export function useTraceBeat(request: object | null, count: number, active: boolean) {
  const [tick, setTick] = useState({ request, step: 0 });
  useEffect(() => {
    if (!request || !active || !count) return;
    setTick({ request, step: 0 });
    let step = 0;
    const timer = setInterval(() => setTick({ request, step: ++step }), 800 / (count * 2));
    return () => clearInterval(timer);
  }, [request, count, active]);
  return active ? (tick.request === request ? tick.step : 0) : count * 2;
}
