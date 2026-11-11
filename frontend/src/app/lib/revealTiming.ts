/** 聞き取りの木と進みの行、続く文の表示時間（ミリ秒）。 */
export const INTAKE_BEAT_MS = 800;
export const TEXT_REVEAL_MS = 1200;
/** 最初のプランの進みの行。少ない行を水増しせず、多い行にも読む間を残す。 */
export const PLAN_BEAT_MS = 2400;
export const PLAN_ROW_MIN_MS = 350;
export const PLAN_ROW_MAX_MS = 700;
export const PLAN_TEXT_MS = 1200;
/** 要約カードの行のずらし、フェード、ずらしの上限。 */
export const PLAN_ROW_STAGGER_MS = 90;
export const PLAN_ROW_FADE_MS = 280;
export const PLAN_ROWS_MAX_MS = 900;
export type RevealKind = "plan" | "intake";

export function revealKind(previous: { status: string } | null, payload: { status: string }): RevealKind {
  return previous?.status !== "ok" && payload.status === "ok" ? "plan" : "intake";
}
export function planRowMs(count: number): number {
  return count > 0 ? Math.min(PLAN_ROW_MAX_MS, Math.max(PLAN_ROW_MIN_MS, PLAN_BEAT_MS / count)) : 0;
}
export function beatMs(kind: RevealKind, count: number): number {
  return kind === "plan" ? planRowMs(count) * count : INTAKE_BEAT_MS;
}
