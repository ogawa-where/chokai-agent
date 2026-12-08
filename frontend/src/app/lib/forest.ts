// ホームの森（HomeForest）の木の数。端末の localStorage に残る。
export const KEY = "chokai.forest";
export const COUNT_MAX = 999;

export function readForest(): number {
  try {
    const v = Number(localStorage.getItem(KEY));
    return Number.isFinite(v) && v > 0 ? Math.min(v, COUNT_MAX) : 0;
  } catch {
    return 0;
  }
}
