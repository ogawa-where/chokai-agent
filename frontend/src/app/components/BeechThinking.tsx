// 思考中のブナ。状態は呼び出し側の事実を受け取り、読み上げは既存の文に任せる。
import { useEffect, useRef } from "react";
import { BEECH_DETAILS, BeechScene, DARK_BEECH_PALETTE, DEFAULT_BEECH_PALETTE } from "../lib/beech";
import type { BeechPalette, BeechStatus } from "../lib/beech";
export type { BeechStatus } from "../lib/beech";

export function BeechThinking({
  status,
  size = "xs",
  reducedMotion,
  className,
  palette,
}: {
  status: BeechStatus;
  size?: "xs" | "md";
  reducedMotion?: boolean;
  className?: string;
  palette?: BeechPalette;
}): JSX.Element {
  const canvas = useRef<HTMLCanvasElement>(null);
  const restart = useRef<(() => void) | null>(null);
  const currentStatus = useRef(status);
  currentStatus.current = status;
  const currentPalette = useRef(palette);
  currentPalette.current = palette;
  const repaint = useRef<(() => void) | null>(null);
  const width = size === "xs" ? 40 : 88,
    height = size === "xs" ? 32 : 72;
  useEffect(() => {
    const element = canvas.current,
      ctx = element?.getContext("2d");
    if (!element || !ctx) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    element.width = Math.round(width * dpr);
    element.height = Math.round(height * dpr);
    ctx.setTransform(element.width / width, 0, 0, element.height / height, 0, 0);
    const theme =
      typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : undefined;
    // 明示された配色を優先し、未指定なら OS のテーマに追従する。
    const resolvedPalette = () =>
      currentPalette.current ?? (theme?.matches ? DARK_BEECH_PALETTE : DEFAULT_BEECH_PALETTE);
    const tree = new BeechScene(ctx, width, height, resolvedPalette(), undefined, undefined, BEECH_DETAILS[size]);
    tree.setStatus(currentStatus.current);
    const mq =
      typeof window.matchMedia === "function" ? window.matchMedia("(prefers-reduced-motion: reduce)") : undefined;
    let frame: number | null = null,
      last: number | null = null,
      visible = true;
    const reduced = () => reducedMotion ?? mq?.matches ?? false;
    const stop = () => {
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      last = null;
    };
    const tick = (time: number) => {
      frame = null;
      tree.step(last === null ? 0 : Math.min(time - last, 40));
      last = time;
      tree.draw();
      if (currentStatus.current !== "done" || tree.leafCount > 0) frame = requestAnimationFrame(tick);
    };
    const sync = () => {
      stop();
      if (reduced()) tree.drawStatic();
      else if (!document.hidden && visible) {
        tree.draw();
        frame = requestAnimationFrame(tick);
      }
    };
    const observer =
      typeof IntersectionObserver === "function"
        ? new IntersectionObserver((entries) => {
            visible = entries[0]?.isIntersecting ?? true;
            sync();
          })
        : undefined;
    observer?.observe(element);
    // 状態変更では scene を作り直さず、停止済み done からも再開できる。
    let appliedStatus = currentStatus.current;
    const update = () => {
      if (appliedStatus === currentStatus.current) return;
      appliedStatus = currentStatus.current;
      tree.setStatus(appliedStatus);
      if (frame === null) sync();
    };
    restart.current = update;
    let appliedPalette = resolvedPalette();
    repaint.current = () => {
      const nextPalette = resolvedPalette();
      if (appliedPalette === nextPalette) return;
      appliedPalette = nextPalette;
      tree.setPalette(appliedPalette);
      if (reduced()) tree.drawStatic();
      else tree.draw();
    };
    const syncPalette = () => repaint.current?.();
    theme?.addEventListener?.("change", syncPalette);
    document.addEventListener("visibilitychange", sync);
    mq?.addEventListener?.("change", sync);
    sync();
    return () => {
      stop();
      theme?.removeEventListener?.("change", syncPalette);
      observer?.disconnect();
      document.removeEventListener("visibilitychange", sync);
      mq?.removeEventListener?.("change", sync);
      restart.current = null;
      repaint.current = null;
    };
  }, [width, height, size, reducedMotion]);
  useEffect(() => {
    restart.current?.();
  }, [status]);
  useEffect(() => {
    repaint.current?.();
  }, [palette]);
  return (
    <canvas
      ref={canvas}
      aria-hidden="true"
      data-testid="beech-thinking"
      data-status={status}
      className={className}
      style={{ width, height, display: "block", overflow: "hidden", flexShrink: 0 }}
    />
  );
}
