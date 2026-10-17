// ルート検索の状態（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §6.3）。
//
// 出発点の選び方は3つ（現在地・地図のタップ・道の駅）。現在地が使えなければタップのモードへ
// 切り替えて案内を出す（Review Focus 4）。出発点が決まったら POST /route。取れなければ
// 「経路を取得できませんでした」（地図は直線のまま）。プラン（snapshot）が変わったら最初から。
import { useRef, useState } from "react";

import { AuthError } from "./auth";
import type { LatLon, RouteLeg, RouteOrigin } from "./plan";
import { getCurrentPosition, getOrigins, postRoute } from "./route";

export const TAP_HINT = "地図をタップして出発点を選んでください";
export const NO_GEO_HINT = "位置情報が使えないので、地図をタップして出発点を選んでください";
const FAILED = "経路を取得できませんでした";

type Phase = "idle" | "locating" | "picking" | "loading" | "done";

interface RouteUi {
  forKey: string;
  phase: Phase;
  hint: string | null;
  origin: LatLon | null;
  legs: RouteLeg[];
  /** 出す1行（取れなかった・一部だけ）。 */
  error: string | null;
  /** 「道の駅から」で選んでいる候補の id（select を出す）。 */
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
  chooseStation: (id: string) => void;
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

  const run = (origin: LatLon, stationId: string | null) => {
    if (!enabled) return;
    const mine = ++seq.current;
    const forKey = key;
    update({ phase: "loading", hint: null, origin, stationId, error: null });
    postRoute(conversationId!, snapshotId!, origin).then(
      (r) => {
        if (mine !== seq.current || keyRef.current !== forKey) return;
        // サーバの文（「ルート検索は使えません」「このプランの道順は出せません」「一部の区間の…」）は
        // そのまま出す。通信の失敗だけ「経路を取得できませんでした」。
        const error = r.error ?? null;
        update({ phase: "done", legs: r.legs, origin: r.origin ?? origin, error });
      },
      (e: unknown) => {
        if (mine !== seq.current || keyRef.current !== forKey) return;
        if (e instanceof AuthError) onAuthError?.();
        update({ phase: "done", legs: [], error: FAILED });
      },
    );
  };

  const startPicking = (hint = TAP_HINT) => {
    seq.current++;
    update({ phase: "picking", hint, error: null, stationId: null });
  };

  const fromHere = () => {
    const mine = ++seq.current;
    const forKey = key;
    update({ phase: "locating", hint: null, error: null, stationId: null });
    void getCurrentPosition().then((p) => {
      if (mine !== seq.current || keyRef.current !== forKey) return;
      if (p) run(p, null);
      else startPicking(NO_GEO_HINT);
    });
  };

  const fromStation = () => {
    const go = (list: RouteOrigin[]) => {
      const first = list[0];
      if (first) run({ lat: first.lat, lon: first.lon }, first.id);
      else update({ phase: "done", error: FAILED });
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
        update({ phase: "done", error: FAILED });
      },
    );
  };

  const chooseStation = (id: string) => {
    const o = origins?.find((x) => x.id === id);
    if (o) run({ lat: o.lat, lon: o.lon }, o.id);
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
      if (ui.phase === "picking") run(p, null);
    },
    fromStation,
    chooseStation,
  };
}
