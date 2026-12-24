// ルート検索（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §6.3）。
//
// - postRoute: POST /route {conversation_id, snapshot_id, origin, origin_mode, origin_ref}。点はサーバが
//   snapshot から取る。origin_mode（here|tap|station）と origin_ref（候補の id）は events に残すだけ。
// - getOrigins: GET /route/origins（地点の検索候補、英語名・読み・種類）。
// - getCurrentPosition: 現在地。使えない（非対応・HTTP・拒否・10秒で返事なし）ときは null で、
//   画面は「地図をタップして選ぶ」に切り替える（Review Focus 4）。
// 401 は AuthError、ほかの失敗（タイムアウトを含む）は ApiError（savedPlans.ts と同じ考え）。
import { request } from "./api";
import { AuthError, unavailableMessage } from "./auth";
import type {
  LatLon,
  RouteOrigin,
  RouteOriginMode,
  RoutePayload,
  RouteProfile,
} from "./plan";

/** 山道の弱い電波で「出しています…」のまま止まらないよう、超えたら通信断と同じ扱い。 */
const ROUTE_TIMEOUT_MS = 10_000;
/** 現在地の待ち時間の上限（§6.3）。 */
const GEO_TIMEOUT_MS = 10_000;

async function call<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
  return request<T>(method, path, body, {
    credentials: "include",
    timeoutMs: ROUTE_TIMEOUT_MS,
    unauthorized: () => { throw new AuthError(); },
    networkMessage: unavailableMessage,
    wrapBodyError: true,
    skip204: false,
  });
}

/** POST /route。origin を省くと snapshot の出発地・到着地を使う。出発地が無ければ体験の間だけ。 */
export function postRoute(
  conversationId: number,
  snapshotId: number,
  origin?: LatLon | null,
  how?: { mode: RouteOriginMode; ref?: string | null },
  profile: RouteProfile = "driving",
  trigger: "auto" | "user" = "user",
): Promise<RoutePayload> {
  // 設計書 2026-10-20 §4：手段と検索の契機を記録する。
  return call<RoutePayload>("POST", "/route", {
    profile,
    trigger,
    conversation_id: conversationId,
    snapshot_id: snapshotId,
    origin: origin ? { lat: origin.lat, lon: origin.lon } : null,
    origin_mode: how?.mode ?? null,
    origin_ref: how?.ref ?? null,
  });
}

let originsCache: Promise<RouteOrigin[]> | null = null;

/** GET /route/origins。サーバの並びのまま、検索用の名前と読みを取得する。
 *  条件の一覧・フォーム・経路の画面が同時に呼ぶので、結果は 1 回だけ取って共有する（失敗したら次は取り直す）。 */
export function getOrigins(): Promise<RouteOrigin[]> {
  if (!originsCache) {
    const pending = call<RouteOrigin[]>("GET", "/route/origins");
    originsCache = pending;
    pending.catch(() => { if (originsCache === pending) originsCache = null; });
  }
  return originsCache;
}

/** テスト用：共有した候補を捨てる。 */
export function resetOriginsCache(): void {
  originsCache = null;
}

/** 現在地。非対応・安全でない文脈（HTTP）・拒否・10秒で返事なし → null。 */
export function getCurrentPosition(): Promise<LatLon | null> {
  if (typeof window === "undefined" || !window.isSecureContext)
    return Promise.resolve(null);
  const geo = typeof navigator !== "undefined" ? navigator.geolocation : undefined;
  if (!geo) return Promise.resolve(null);
  return new Promise((resolve) => {
    let done = false;
    const finish = (v: LatLon | null) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      resolve(v);
    };
    // 許可の確認を出したまま答えない（ブラウザの timeout は許可の後から数える）ときの保険。
    const timer = setTimeout(() => finish(null), GEO_TIMEOUT_MS);
    try {
      geo.getCurrentPosition(
        (p) => finish({ lat: p.coords.latitude, lon: p.coords.longitude }),
        () => finish(null),
        { enableHighAccuracy: false, timeout: GEO_TIMEOUT_MS, maximumAge: 60_000 },
      );
    } catch {
      finish(null);
    }
  });
}

export type Place = { id: string; label: string; kind: string; category: string; municipality: string; lat: number; lon: number; name_en: string };
export type PlaceSearchResult = Place[] | { out_of_area: string };
export function searchPlaces(q: string): Promise<PlaceSearchResult> {
  return call<PlaceSearchResult>("GET", `/route/places?q=${encodeURIComponent(q)}&limit=10`);
}
