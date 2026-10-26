// ルート検索の状態（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §6.3）。
//
// 出発点の選び方は3つ（現在地・地図のタップ・道の駅）。現在地が使えなければタップのモードへ
// 切り替えて案内を出す（Review Focus 4）。出発点が決まったら POST /route（選び方 origin_mode と
// 候補の id を添える。events に残す）。「道の駅から」は候補を選んで「この道の駅から出す」で確かめて
// から送る（開いただけで先頭を送らない）。取れなければサーバの1行（通信の失敗は
// 「経路を取得できませんでした」）で地図は直線のまま。プラン（snapshot）が変わったら最初から。
// 英語（計画6 Task 5）: 案内・エラーは今の言語の辞書で作る。サーバのエラーは error_code があれば
// 辞書の route.err.<code>、無ければ（辞書に無い code も）サーバの文のまま。origin_far（出発点が道路から遠い）は出発のピンを
// 消す（退けた点から線が出ているように見せない）。
import { useEffect, useRef, useState } from "react";

import { AuthError } from "./auth";
import { DICTIONARY, t, type TKey } from "./i18n";
import type {
  Origin,
  LatLon,
  RouteLeg,
  RouteOrigin,
  RouteOriginMode,
  RoutePayload,
  RouteProfile,
} from "./plan";
import { getCurrentPosition, getOrigins, postRoute } from "./route";

// Automatic (origin-null) requests survive panel unmounts. Keep only the latest
// requested snapshot per conversation; user-origin requests stay local to the hook.
const automaticRoutes = new Map<number, {
  snapshotId: number;
  entries: Map<RouteProfile, Promise<RoutePayload>>;
}>();

/** Reset module state between independent sessions/tests. */
export function clearAutomaticRouteCache() {
  automaticRoutes.clear();
}

const tapHint = () => t("route.tap_hint");
const noGeoHint = () => t("route.no_geo_hint");
const failed = () => t("route.err.failed");

/** サーバのエラーの1行：error_code が辞書にあればその文、無ければ（知らない code も）サーバの文。 */
export function routeErrorText(
  r: Pick<RoutePayload, "error" | "error_code">,
): string | null {
  const key = `route.err.${r.error_code ?? ""}`;
  if (r.error_code && key in DICTIONARY) return t(key as TKey);
  return r.error ?? null;
}

type Phase = "idle" | "locating" | "picking" | "choosing" | "loading" | "done";

interface RouteUi {
  forKey: string;
  phase: Phase;
  hint: string | null;
  origin: LatLon | null;
  legs: RouteLeg[];
  /** 出す1行（取れなかった・一部だけ）。 */
  error: string | null;
  /** 「道の駅から」で選んでいる候補の id（select と「この道の駅から出す」を出す）。 */
  stationId: string | null;
}

const INITIAL: Omit<RouteUi, "forKey"> = {
  phase: "idle",
  hint: null,
  origin: null,
  legs: [],
  error: null,
  stationId: null,
};

export interface RouteSearch {
  profile: RouteProfile;
  setProfile: (profile: RouteProfile) => void;
  autoRoute: RoutePayload | null;
  warnings: string[];
  enabled: boolean;
  busy: boolean;
  locating: boolean;
  picking: boolean;
  hint: string | null;
  origin: LatLon | null;
  legs: RouteLeg[];
  error: string | null;
  origins: RouteOrigin[] | null;
  stationId: string | null;
  fromHere: () => void;
  startPicking: () => void;
  pick: (p: LatLon) => void;
  fromStation: () => void;
  /** select で候補を選ぶだけ（送らない）。 */
  chooseStation: (id: string) => void;
  /** 「この道の駅から出す」：選んでいる候補から道順を出す。 */
  confirmStation: () => void;
}

