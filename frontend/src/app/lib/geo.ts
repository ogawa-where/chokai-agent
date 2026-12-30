// 現在地の取得（許可の確認は出さない）と、出発地の操作の組み立て
import type { LatLon, PlanAction } from "./plan";

let cached: { point: LatLon; at: number } | undefined;
export function locateOrigin(timeout = 10_000): Promise<LatLon | null> {
  if (typeof navigator === "undefined" || !navigator.geolocation) return Promise.resolve(null);
  return new Promise((resolve) => {
    let done = false;
    const finish = (point: LatLon | null) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      if (point) cached = { point, at: Date.now() };
      resolve(point);
    };
    const timer = setTimeout(() => finish(null), timeout);
    // 現在地は小数 2 桁（約 1km）に丸めて使う
    try {
      navigator.geolocation.getCurrentPosition(
        (p) =>
          finish({
            lat: Number(p.coords.latitude.toFixed(2)),
            lon: Number(p.coords.longitude.toFixed(2)),
          }),
        () => finish(null),
        { timeout, maximumAge: 300_000, enableHighAccuracy: false },
      );
    } catch {
      finish(null);
    }
  });
}
export async function originHereAction(): Promise<PlanAction> {
  const point = await locateOrigin();
  return point
    ? { kind: "set_condition", key: "origin", value: `here:${point.lat.toFixed(2)},${point.lon.toFixed(2)}` }
    : { kind: "chip", chip_id: "origin:here_unavailable" };
}
/** 許可の確認と現在地の取得は合わせて 3 秒まで。許可のダイアログは出さない */
export async function deviceHere(): Promise<{ here?: LatLon }> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      (async () => {
        if (typeof navigator === "undefined" || !navigator.permissions?.query) return {};
        const permission = await navigator.permissions.query({ name: "geolocation" });
        if (permission.state !== "granted") return {};
        const point = cached && Date.now() - cached.at < 300_000 ? cached.point : await locateOrigin(3_000);
        return point ? { here: point } : {};
      })(),
      new Promise<{ here?: LatLon }>((resolve) => {
        timer = setTimeout(() => resolve({}), 3_000);
      }),
    ]);
  } catch {
    return {};
  } finally {
    clearTimeout(timer);
  }
}
