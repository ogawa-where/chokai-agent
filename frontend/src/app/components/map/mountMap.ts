// 地図の本体を作り、片付ける（コンポーネントが 1 回だけ呼ぶ）。
import type { MutableRefObject, RefObject } from "react";
import type * as LeafletNS from "leaflet";
import { installMapAttribution } from "../../lib/mapAttribution";
import type { LatLon } from "../../lib/plan";
import { L } from "./leafletRuntime";
import type { Translate } from "./mapTypes";

const OSM_ATTRIBUTION =
  '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors';

export interface MountMapRefs {
  containerRef: RefObject<HTMLDivElement>;
  mapRef: MutableRefObject<LeafletNS.Map | null>;
  layerRef: MutableRefObject<LeafletNS.LayerGroup | null>;
  markersRef: MutableRefObject<Map<number, LeafletNS.Marker>>;
  basemapCleanupRef: MutableRefObject<(() => void) | null>;
  onMapReadyRef: MutableRefObject<((map: LeafletNS.Map) => () => void) | undefined>;
  tRef: MutableRefObject<Translate>;
  clearRef: MutableRefObject<(() => void) | undefined>;
  pickRef: MutableRefObject<((p: LatLon) => void) | null>;
  setZoomContainer: (el: HTMLElement | null) => void;
}

export function mountMap(refs: MountMapRefs): (() => void) | undefined {
  const { containerRef, mapRef, layerRef, markersRef, basemapCleanupRef, onMapReadyRef, tRef, clearRef, pickRef } =
    refs;
  const el = containerRef.current;
  if (!el) return;
  const map = L.map(el, {
    zoomControl: true,
    zoomSnap: 0.5,
    zoomDelta: 0.5,
    scrollWheelZoom: false,
    attributionControl: true,
  });
  map.attributionControl.setPrefix(false);
  // 地点の一部は OSM から取った座標なので、ODbL の出典も常に出す。
  map.attributionControl.addAttribution(OSM_ATTRIBUTION);
  const removeAttribution = installMapAttribution(map, () => tRef.current("map.show_attribution"));
  layerRef.current = L.layerGroup().addTo(map);
  mapRef.current = map;
  const removeOverlay = onMapReadyRef.current?.(map);
  refs.setZoomContainer(map.zoomControl?.getContainer() ?? null);
  // 出発点を選んでいる間だけ、タップした点を返す（「地図をタップして選ぶ」）。
  map.on("click", (e: LeafletNS.LeafletMouseEvent) => {
    // 地図の上の案内・ボタンの押下は、地図の押下（選択の解除・出発点の指定）として扱わない。
    const target = e?.originalEvent?.target as HTMLElement | null | undefined;
    if (target?.closest?.(".plan-map-overlay")) return;
    if (pickRef.current) pickRef.current({ lat: e.latlng.lat, lon: e.latlng.lng });
    else clearRef.current?.();
  });
  // 縮尺が変わったら区間ラベルを見直す（画面の上で小さくなった区間は閉じる）。

  // パネルの開閉・タブ切替で大きさが変わったら測り直す（灰色の欠けを防ぐ）。
  let observer: ResizeObserver | undefined;
  if (typeof ResizeObserver !== "undefined") {
    observer = new ResizeObserver(() => map.invalidateSize());
    observer.observe(el);
  }
  const markers = markersRef.current;
  return () => {
    observer?.disconnect();
    markers.clear();
    basemapCleanupRef.current?.();
    removeAttribution();
    removeOverlay?.();
    map.remove();
    mapRef.current = null;
    layerRef.current = null;
  };
}
