// ルート検索（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §6.3）。
//
// - postRoute: POST /route {conversation_id, snapshot_id, origin, origin_mode, origin_ref}。点はサーバが
//   snapshot から取る。origin_mode（here|tap|station）と origin_ref（候補の id）は events に残すだけ。
// - getOrigins: GET /route/origins（「道の駅から」の選択肢。先頭が既定＝道の駅象潟）。
// - getCurrentPosition: 現在地。使えない（非対応・HTTP・拒否・10秒で返事なし）ときは null で、
//   画面は「地図をタップして選ぶ」に切り替える（Review Focus 4）。
// 401 は AuthError、ほかの失敗（タイムアウトを含む）は ApiError（savedPlans.ts と同じ考え）。
import { ApiError, API_BASE, detailMessage, safeJson } from "./api";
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
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      method,
      credentials: "include",
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(ROUTE_TIMEOUT_MS),
    });
  } catch (cause) {
    throw new ApiError(0, cause, unavailableMessage());
  }
  if (resp.status === 401) throw new AuthError();
  let text: string;
  try {
    text = await resp.text();
  } catch (cause) {
    throw new ApiError(0, cause, unavailableMessage());
  }
  const payload: unknown = text ? safeJson(text) : undefined;
  if (!resp.ok)
    throw new ApiError(resp.status, payload, detailMessage(resp.status, payload));
  return payload as T;
}

/** POST /route。origin を省くと体験の間だけの道順。how は出発点の選び方（§6.3。events に残す）。 */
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

/** GET /route/origins。サーバの並びのまま（先頭が既定）。 */
export function getOrigins(): Promise<RouteOrigin[]> {
  return call<RouteOrigin[]>("GET", "/route/origins");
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
