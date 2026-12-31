// 地図の経路の線・出発と帰りの札を描き直し、表示範囲を合わせる（点が変わったときだけ呼ぶ）。
import type { MutableRefObject } from "react";
import type * as LeafletNS from "leaflet";
import { distanceMeters, type MapPoint } from "../../lib/pinGroups";
import type { LatLon, RouteLeg } from "../../lib/plan";
import type { TimelineLeg } from "../../lib/timeline";
import { L } from "./leafletRuntime";
import type { Translate } from "./mapTypes";
import { BESIDE_ORIGIN_METERS, MAP_PAD_TOP_LEFT, originIcon, routeStyle } from "./pinIcons";

export interface PlanLayerRefs {
  mapRef: MutableRefObject<LeafletNS.Map | null>;
  layerRef: MutableRefObject<LeafletNS.LayerGroup | null>;
  markersRef: MutableRefObject<Map<number, LeafletNS.Marker>>;
  terminalMarkersRef: MutableRefObject<Map<number, LeafletNS.Marker>>;
  pinNosRef: MutableRefObject<Map<LeafletNS.Marker, number[]>>;
  wholeBoundsRef: MutableRefObject<LeafletNS.LatLngBounds | null>;
  setOriginOutside: (outside: boolean) => void;
}

export interface PlanLayerInput {
  points: MapPoint[];
  legs: RouteLeg[] | undefined;
  showRoute: boolean;
  selectedLeg: TimelineLeg | null | undefined;
  planLegs: TimelineLeg[];
  origin: LatLon | null | undefined;
  destination: LatLon | null | undefined;
  activeNo: number | null | undefined;
  t: Translate;
}

type Stop = { no: number; lat: number; lon: number };

// 道なりの区間を線で描き、選んだ区間にだけ分数と距離の札を付ける。線の座標は表示範囲へ足す。
function drawRoadLegs(
  layer: LeafletNS.LayerGroup,
  routeLegs: RouteLeg[],
  { selectedLeg, planLegs, t }: Pick<PlanLayerInput, "selectedLeg" | "planLegs" | "t">,
  planBounds: LeafletNS.LatLng[],
  allBounds: LeafletNS.LatLng[],
) {
  for (const leg of routeLegs) {
    const line = leg.geometry.coordinates.map(([lon, lat]) => [lat, lon] as [number, number]);
    const chosen = selectedLeg?.from_no === leg.from_no && selectedLeg?.to_no === leg.to_no;
    const pl = L.polyline(line, {
      ...routeStyle(),
      opacity: selectedLeg && !chosen ? 0.25 : 0.85,
    });
    if (chosen) {
      const km = leg.distance_m / 1000;
      const scheduled =
        leg.profile !== "foot" ? planLegs.find((p) => p.from_no === leg.from_no && p.to_no === leg.to_no) : undefined;
      const minutes = scheduled?.minutes ?? Math.ceil(leg.duration_s / 60 / 5) * 5;
      pl.bindTooltip(
        `${t(leg.profile === "foot" ? "route.leg_label_walk" : "route.leg_label", { min: minutes })}・${km >= 10 ? Math.round(km) : km.toFixed(1)}km`,
        { permanent: true, direction: "center", className: "route-label" },
      );
    }
    pl.addTo(layer);
    for (const [lat, lon] of line) {
      const point = L.latLng(lat, lon);
      allBounds.push(point);
      if (leg.from_no !== 0) planBounds.push(point);
    }
  }
}

// 出発の札と帰りの札。
function addTerminalMarkers(
  layer: LeafletNS.LayerGroup,
  terminalMarkersRef: PlanLayerRefs["terminalMarkersRef"],
  { points, origin, destination, selectedLeg, activeNo, t }: PlanLayerInput,
  allBounds: LeafletNS.LatLng[],
) {
  if (origin) {
    const marker = L.marker([origin.lat, origin.lon], {
      icon: originIcon(points.some((p) => distanceMeters(p, origin) <= BESIDE_ORIGIN_METERS)),
      title: t("route.start"),
      alt: t("route.start"),
      keyboard: false,
      zIndexOffset: 500,
      opacity: activeNo != null || (selectedLeg && selectedLeg.from_no !== 0 && selectedLeg.to_no !== 0) ? 0.55 : 1,
    }).addTo(layer);
    terminalMarkersRef.current.set(0, marker);
    allBounds.push(L.latLng(origin.lat, origin.lon));
  }
  if (destination && (!origin || destination.lat !== origin.lat || destination.lon !== origin.lon)) {
    const marker = L.marker([destination.lat, destination.lon], {
      icon: L.divIcon({
        className: "plan-pin plan-pin-origin",
        html: `<span>${t("timeline.return")}</span>`,
        iconSize: [48, 28],
        iconAnchor: [24, 34],
      }),
      title: t("timeline.return"),
      keyboard: false,
      opacity: activeNo != null || (selectedLeg && selectedLeg.to_no !== 100) ? 0.55 : 1,
    }).addTo(layer);
    terminalMarkersRef.current.set(100, marker);
    allBounds.push(L.latLng(destination.lat, destination.lon));
  }
}

