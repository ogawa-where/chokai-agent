// 思考中のブナ。状態は呼び出し側の事実を受け取り、読み上げは既存の文に任せる。
import { useEffect, useRef } from "react";
import { BeechScene, DEFAULT_BEECH_PALETTE } from "../lib/beech";
import type { BeechPalette, BeechStatus } from "../lib/beech";
export type { BeechStatus } from "../lib/beech";

export function BeechThinking({ status, size = "md", reducedMotion, className, palette = DEFAULT_BEECH_PALETTE }: {
  status: BeechStatus; size?: "md" | "sm"; reducedMotion?: boolean; className?: string; palette?: BeechPalette;
}): JSX.Element {
  const canvas = useRef<HTMLCanvasElement>(null);
  const restart = useRef<(() => void) | null>(null);
  const scene = useRef<BeechScene | null>(null);
  const currentStatus = useRef(status); currentStatus.current = status;
  const width = size === "sm" ? 128 : 160, height = size === "sm" ? 80 : 100;
  useEffect(() => {
    const element = canvas.current, ctx = element?.getContext("2d");
    if (!element || !ctx) return;
    const dpr = window.devicePixelRatio || 1;
    element.width = Math.round(width * dpr); element.height = Math.round(height * dpr);
    ctx.setTransform(element.width / width, 0, 0, element.height / height, 0, 0);
    const tree = new BeechScene(ctx, width, height, palette); scene.current = tree;
    tree.setStatus(currentStatus.current);
    const mq = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-reduced-motion: reduce)") : undefined;
    let frame: number | null = null, last: number | null = null, visible = true;
    const reduced = () => reducedMotion ?? mq?.matches ?? false;
    const stop = () => { if (frame !== null) cancelAnimationFrame(frame); frame = null; last = null; };
    const tick = (time: number) => {
      frame = null; tree.step(last === null ? 0 : Math.min(time - last, 40)); last = time; tree.draw();
      if (currentStatus.current !== "done" || tree.leafCount > 0) frame = requestAnimationFrame(tick);
    };
    const sync = () => {
      stop();
      if (reduced()) tree.drawStatic();
      else if (!document.hidden && visible) { tree.draw(); frame = requestAnimationFrame(tick); }
    };
    const observer = typeof IntersectionObserver === "function" ? new IntersectionObserver(entries => {
      visible = entries[0]?.isIntersecting ?? true; sync();
    }) : undefined;
    observer?.observe(element);
    // 状態変更では scene を作り直さず、停止済み done からも再開できる。
    let appliedStatus = currentStatus.current;
    const update = () => {
      if (appliedStatus === currentStatus.current) return;
      appliedStatus = currentStatus.current; tree.setStatus(appliedStatus); if (frame === null) sync();
    };
    restart.current = update;
    document.addEventListener("visibilitychange", sync); mq?.addEventListener?.("change", sync); sync();
    return () => {
      stop(); observer?.disconnect(); document.removeEventListener("visibilitychange", sync);
      mq?.removeEventListener?.("change", sync); scene.current = null; restart.current = null;
    };
  }, [width, height, palette, reducedMotion]);
  useEffect(() => { if (scene.current) { scene.current.setStatus(status); restart.current?.(); } }, [status]);
  return <canvas ref={canvas} aria-hidden="true" data-testid="beech-thinking" data-status={status}
    className={className} style={{ width, height, display: "block", overflow: "hidden", flexShrink: 0 }} />;
}
