// 番号の札（ピン）を描き直す・強調する・押された札へ視点を寄せる。
import type { MutableRefObject, RefObject } from "react";
import type * as LeafletNS from "leaflet";
import { SAME_PLACE_METERS, distanceMeters, groupPixelPoints, pinName, type MapPoint } from "../../lib/pinGroups";
import type { LatLon } from "../../lib/plan";
import type { TimelineLeg } from "../../lib/timeline";
import { L } from "./leafletRuntime";
import { MAP_PAD_TOP_LEFT, besideOriginOf, focusedPinNo, pinIcon, restorePinFocus } from "./pinIcons";

type Focus = { no: number; seq: number } | null | undefined;

export interface PinRefs {
  containerRef: RefObject<HTMLDivElement>;
  mapRef: MutableRefObject<LeafletNS.Map | null>;
  markersRef: MutableRefObject<Map<number, LeafletNS.Marker>>;
  pinNosRef: MutableRefObject<Map<LeafletNS.Marker, number[]>>;
  pendingFocusRef: MutableRefObject<number | null>;
  focusRef: MutableRefObject<Focus>;
  onSelectRef: MutableRefObject<((no: number) => void) | undefined>;
}

export interface PinInput {
  points: MapPoint[];
  origin: LatLon | null | undefined;
  selectedNo: number | null | undefined;
  selectedLeg: TimelineLeg | null | undefined;
}

// 縮尺の変更では番号の札だけを組み直し、経路と表示範囲は保つ。
export function drawPins(
  { points, origin, selectedNo, selectedLeg }: PinInput,
  refs: PinRefs,
): (() => void) | undefined {
  const { containerRef, mapRef, markersRef, pinNosRef, pendingFocusRef, focusRef, onSelectRef } = refs;
  const map = mapRef.current;
  if (!map || points.length === 0) return;
  const pins = L.layerGroup().addTo(map);
  // 後始末で使う要素・Map は、この effect の間は入れ替わらないのでここで控える
  const container = containerRef.current;
  const markers = markersRef.current;
  const pinNos = pinNosRef.current;
  const titleOf = (no: number) => points.find((p) => p.no === no)?.title ?? "";
  const redraw = () => {
    // 作り直すとフォーカスのある札が消えるので、番号を控えて同じ札へ戻す。
    const focusedNo = focusedPinNo(containerRef.current) ?? pendingFocusRef.current;
    pendingFocusRef.current = null;
    pins.clearLayers();
    markersRef.current.clear();
    pinNosRef.current.clear();
    for (const g of groupPixelPoints(points, (p) => map.latLngToContainerPoint([p.lat, p.lon]))) {
      const name = pinName(g);
      const marker = L.marker([g.lat, g.lon], {
        icon: pinIcon(
          g.nos,
          selectedNo,
          points.filter((p) => p.lunch).map((p) => p.no),
          focusRef.current?.seq,
          titleOf,
          besideOriginOf(origin, g),
        ),
        title: `${name}（${g.label}）`,
        alt: name,
        // まとめた札は、番号ごとに Tab で選べる（札自身が tabindex を持つ）。ピン本体は Tab の止まりにしない。
        keyboard: g.nos.length === 1,
        riseOnHover: true,
      });
      marker.on("click", (event) => {
        if (event?.originalEvent) L.DomEvent.stopPropagation(event.originalEvent);
        // 重なった札のうち押した札の番号を選ぶ（キーボードなど札以外からは先頭の番号）。
        const target = event?.originalEvent?.target as HTMLElement | null;
        const no = Number(target?.closest?.(".plan-pin-number")?.getAttribute("data-no"));
        onSelectRef.current?.(g.nos.includes(no) ? no : g.nos[0]!);
      });
      marker.addTo(pins);
      marker.getElement()?.setAttribute("aria-label", name);
      if (g.nos.length > 1) marker.getElement()?.setAttribute("role", "group");
      const active = selectedNo != null && g.nos.includes(selectedNo);
      marker.setZIndexOffset(active ? 1000 : 0);
      const endpoint = selectedLeg && g.nos.some((no) => no === selectedLeg.from_no || no === selectedLeg.to_no);
      marker.setOpacity((selectedNo != null && !active) || (selectedLeg && !endpoint) ? 0.55 : 1);
      // キーボードでもクリックと同じ番号を選ぶ。
      marker.getElement()?.addEventListener("keydown", (event) => {
        if (event.key !== " " && event.key !== "Enter") return;
        event.preventDefault();
        event.stopPropagation();
        if (!event.repeat) marker.fire("click", { originalEvent: event });
      });
      for (const no of g.nos) markersRef.current.set(no, marker);
      pinNosRef.current.set(marker, g.nos);
    }
    restorePinFocus(containerRef.current, focusedNo);
  };
  redraw();
  map.on("zoomend resize", redraw);
  return () => {
    map.off("zoomend resize", redraw);
    // 選択の変化などで作り直すときも、フォーカスのある札を次の描き直しに引き継ぐ。
    pendingFocusRef.current = focusedPinNo(container) ?? pendingFocusRef.current;
    pins.remove();
    markers.clear();
    pinNos.clear();
  };
}