/** 道順の状態。プラン（snapshot）が変わったら最初からにする（古い線を新しいプランに重ねない）。 */
export function useRouteSearch(
  conversationId: number | null | undefined,
  snapshotId: number | null | undefined,
  onAuthError?: () => void,
  hasCar = true,
  planOrigin?: Origin | null,
): RouteSearch {
  const enabled = conversationId != null && snapshotId != null;
  const key = `${conversationId ?? ""}:${snapshotId ?? ""}`;
  const [raw, setRaw] = useState<RouteUi>({ ...INITIAL, forKey: key });
  const ui: RouteUi = raw.forKey === key ? raw : { ...INITIAL, forKey: key };
  // 設計書 2026-10-20 §5：snapshot ごと、手段・出発点ごとに結果と進行中の要求を共有する。
  const [selection, setSelection] = useState({
    key,
    profile: hasCar ? ("driving" as RouteProfile) : ("foot" as RouteProfile),
  });
  const profile = selection.key === key ? selection.profile : hasCar ? "driving" : "foot";
  const cache = useRef({ key, entries: new Map<string, Promise<RoutePayload>>() });
  if (cache.current.key !== key) cache.current = { key, entries: new Map() };
  const [automatic, setAutomatic] = useState<{
    key: string;
    profile: RouteProfile;
    route: RoutePayload;
  } | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const selectedOrigin = useRef<{
    key: string;
    origin: LatLon;
    stationId: string | null;
    mode: RouteOriginMode;
  } | null>(null);
  const request = (
    origin: LatLon | null,
    how: { mode: RouteOriginMode; ref: string | null } | undefined,
    mode: RouteProfile,
    trigger: "auto" | "user" = "user",
  ) => {
    const cacheKey = JSON.stringify([mode, origin]);
    const entries = cache.current.entries;
    if (origin === null) {
      let automaticCache = automaticRoutes.get(conversationId!);
      if (!automaticCache || automaticCache.snapshotId !== snapshotId) {
        automaticCache = { snapshotId: snapshotId!, entries: new Map() };
        automaticRoutes.set(conversationId!, automaticCache);
      }
      let pending = automaticCache.entries.get(mode);
      if (!pending) {
        pending = postRoute(conversationId!, snapshotId!, null, how, mode, "auto");
        automaticCache.entries.set(mode, pending);
      }
      return pending;
    }
    let pending = entries.get(cacheKey);
    if (!pending) {
      pending = postRoute(
        conversationId!,
        snapshotId!,
        origin,
        how,
        mode,
        trigger,
      );
      cache.current.entries.set(cacheKey, pending);
    }
    return pending;
  };
  const autoRoute =
    automatic?.key === key && automatic.profile === profile ? automatic.route : null;
  const [origins, setOrigins] = useState<RouteOrigin[] | null>(null);
  const seq = useRef(0);
  const pendingOrigin = useRef<number | null>(null);
  const profileRef = useRef(profile);
  profileRef.current = profile;
  const keyRef = useRef(key);
  keyRef.current = key;

  const update = (patch: Partial<RouteUi>) =>
    setRaw((cur) => ({
      ...(cur.forKey === key ? cur : { ...INITIAL, forKey: key }),
      ...patch,
    }));

  const run = (
    origin: LatLon,
    stationId: string | null,
    mode: RouteOriginMode,
    transport = profile,
    trigger: "auto" | "user" = "user",
  ) => {
    selectedOrigin.current = { key, origin, stationId, mode };
    if (!enabled) return;
    const mine = ++seq.current;
    const forKey = key;
    setWarnings([]);
    update({ phase: "loading", hint: null, origin, stationId, error: null, legs: [] });
    request(origin, { mode, ref: stationId }, transport, trigger).then(
      (r) => {
        if (mine !== seq.current || keyRef.current !== forKey) return;
        // サーバの文（「ルート検索は使えません」「このプランの道順は出せません」「一部の区間の…」）は
        // そのまま出す。通信の失敗だけ「経路を取得できませんでした」。
        setWarnings(r.warnings ?? []);
        const error = routeErrorText(r);
        const far = r.error_code === "origin_far";
        update({
          phase: "done",
          legs: r.legs,
          origin: far ? null : (r.origin ?? origin),
          error,
        });
      },
      (e: unknown) => {
        if (mine !== seq.current || keyRef.current !== forKey) return;
        if (e instanceof AuthError) onAuthError?.();
        update({ phase: "done", legs: [], error: failed() });
      },
    );
  };

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    // 設計書 2026-10-20 §5：地図を待たせず、自動の線を後から重ねる。
    if (selectedOrigin.current?.key === key) return;
    if (planOrigin) {
      run(planOrigin, planOrigin.ref, planOrigin.kind === "station" ? "station" : planOrigin.kind === "here" ? "here" : "tap", profile, "auto");
      return;
    }
    request(null, undefined, profile).then(
      (route) => {
        if (active) setAutomatic({ key, profile, route });
      },
      (e: unknown) => {
        if (!active) return;
        if (e instanceof AuthError) onAuthError?.();
        setAutomatic({
          key,
          profile,
          route: { legs: [], origin: null, error: failed() },
        });
      },
    );
    return () => {
      active = false;
    };
    // request は現在の snapshot のキャッシュを参照する。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, profile, enabled]);

  const setProfile = (next: RouteProfile) => {
    if (next === profile) return;
    profileRef.current = next;
    setSelection({ key, profile: next });
    // 設計書 2026-10-20 §5：出発点の取得は続け、解決時の手段で検索する。
    if (pendingOrigin.current === seq.current) return;
    seq.current++;
    const chosen = selectedOrigin.current;
    if (chosen?.key === key) run(chosen.origin, chosen.stationId, chosen.mode, next);
  };

  const startPicking = (hint = tapHint()) => {
    seq.current++;
    update({ phase: "picking", hint, error: null, stationId: null });
  };

  const fromHere = () => {
    const mine = ++seq.current;
    const forKey = key;
    pendingOrigin.current = mine;
    update({ phase: "locating", hint: null, error: null, stationId: null });
    void getCurrentPosition().then((p) => {
      if (mine !== seq.current || keyRef.current !== forKey) return;
      pendingOrigin.current = null;
      if (p) run(p, null, "here", profileRef.current);
      else startPicking(noGeoHint());
    });
  };

  const fromStation = () => {
    // 先頭（道の駅象潟）を選んだ状態で select を出すだけ。送るのは「この道の駅から出す」の後
    const go = (list: RouteOrigin[]) => {
      const first = list[0];
      if (first)
        update({ phase: "choosing", hint: null, error: null, stationId: first.id });
      else update({ phase: "done", error: failed() });
    };
    if (origins) {
      go(origins);
      return;
    }
    const mine = ++seq.current;
    const forKey = key;
    pendingOrigin.current = mine;
    update({ phase: "loading", hint: null, error: null });
    getOrigins().then(
      (list) => {
        setOrigins(list);
        if (mine !== seq.current || keyRef.current !== forKey) return;
        pendingOrigin.current = null;
        go(list);
      },
      (e: unknown) => {
        if (mine !== seq.current || keyRef.current !== forKey) return;
        pendingOrigin.current = null;
        if (e instanceof AuthError) onAuthError?.();
        update({ phase: "done", error: failed() });
      },
    );
  };

  const chooseStation = (id: string) => {
    if (origins?.some((x) => x.id === id)) {
      seq.current++; // 出している最中の結果は捨てる（選び直した候補と線を食い違わせない）
      update({ phase: "choosing", stationId: id, error: null });
    }
  };

  const confirmStation = () => {
    const o = origins?.find((x) => x.id === ui.stationId);
    if (o) run({ lat: o.lat, lon: o.lon }, o.id, "station");
  };

  const hasOrigin = selectedOrigin.current?.key === key;
  return {
    profile,
    setProfile,
    autoRoute,
    warnings: hasOrigin ? warnings : (autoRoute?.warnings ?? []),
    enabled,
    busy: ui.phase === "loading" || ui.phase === "locating",
    locating: ui.phase === "locating",
    picking: ui.phase === "picking",
    hint: ui.hint,
    origin: ui.origin,
    legs: hasOrigin ? ui.legs : (autoRoute?.legs ?? []),
    error: ui.error ?? (hasOrigin ? null : autoRoute ? routeErrorText(autoRoute) : null),
    origins,
    stationId: ui.stationId,
    fromHere,
    startPicking: () => startPicking(),
    pick: (p) => {
      if (ui.phase === "picking") run(p, null, "tap");
    },
    fromStation,
    chooseStation,
    confirmStation,
  };
}
