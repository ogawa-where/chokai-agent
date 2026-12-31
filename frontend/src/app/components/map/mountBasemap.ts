// 背景の地図（ベクター地図。使えないとき・失敗したときは国土地理院の淡色地図）を地図へ足し、外す関数を返す。
import type { MutableRefObject, RefObject } from "react";
import type * as LeafletNS from "leaflet";
import { loadVectorBasemap, webglAvailable, type ObstaclePoint, type VectorBasemap } from "../../lib/basemap";
import { t as translate, type Lang } from "../../lib/i18n";
import type { Translate } from "./mapTypes";
import { L } from "./leafletRuntime";

const GSI_PALE = "https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png";
const gsiAttribution = () =>
  `<a href="https://maps.gsi.go.jp/development/ichiran.html" target="_blank" rel="noopener noreferrer">${translate("map.gsi")}</a>`;

export interface MountBasemapRefs {
  containerRef: RefObject<HTMLDivElement>;
  basemapCleanupRef: MutableRefObject<(() => void) | null>;
  basemapRef: MutableRefObject<VectorBasemap | null>;
  obstaclesRef: MutableRefObject<ObstaclePoint[]>;
  tileLayerRef: MutableRefObject<LeafletNS.TileLayer | null>;
  setTilesFailed: (failed: boolean) => void;
}

export function mountBasemap(map: LeafletNS.Map, lang: Lang, t: Translate, refs: MountBasemapRefs): () => void {
  const { containerRef, basemapCleanupRef, basemapRef, obstaclesRef, tileLayerRef, setTilesFailed } = refs;
  containerRef.current
    ?.querySelector(".plan-map-attribution-toggle")
    ?.setAttribute("aria-label", t("map.show_attribution"));
  const estimate = containerRef.current?.querySelector(".plan-map-attribution-card .plan-map-travel-estimate");
  if (estimate) estimate.textContent = t("map.travel_estimate");
  const controller = new AbortController();
  let remove: (() => void) | undefined;
  let errorTimer: ReturnType<typeof setTimeout> | undefined;
  const fallback = () => {
    if (controller.signal.aborted) return;
    const tiles = L.tileLayer(GSI_PALE, {
      attribution: gsiAttribution(),
      minZoom: 5,
      maxZoom: 18,
      maxNativeZoom: 18,
    });
    // 代替の地図も読めないときだけ案内を出す。1枚でも読めたら出さない（短い待ちで判定）。
    tiles.on?.("tileerror", () => {
      if (errorTimer || controller.signal.aborted) return;
      errorTimer = setTimeout(() => {
        errorTimer = undefined;
        if (!controller.signal.aborted) setTilesFailed(true);
      }, 1500);
    });
    tiles.on?.("tileload", () => {
      clearTimeout(errorTimer);
      errorTimer = undefined;
      setTilesFailed(false);
    });
    const layer = tiles.addTo(map);
    tileLayerRef.current = tiles;
    remove = () => {
      clearTimeout(errorTimer);
      errorTimer = undefined;
      if (tileLayerRef.current === tiles) tileLayerRef.current = null;
      layer?.remove();
    };
  };
  if (webglAvailable()) {
    void loadVectorBasemap(map, lang, {
      signal: controller.signal,
      onFailure: fallback,
    }).then((result) => {
      if (controller.signal.aborted) {
        result?.remove();
        return;
      }
      if (result) {
        basemapRef.current = result;
        result.setObstacles?.(obstaclesRef.current);
        const base = result.remove;
        remove = () => {
          if (basemapRef.current === result) basemapRef.current = null;
          base();
        };
      } else fallback();
    });
  } else fallback();
  setTilesFailed(false);
  const cleanup = () => {
    if (controller.signal.aborted) return;
    controller.abort();
    remove?.();
  };
  basemapCleanupRef.current = cleanup;
  return cleanup;
}