export interface HighlightRefs {
  containerRef: RefObject<HTMLDivElement>;
  terminalMarkersRef: MutableRefObject<Map<number, LeafletNS.Marker>>;
  pinNosRef: MutableRefObject<Map<LeafletNS.Marker, number[]>>;
}

// 強調するピン。
export function highlightPins(
  latest: Omit<PinInput, "selectedNo"> & { activeNo: number | null | undefined },
  selectedNo: number | null | undefined,
  seq: number | undefined,
  { containerRef, terminalMarkersRef, pinNosRef }: HighlightRefs,
) {
  const { points, origin, selectedLeg, activeNo } = latest;
  for (const [no, marker] of terminalMarkersRef.current)
    marker.setOpacity?.(
      activeNo != null || (selectedLeg && selectedLeg.from_no !== no && selectedLeg.to_no !== no) ? 0.55 : 1,
    );
  const focusedNo = focusedPinNo(containerRef.current);
  for (const [marker, nos] of pinNosRef.current) {
    const active = selectedNo != null && nos.includes(selectedNo);
    marker.setIcon(
      pinIcon(
        nos,
        selectedNo,
        points.filter((p) => p.lunch).map((p) => p.no),
        seq,
        (no) => points.find((p) => p.no === no)?.title ?? "",
        besideOriginOf(
          origin,
          points.find((p) => p.no === nos[0]),
        ),
      ),
    );
    marker.setZIndexOffset(active ? 1000 : 0);
    const endpoint = selectedLeg && nos.some((no) => no === selectedLeg.from_no || no === selectedLeg.to_no);
    marker.setOpacity?.((selectedNo != null && !active) || (selectedLeg && !endpoint) ? 0.55 : 1);
  }
  restorePinFocus(containerRef.current, focusedNo);
}

export interface FocusRefs {
  mapRef: MutableRefObject<LeafletNS.Map | null>;
  markersRef: MutableRefObject<Map<number, LeafletNS.Marker>>;
  previousFocus: MutableRefObject<Focus>;
}

// カードを押したら、そのピンを中央へ。
export function focusPin(
  latest: {
    points: MapPoint[];
    origin: LatLon | null | undefined;
    destination: LatLon | null | undefined;
    selectedLeg: TimelineLeg | null | undefined;
  },
  focus: Focus,
  { mapRef, markersRef, previousFocus }: FocusRefs,
) {
  const { points, origin, destination, selectedLeg } = latest;
  const hadFocus = previousFocus.current;
  previousFocus.current = focus;
  if (!focus) {
    if (hadFocus && !selectedLeg && points.length > 0)
      mapRef.current?.fitBounds(
        L.latLngBounds(
          [...points, ...(origin ? [origin] : []), ...(destination ? [destination] : [])].map((p) =>
            L.latLng(p.lat, p.lon),
          ),
        ),
        {
          paddingTopLeft: MAP_PAD_TOP_LEFT,
          paddingBottomRight: [36, 36],
          maxZoom: points.length === 1 ? 14 : 15,
          animate: false,
        },
      );
    return;
  }
  const map = mapRef.current;
  const point = points.find((p) => p.no === focus.no);
  if (!map || !point) return;
  const animate = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  // flyTo は MapLibre の地の層と動きがずれて、途中の絵（大きく伸びた記号）が残った。setView の拡大で寄せる
  const samePlace = points.some((p) => p.no !== point.no && distanceMeters(p, point) < SAME_PLACE_METERS);
  let zoom = samePlace ? 16 : 15;
  if (!samePlace) {
    while (zoom < 17) {
      const group = groupPixelPoints(points, (p) => map.project([p.lat, p.lon], zoom)).find((g) =>
        g.nos.includes(point.no),
      );
      if (!group || group.nos.length === 1) break;
      zoom++;
    }
  }
  map.setView([point.lat, point.lon], zoom, { animate });
  // 同じ視点への押し直しでも、番号の強調と短い跳ねを再開する。
  const body = markersRef.current.get(point.no)?.getElement()?.querySelector<HTMLElement>(".plan-pin-body");
  if (body) {
    body.classList.remove("plan-pin-pulse-0", "plan-pin-pulse-1");
    void body.offsetWidth;
    body.classList.add(`plan-pin-pulse-${focus.seq % 2}`);
  }
}
