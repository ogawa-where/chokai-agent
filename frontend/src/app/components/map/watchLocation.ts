// 現在地を見守り、青い点と精度の円を地図に描く。位置はこの地図の層だけに保ち、通信には渡さない。
import type { MutableRefObject } from "react";
import type * as LeafletNS from "leaflet";
import type { LatLon, RouteLeg } from "../../lib/plan";
import type { MapPoint } from "../../lib/pinGroups";
import { L } from "./leafletRuntime";
import { MAP_PAD_TOP_LEFT } from "./pinIcons";

export interface LocationRefs {
  mapRef: MutableRefObject<LeafletNS.Map | null>;
  manualLocateRef: MutableRefObject<boolean>;
  locationBoundsRef: MutableRefObject<{
    points: MapPoint[];
    origin: LatLon | null | undefined;
    destination: LatLon | null | undefined;
    legs: RouteLeg[] | undefined;
  }>;
  setLocationError: (error: boolean) => void;
  setLocating: (locating: boolean) => void;
}

export function watchLocation(locating: boolean, refs: LocationRefs): (() => void) | undefined {
  const { mapRef, manualLocateRef, locationBoundsRef, setLocationError, setLocating } = refs;
  const map = mapRef.current;
  if (!locating || !map) return;
  const geo = navigator.geolocation;
  const layer = L.layerGroup().addTo(map);
  let active = true;
  let first = true;
  let watch: number | undefined;
  const fail = () => {
    if (!active) return;
    setLocationError(manualLocateRef.current);
    setLocating(false);
  };
  try {
    if (!geo) fail();
    else
      watch = geo.watchPosition(
        ({ coords }) => {
          if (!active) return;
          const point = L.latLng(coords.latitude, coords.longitude);
          layer.clearLayers();
          L.circle(point, {
            radius: coords.accuracy,
            color: "#2563eb",
            weight: 1,
            fillColor: "#3b82f6",
            fillOpacity: 0.12,
            interactive: false,
          }).addTo(layer);
          L.circleMarker(point, {
            radius: 7,
            color: "#fff",
            weight: 3,
            fillColor: "#2563eb",
            fillOpacity: 1,
            interactive: false,
          }).addTo(layer);
          const animate = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
          if (first && manualLocateRef.current) {
            // 手で押したときは、見えていても必ず現在地へ寄せる（Google マップの現在地ボタンと同じ）。
            // 自動オン（現在地発着）は下の「プラン全体＋現在地」を優先する。
            const zoom = Number.isFinite(map.getZoom()) ? Math.max(map.getZoom(), 15) : 15;
            map.setView(point, zoom, { animate });
          } else if (first && (!Number.isFinite(map.getZoom()) || !map.getBounds().contains(point))) {
            const current = locationBoundsRef.current;
            const bounds = L.latLngBounds([
              point,
              ...[
                ...current.points,
                ...(current.origin ? [current.origin] : []),
                ...(current.destination ? [current.destination] : []),
              ].map((p) => L.latLng(p.lat, p.lon)),
            ]);
            for (const leg of current.legs ?? [])
              for (const [lon, lat] of leg.geometry.coordinates) bounds.extend([lat, lon]);
            map.fitBounds(bounds, {
              paddingTopLeft: MAP_PAD_TOP_LEFT,
              paddingBottomRight: [36, 36],
              maxZoom: 15,
              animate,
            });
          }
          first = false;
        },
        fail,
        { enableHighAccuracy: true, maximumAge: 10_000, timeout: 10_000 },
      );
  } catch {
    fail();
  }
  return () => {
    active = false;
    if (watch !== undefined) geo.clearWatch(watch);
    layer.remove();
  };
}