// 取れない区間だけ点線で補い、順路を途切れさせない。
function drawDashedLegs(
  layer: LeafletNS.LayerGroup,
  stops: Stop[],
  routeLegs: RouteLeg[],
  { showRoute, selectedLeg, t }: Pick<PlanLayerInput, "showRoute" | "selectedLeg" | "t">,
) {
  if (showRoute && !selectedLeg && routeLegs.length === 0 && stops.length > 1)
    L.polyline(
      stops.map((p) => L.latLng(p.lat, p.lon)),
      { ...routeStyle(), weight: 2, dashArray: "6 6" },
    ).addTo(layer);
  for (let i = 1; showRoute && i < stops.length; i++) {
    if (!selectedLeg && routeLegs.length === 0) break;
    const a = stops[i - 1]!,
      b = stops[i]!;
    if (routeLegs.some((l) => l.from_no === a.no && l.to_no === b.no)) continue;
    const chosen = selectedLeg?.from_no === a.no && selectedLeg.to_no === b.no;
    const line = L.polyline([L.latLng(a.lat, a.lon), L.latLng(b.lat, b.lon)], {
      ...routeStyle(),
      weight: chosen ? 5 : 2,
      dashArray: "6 6",
      opacity: selectedLeg && !chosen ? 0.25 : 0.85,
    });
    if (chosen)
      line.bindTooltip(t("timeline.estimate", { label: selectedLeg.label }), {
        permanent: true,
        direction: "center",
        className: "route-label",
      });
    line.addTo(layer);
  }
}

// 行程全体（遠い出発点は外して）へ表示範囲を合わせる。
function fitWholePlan(
  map: LeafletNS.Map,
  allBounds: LeafletNS.LatLng[],
  planBounds: LeafletNS.LatLng[],
  origin: LatLon | null | undefined,
  { wholeBoundsRef, setOriginOutside }: Pick<PlanLayerRefs, "wholeBoundsRef" | "setOriginOutside">,
) {
  // ボタンの下の行（出発点の選択・「道順を出しています…」）の出し入れで地図の高さが変わった直後でも
  // 正しく収まるよう、Leaflet が覚えている大きさを測り直してから合わせる。
  map.invalidateSize();
  if (allBounds.length === 1) map.setView(allBounds[0]!, 14);
  else {
    // 遠い出発点で広域（縮尺 10 未満）になるなら、行程のピンが読める範囲だけに合わせる。
    // fitBounds は動きつきで次のフレームに反映されるので、合わせたあとの getZoom は当てにならない
    // → 合わせる前に getBoundsZoom で縮尺を求めて決める。
    const all = L.latLngBounds(allBounds);
    const wide = map.getBoundsZoom(all, false, [36, 36] as unknown as L.Point) < 10; // Leaflet は配列も Point に読む
    wholeBoundsRef.current = wide ? all : null;
    setOriginOutside(wide && !!origin);
    map.fitBounds(wide ? L.latLngBounds(planBounds) : all, {
      paddingTopLeft: MAP_PAD_TOP_LEFT,
      paddingBottomRight: [36, 36],
      maxZoom: 15,
      animate: false,
    });
  }
}

// 選んだ区間があれば、その区間へ表示範囲を寄せる。
function fitSelectedLeg(map: LeafletNS.Map, stops: Stop[], routeLegs: RouteLeg[], selectedLeg: TimelineLeg) {
  const leg = routeLegs.find((l) => l.from_no === selectedLeg.from_no && l.to_no === selectedLeg.to_no);
  const ends = stops.filter((p) => p.no === selectedLeg.from_no || p.no === selectedLeg.to_no);
  const coords = leg
    ? leg.geometry.coordinates.map(([lon, lat]) => L.latLng(lat, lon))
    : ends.map((p) => L.latLng(p.lat, p.lon));
  if (coords.length > 1)
    map.fitBounds(L.latLngBounds(coords), {
      paddingTopLeft: MAP_PAD_TOP_LEFT,
      paddingBottomRight: [36, 36],
      maxZoom: 15,
      animate: !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
    });
}

export function drawPlanLayers(input: PlanLayerInput, refs: PlanLayerRefs) {
  const { mapRef, layerRef, markersRef, terminalMarkersRef, pinNosRef, wholeBoundsRef, setOriginOutside } = refs;
  const { points, legs, showRoute, selectedLeg, origin, destination } = input;
  const map = mapRef.current;
  const layer = layerRef.current;
  if (!map || !layer) return;
  layer.clearLayers();
  markersRef.current.clear();
  terminalMarkersRef.current.clear();
  pinNosRef.current.clear();
  wholeBoundsRef.current = null;
  setOriginOutside(false);
  if (points.length === 0) {
    map.setView([39.099, 140.049], 10); // 鳥海山の山頂付近
    return;
  }
  const ordered = points;
  const latlngs = ordered.map((p) => L.latLng(p.lat, p.lon));
  const routeLegs = showRoute ? (legs ?? []) : [];
  // 行程と、出発点・出発区間も含めた範囲を分ける。
  const planBounds = [...latlngs];
  const allBounds = [...latlngs];
  drawRoadLegs(layer, routeLegs, input, planBounds, allBounds);
  addTerminalMarkers(layer, terminalMarkersRef, input, allBounds);
  const stops = [
    ...(origin ? [{ no: 0, ...origin }] : []),
    ...ordered,
    ...(destination ? [{ no: 100, ...destination }] : []),
  ];
  drawDashedLegs(layer, stops, routeLegs, input);
  fitWholePlan(map, allBounds, planBounds, origin, refs);
  if (showRoute && selectedLeg) fitSelectedLeg(map, stops, routeLegs, selectedLeg);
}
