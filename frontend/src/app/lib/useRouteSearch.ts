// プランの snapshot から経路を自動で取得する hook
import { useEffect, useRef, useState } from "react";

import { AuthError } from "./auth";
import { DICTIONARY, t, type TKey } from "./i18n";
import type {
  Origin,
  LatLon,
  RouteLeg,
  RouteOriginMode,
  RoutePayload,
  RouteProfile,
} from "./plan";
import { postRoute } from "./route";

// パネルを閉じて開き直しても、同じ会話・snapshot・手段の自動要求を共有する。
const automaticRoutes = new Map<
  number,
  {
    snapshotId: number;
    entries: Map<RouteProfile, Promise<RoutePayload>>;
  }
>();

/** セッションと試験の間でキャッシュを初期化する。 */
export function clearAutomaticRouteCache() {
  automaticRoutes.clear();
}

const failed = () => t("route.err.failed");

/** サーバのエラーの1行：error_code が辞書にあればその文、無ければ（知らない code も）サーバの文。 */
export function routeErrorText(
  r: Pick<RoutePayload, "error" | "error_code">,
): string | null {
  const key = `route.err.${r.error_code ?? ""}`;
  if (r.error_code && key in DICTIONARY) return t(key as TKey);
  return r.error ?? null;
}

export interface RouteSearch {
  profile: RouteProfile;
  setProfile: (profile: RouteProfile) => void;
  autoRoute: RoutePayload | null;
  warnings: string[];
  enabled: boolean;
  busy: boolean;
  picking: boolean;
  origin: LatLon | null;
  legs: RouteLeg[];
  error: string | null;
  startPicking: () => void;
  pick: (point: LatLon) => void;
  cancelPicking: () => void;
  setPickHandler: (handler: ((point: LatLon) => void) | null) => void;
}

/** snapshot を正として自動取得する。地点の変更は /plan の更新後に反映する。 */
export function useRouteSearch(
  conversationId: number | null | undefined,
  snapshotId: number | null | undefined,
  onAuthError?: () => void,
  hasCar = true,
  planOrigin?: Origin | null,
): RouteSearch {
  const enabled = conversationId != null && snapshotId != null;
  const key = `${conversationId ?? ""}:${snapshotId ?? ""}`;
  const [selection, setSelection] = useState<{ key: string; profile: RouteProfile }>({
    key,
    profile: hasCar ? "driving" : "foot",
  });
  const profile = selection.key === key ? selection.profile : hasCar ? "driving" : "foot";
  const [result, setResult] = useState<{
    key: string;
    profile: RouteProfile;
    route: RoutePayload;
  } | null>(null);
  const [pickKey, setPickKey] = useState<string | null>(null);
  const handler = useRef<((point: LatLon) => void) | null>(null);
  const autoRoute =
    planOrigin !== null && result?.key === key && result.profile === profile ? result.route : null;
  useEffect(() => {
    if (!enabled || planOrigin === null) return;
    let active = true;
    let cached = automaticRoutes.get(conversationId);
    if (!cached || cached.snapshotId !== snapshotId) {
      cached = { snapshotId: snapshotId, entries: new Map() };
      automaticRoutes.set(conversationId, cached);
    }
    let pending = cached.entries.get(profile);
    if (!pending) {
      const how = planOrigin
        ? {
            mode: (planOrigin.kind === "station"
              ? "station"
              : planOrigin.kind === "here"
                ? "here"
                : planOrigin.ref
                  ? "search"
                  : "tap") as RouteOriginMode,
            ref: planOrigin.ref,
          }
        : undefined;
      // 座標は backend が snapshot の origin と destination から読む。
      pending = postRoute(conversationId, snapshotId, null, how, profile, "auto");
      cached.entries.set(profile, pending);
    }
    pending.then(
      (route) => {
        if ((route.error || route.error_code) && cached.entries.get(profile) === pending) cached.entries.delete(profile);
        if (active) setResult({ key, profile, route });
      },
      (e: unknown) => {
        if (cached.entries.get(profile) === pending) cached.entries.delete(profile);
        if (!active) return;
        if (e instanceof AuthError) onAuthError?.();
        setResult({ key, profile, route: { legs: [], origin: null, error: failed() } });
      },
    );
    return () => {
      active = false;
    };
    // snapshot が変わるまでは同じ条件の要求を共有する。
    // eslint-disable-next-line react-hooks/exhaustive-deps -- key が条件を代表する。onAuthError などを入れると、同じ条件の要求を取り直す
  }, [key, profile, enabled, planOrigin]);
  return {
    enabled,
    profile,
    setProfile: (next) => setSelection({ key, profile: next }),
    autoRoute,
    warnings: autoRoute?.warnings ?? [],
    busy: enabled && planOrigin !== null && !autoRoute,
    picking: pickKey === key,
    origin:
      autoRoute?.error_code === "origin_far"
        ? null
        : (autoRoute?.origin ?? planOrigin ?? null),
    legs: autoRoute?.legs ?? [],
    error: autoRoute ? routeErrorText(autoRoute) : null,
    startPicking: () => setPickKey(key),
    cancelPicking: () => {
      handler.current = null;
      setPickKey(null);
    },
    setPickHandler: (next) => {
      handler.current = next;
    },
    pick: (point) => {
      if (pickKey !== key) return;
      const next = handler.current;
      handler.current = null;
      setPickKey(null);
      next?.(point);
    },
  };
}
