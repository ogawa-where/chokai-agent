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
import { useRef, useState } from "react";

import { AuthError } from "./auth";
import { DICTIONARY, t, type TKey } from "./i18n";
import type { LatLon, RouteLeg, RouteOrigin, RouteOriginMode, RoutePayload } from "./plan";
import { getCurrentPosition, getOrigins, postRoute } from "./route";

const tapHint = () => t("route.tap_hint");
const noGeoHint = () => t("route.no_geo_hint");
const failed = () => t("route.err.failed");

/** サーバのエラーの1行：error_code が辞書にあればその文、無ければ（知らない code も）サーバの文。 */
export function routeErrorText(r: Pick<RoutePayload, "error" | "error_code">): string | null {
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
): RouteSearch {
  const enabled = conversationId != null && snapshotId != null;
  const key = `${conversationId ?? ""}:${snapshotId ?? ""}`;
  const [raw, setRaw] = useState<RouteUi>({ ...INITIAL, forKey: key });
  const ui: RouteUi = raw.forKey === key ? raw : { ...INITIAL, forKey: key };
  const [origins, setOrigins] = useState<RouteOrigin[] | null>(null);
  const seq = useRef(0);
  const keyRef = useRef(key);
  keyRef.current = key;

  const update = (patch: Partial<RouteUi>) =>
    setRaw((cur) => ({ ...(cur.forKey === key ? cur : { ...INITIAL, forKey: key }), ...patch }));

  const run = (origin: LatLon, stationId: string | null, mode: RouteOriginMode) => {
    if (!enabled) return;
    const mine = ++seq.current;
    const forKey = key;
    update({ phase: "loading", hint: null, origin, stationId, error: null });
    postRoute(conversationId!, snapshotId!, origin, { mode, ref: stationId }).then(
      (r) => {
        if (mine !== seq.current || keyRef.current !== forKey) return;
        // サーバの文（「ルート検索は使えません」「このプランの道順は出せません」「一部の区間の…」）は
        // そのまま出す。通信の失敗だけ「経路を取得できませんでした」。
        const error = routeErrorText(r);
        const far = r.error_code === "origin_far";
        update({ phase: "done", legs: r.legs, origin: far ? null : (r.origin ?? origin), error });
      },
      (e: unknown) => {
        if (mine !== seq.current || keyRef.current !== forKey) return;
        if (e instanceof AuthError) onAuthError?.();
        update({ phase: "done", legs: [], error: failed() });
      },
    );
  };

  const startPicking = (hint = tapHint()) => {
    seq.current++;
    update({ phase: "picking", hint, error: null, stationId: null });
  };

  const fromHere = () => {
    const mine = ++seq.current;
    const forKey = key;
    update({ phase: "locating", hint: null, error: null, stationId: null });
    void getCurrentPosition().then((p) => {
      if (mine !== seq.current || keyRef.current !== forKey) return;
      if (p) run(p, null, "here");
      else startPicking(noGeoHint());
    });
  };

  const fromStation = () => {
    // 先頭（道の駅象潟）を選んだ状態で select を出すだけ。送るのは「この道の駅から出す」の後
    const go = (list: RouteOrigin[]) => {
      const first = list[0];
      if (first) update({ phase: "choosing", hint: null, error: null, stationId: first.id });
      else update({ phase: "done", error: failed() });
    };
    if (origins) {
      go(origins);
      return;
    }
    const mine = ++seq.current;
    const forKey = key;
    update({ phase: "loading", hint: null, error: null });
    getOrigins().then(
      (list) => {
        setOrigins(list);
        if (mine !== seq.current || keyRef.current !== forKey) return;
        go(list);
      },
      (e: unknown) => {
        if (mine !== seq.current || keyRef.current !== forKey) return;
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

  return {
    enabled,
    busy: ui.phase === "loading" || ui.phase === "locating",
    locating: ui.phase === "locating",
    picking: ui.phase === "picking",
    hint: ui.hint,
    origin: ui.origin,
    legs: ui.legs,
    error: ui.error,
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
