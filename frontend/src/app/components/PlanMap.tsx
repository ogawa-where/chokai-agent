// プランの地図（18編 §4.3・21編 §8.4 段階1）。
//
// Leaflet 1.9.4 を useEffect で直接使う薄い部品（react-leaflet 5 は React 19 が必要）。
// PlanPanel から React.lazy で読み込み、会話だけの利用者には Leaflet を読ませない。
// 背景は OpenFreeMap（失敗時は国土地理院の淡色地図）。番号つきピン（カードの番号と同じ）を置き、順に直線で
// 結ぶ（移動の経路ではない＝線は目安）。出典は右下に表示し、情報ボタンで開閉する。
//
// 選んだ区間だけに分数・距離の札を出す。取得できない区間は点線と目安で補う。
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { LocateFixed, LocateOff } from "lucide-react";
import * as LeafletNS from "leaflet";
import "leaflet/dist/leaflet.css";

import { installMapAttribution } from "../lib/mapAttribution";
import { loadVectorBasemap, webglAvailable, type ObstaclePoint, type VectorBasemap } from "../lib/basemap";
import { t, useLang } from "../lib/i18n";
import type { TimelineLeg } from "../lib/timeline";
import type { LatLon, RouteLeg } from "../lib/plan";

// leaflet は UMD（CJS）。バンドラによって名前空間の下に default が付くので両方を受ける。
const L: typeof LeafletNS =
  (LeafletNS as unknown as { default?: typeof LeafletNS }).default ?? LeafletNS;

export interface MapPoint {
  lunch?: boolean;
  no: number;
  lat: number;
  lon: number;
  title: string;
  label: string;
}

interface PlanMapProps {
  onMapReady?: (map: LeafletNS.Map) => (() => void);
  autoLocate?: boolean;
  showRoute?: boolean;
  selectedLeg?: TimelineLeg | null;
  /** Schedule minutes shared with the itinerary, matched by endpoint numbers. */
  planLegs?: TimelineLeg[];
  destination?: LatLon | null;
  onClear?: () => void;
  points: MapPoint[];
  /** 中央に寄せるピンの番号（カードを押したとき）。seq は同じ番号の押し直し用。 */
  focus?: { no: number; seq: number } | null;
  /** 強調するピンの番号。 */
  activeNo?: number | null;
  onSelect?: (no: number) => void;
  className?: string;
  /** 道なりの区間（§6.3）。あれば直線を消してこれを描く。 */
  legs?: RouteLeg[];
  /** 出発点（番号なしの「出発」ピン）。 */
  origin?: LatLon | null;
  /** 出発点をタップで選んでいる間 true（十字のカーソル）。 */
  pickingOrigin?: boolean;
  /** pickingOrigin の間に地図がタップされた点。 */
  onPickOrigin?: (p: LatLon) => void;
}

const routeStyle = () => ({
  color:
    getComputedStyle(document.documentElement).getPropertyValue("--primary").trim() ||
    "#2F6A4A",
  weight: 5,
  opacity: 0.85,
  interactive: false,
  // 計画38：暗い画面では地図（明るい地を少し落としただけ）の上で淡い緑の線が沈むので、CSS で濃い緑にする。
  className: "route-line",
});

const GSI_PALE = "https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png";
const gsiAttribution = () =>
  `<a href="https://maps.gsi.go.jp/development/ichiran.html" target="_blank" rel="noopener noreferrer">${t("map.gsi")}</a>`;
const OSM_ATTRIBUTION =
  '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors';

/** 実質的に同じ座標の地点は1つのピンにまとめる（「1 | 3」）。重なって下の番号が隠れないように。 */
const SAME_PLACE_METERS = 0.01;

interface PinGroup {
  lunch?: boolean;
  nos: number[];
  lat: number;
  lon: number;
  titles: string[];
  label: string;
}

function distanceMeters(
  a: { lat: number; lon: number },
  b: { lat: number; lon: number },
) {
  const rad = Math.PI / 180;
  const x = (b.lon - a.lon) * rad * Math.cos(((a.lat + b.lat) / 2) * rad);
  const y = (b.lat - a.lat) * rad;
  return Math.sqrt(x * x + y * y) * 6_371_000;
}

function groupPoints(points: MapPoint[]): PinGroup[] {
  const groups: PinGroup[] = [];
  for (const p of [...points].sort((a, b) => a.no - b.no)) {
    const g = groups.find(
      (x) => distanceMeters(x, p) < SAME_PLACE_METERS,
    );
    if (g) {
      g.nos.push(p.no);
      g.titles.push(p.title);
      g.lunch ||= p.lunch;
    } else {
      groups.push({
        lunch: p.lunch,
        nos: [p.no],
        lat: p.lat,
        lon: p.lon,
        titles: [p.title],
        label: p.label,
      });
    }
  }
  return groups;
}

/** 同じ場所の札を、表示中の縮尺でも重ならないよう推移的にまとめる。 */
export function groupPixelPoints(
  points: MapPoint[],
  project: (point: { lat: number; lon: number }) => { x: number; y: number },
): PinGroup[] {
  const groups = groupPoints(points);
  const pixels = groups.map(project);
  const parents = groups.map((_, i) => i);
  const root = (i: number): number => parents[i] === i ? i : (parents[i] = root(parents[i]!));
  for (let i = 0; i < groups.length; i++) {
    for (let j = i + 1; j < groups.length; j++) {
      // 重ねて並んだ札は、増えた幅の半分ずつも判定に含める。
      const extraWidth = (groups[i]!.nos.length + groups[j]!.nos.length - 2) * ((PIN_SIZE - PIN_OVERLAP) / 2);
      const dx = Math.max(0, Math.abs(pixels[i]!.x - pixels[j]!.x) - extraWidth);
      if (Math.hypot(dx, pixels[i]!.y - pixels[j]!.y) <= 32)
        parents[root(j)] = root(i);
    }
  }
  const merged = new Map<number, PinGroup>();
  groups.forEach((g, i) => {
    const id = root(i);
    const existing = merged.get(id);
    if (existing) {
      existing.nos.push(...g.nos);
      existing.titles.push(...g.titles);
      existing.lunch ||= g.lunch;
    } else merged.set(id, { ...g, nos: [...g.nos], titles: [...g.titles] });
  });
  return [...merged.values()].map((g) => {
    const entries = g.nos.map((no, i) => ({ no, title: g.titles[i]! })).sort((a, b) => a.no - b.no);
    return { ...g, nos: entries.map((p) => p.no), titles: entries.map((p) => p.title) };
  });
}

export function pinName(g: PinGroup) {
  return g.nos.map((no, i) => `${no} ${g.titles[i]}`).join("、");
}

/** 出発地と同じ敷地（約 300m 以内。区間の「同じ場所」と同じ距離）の札は、Start の後ろに隠れないよう横に並べる。 */
const BESIDE_ORIGIN_METERS = 300;
const BESIDE_GAP = 4;

function originIcon(beside = false) {
  return L.divIcon({
    className: "plan-pin plan-pin-origin",
    html: `<span>${t("route.start")}</span>`,
    iconSize: [48, 28],
    // 同じ敷地に札があるときは、Start を地点の左へ寄せる（札は右へ）。
    iconAnchor: [beside ? 48 + BESIDE_GAP : 24, 34],
  });
}

const PIN_SIZE = 30;
const PIN_OVERLAP = 6;
const PIN_HEIGHT = 38;

const escapeAttr = (v: string) =>
  v.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

function pinIcon(
  nos: number[],
  activeNo: number | null | undefined,
  lunchNos: number[],
  pulse?: number,
  titleOf?: (no: number) => string,
  beside = false,
) {
  const active = activeNo != null && nos.includes(activeNo);
  // 丸い札を1つずつ。同じ場所の札は少し重ねて並べる（PIN_SIZE / PIN_OVERLAP は CSS と合わせる）。
  const width = PIN_SIZE + (nos.length - 1) * (PIN_SIZE - PIN_OVERLAP);
  return L.divIcon({
    className: `plan-pin${active ? " is-active" : ""}`,
    html: `<span class="plan-pin-body${active && pulse != null ? ` plan-pin-pulse-${pulse % 2}` : ""}">${nos.map((no) => `<span class="plan-pin-number${lunchNos.includes(no) ? " is-lunch" : ""}${activeNo === no ? " is-selected" : ""}" data-no="${no}"${nos.length > 1 ? ` tabindex="0" role="button" aria-label="${escapeAttr(`${no} ${titleOf?.(no) ?? ""}`.trim())}"` : ""}>${no}</span>`).join("")}</span>`,
    iconSize: [width, PIN_HEIGHT],
    iconAnchor: [beside ? -BESIDE_GAP : width / 2, PIN_HEIGHT],
  });
}

/** 地図の中でフォーカスが当たっている番号（札・まとめた札のどちらでも）。無ければ null。 */
function focusedPinNo(container: HTMLElement | null): number | null {
  const el = document.activeElement as HTMLElement | null;
  if (!container || !el || !container.contains(el)) return null;
  const number = el.closest?.(".plan-pin-number");
  const holder = number ?? el.querySelector?.(".plan-pin-number");
  const no = Number(holder?.getAttribute("data-no"));
  return holder && Number.isFinite(no) ? no : null;
}

/** 作り直したあとの同じ番号の札へフォーカスを戻す（まとめが解けて単独になった札はピン本体へ）。 */
function restorePinFocus(container: HTMLElement | null, no: number | null) {
  if (no == null || !container) return;
  const el = container.querySelector<HTMLElement>(`.plan-pin-number[data-no="${no}"]`);
  const target = el?.hasAttribute("tabindex") ? el : el?.closest<HTMLElement>(".plan-pin");
  target?.focus({ preventScroll: true });
}

export default function PlanMap({
  onMapReady,
  points,
  autoLocate = false,
  showRoute = true,
  selectedLeg,
  planLegs = [],
  destination,
  onClear,
  focus,
  activeNo,
  onSelect,
  className,
  legs,
  origin,
  pickingOrigin = false,
  onPickOrigin,
}: PlanMapProps) {
  const { t, lang } = useLang();
  const selectedNo = activeNo ?? focus?.no;
  const focusRef = useRef(focus);
  focusRef.current = focus;
  const previousFocus = useRef<typeof focus>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<LeafletNS.Map | null>(null);
  const layerRef = useRef<LeafletNS.LayerGroup | null>(null);
  // 番号 → ピン（まとめたピンは複数の番号から同じものを指す）と、ピンごとの番号。
  const terminalMarkersRef = useRef(new Map<number, LeafletNS.Marker>());
  const markersRef = useRef(new Map<number, LeafletNS.Marker>());
  const pinNosRef = useRef(new Map<LeafletNS.Marker, number[]>());
  const onSelectRef = useRef(onSelect);
  const clearRef = useRef(onClear);
  clearRef.current = onClear;

  const pickRef = useRef<((p: LatLon) => void) | null>(null);

  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);
  useEffect(() => {
    pickRef.current = pickingOrigin && onPickOrigin ? onPickOrigin : null;
  }, [pickingOrigin, onPickOrigin]);

  const basemapCleanupRef = useRef<(() => void) | null>(null);
  const basemapRef = useRef<VectorBasemap | null>(null);
  const obstaclesRef = useRef<ObstaclePoint[]>([]);
  // 作り直しの前にフォーカスのあった番号（後始末で控え、次の描き直しで戻す）。
  const pendingFocusRef = useRef<number | null>(null);
  // B3：遠い出発点が初期の表示範囲から外れているとき、全体を表示するための範囲。
  const wholeBoundsRef = useRef<LeafletNS.LatLngBounds | null>(null);
  const [originOutside, setOriginOutside] = useState(false);
  // B4：背景地図（国土地理院の代替も）が読み込めないとき。
  const tileLayerRef = useRef<LeafletNS.TileLayer | null>(null);
  const [tilesFailed, setTilesFailed] = useState(false);

  const [locating, setLocating] = useState(autoLocate);
  const manualLocateRef = useRef(false);
  const [locationError, setLocationError] = useState(false);
  const [zoomContainer, setZoomContainer] = useState<HTMLElement | null>(null);
  const autoAttempted = useRef(autoLocate);
  useEffect(() => {
    if (autoLocate && !autoAttempted.current) {
      autoAttempted.current = true;
      setLocating(true);
    }
  }, [autoLocate]);
  useEffect(() => {
    if (!locationError) return;
    const timer = setTimeout(() => setLocationError(false), 5000);
    return () => clearTimeout(timer);
  }, [locationError]);

  // 地図は1回だけ作る。
  useEffect(() => {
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
    // 地点の一部は OSM から取った座標（21編 §2.2）なので、ODbL の出典も常に出す。
    map.attributionControl.addAttribution(OSM_ATTRIBUTION);
    const removeAttribution = installMapAttribution(map, () =>
      t("map.show_attribution"),
    );
    layerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    const removeOverlay = onMapReady?.(map);
    setZoomContainer(map.zoomControl?.getContainer() ?? null);
    // 出発点を選んでいる間だけ、タップした点を返す（§6.3「地図をタップして選ぶ」）。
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
  }, []);

  // 言語変更時は背景だけ作り直す。古い非同期処理は地図へ層を足さない。
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    containerRef.current?.querySelector(".plan-map-attribution-toggle")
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
          remove = () => { if (basemapRef.current === result) basemapRef.current = null; base(); };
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
  }, [lang]);

  // 出発点を選んでいる間の印（十字のカーソル）。className に混ぜると React が class 属性を
  // 書き直して Leaflet の leaflet-container などを消し、タイルが出なくなるので、節に直接付け外しする。
  useEffect(() => {
    containerRef.current?.classList.toggle("is-picking", pickingOrigin);
  }, [pickingOrigin]);

  // ピンと線（点が変わったときだけ作り直す）。
  // 座標は数千点になりうるので、legs が変わったときだけ計算する。
  const legsKey = useMemo(
    () => (legs ?? [])
      .map(
        (l) => `${l.from_no}>${l.to_no}:${l.profile}:${l.duration_s}:${l.distance_m}:${JSON.stringify(l.geometry.coordinates)}`,
      )
      .join("|"),
    [legs],
  );
  const originKey = origin ? `${origin.lat},${origin.lon}` : "";
  const key =
    points.map((p) => `${p.no}:${p.lunch}:${p.lat},${p.lon}:${p.title}:${p.label}`).join("|") +
    `#${planLegs.map((l) => `${l.from_no}>${l.to_no}:${l.minutes}`).join("|")}#${showRoute}#${legsKey}#${originKey}#${lang}#${selectedLeg?.from_no}:${selectedLeg?.to_no}#${destination?.lat},${destination?.lon}`;
  // ピンの下の地名が半分隠れないよう、ピンの位置を地図の地名の衝突判定に伝える。
  useEffect(() => {
    obstaclesRef.current = [...points, ...(origin ? [origin] : []), ...(destination ? [destination] : [])]
      .map((p) => ({ lat: p.lat, lon: p.lon }));
    basemapRef.current?.setObstacles?.(obstaclesRef.current);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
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
    const routeLegs = showRoute ? legs ?? [] : [];
    // 行程と、出発点・出発区間も含めた範囲を分ける。
    const planBounds = [...latlngs];
    const allBounds = [...latlngs];
    for (const leg of routeLegs) {
      const line = leg.geometry.coordinates.map(
        ([lon, lat]) => [lat, lon] as [number, number],
      );
      const chosen =
        selectedLeg?.from_no === leg.from_no && selectedLeg?.to_no === leg.to_no;
      const pl = L.polyline(line, {
        ...routeStyle(),
        opacity: selectedLeg && !chosen ? 0.25 : 0.85,
      });
      if (chosen) {
        const km = leg.distance_m / 1000;
        const scheduled = leg.profile !== "foot"
          ? planLegs.find((p) => p.from_no === leg.from_no && p.to_no === leg.to_no)
          : undefined;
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
    if (origin) {
      const marker = L.marker([origin.lat, origin.lon], {
        icon: originIcon(points.some((p) => distanceMeters(p, origin) <= BESIDE_ORIGIN_METERS)),
        title: t("route.start"),
        alt: t("route.start"),
        keyboard: false,
        zIndexOffset: 500,
        opacity:
          activeNo != null ||
          (selectedLeg && selectedLeg.from_no !== 0 && selectedLeg.to_no !== 0)
            ? 0.55
            : 1,
      }).addTo(layer);
      terminalMarkersRef.current.set(0, marker);
      allBounds.push(L.latLng(origin.lat, origin.lon));
    }
    if (
      destination &&
      (!origin || destination.lat !== origin.lat || destination.lon !== origin.lon)
    ) {
      const marker = L.marker([destination.lat, destination.lon], {
        icon: L.divIcon({
          className: "plan-pin plan-pin-origin",
          html: `<span>${t("timeline.return")}</span>`,
          iconSize: [48, 28],
          iconAnchor: [24, 34],
        }),
        title: t("timeline.return"),
        keyboard: false,
        opacity:
          activeNo != null || (selectedLeg && selectedLeg.to_no !== 100) ? 0.55 : 1,
      }).addTo(layer);
      terminalMarkersRef.current.set(100, marker);
      allBounds.push(L.latLng(destination.lat, destination.lon));
    }
    // 設計書 2026-10-20 §5：取れない区間だけ点線で補い、順路を途切れさせない。
    const stops = [
      ...(origin ? [{ no: 0, ...origin }] : []),
      ...ordered,
      ...(destination ? [{ no: 100, ...destination }] : []),
    ];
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
    // ボタンの下の行（出発点の選択・「道順を出しています…」）の出し入れで地図の高さが変わった直後でも
    // 正しく収まるよう、Leaflet が覚えている大きさを測り直してから合わせる。
    map.invalidateSize();
    if (allBounds.length === 1) map.setView(allBounds[0]!, 14);
    else {
      // 遠い出発点で広域（縮尺 10 未満）になるなら、行程のピンが読める範囲だけに合わせる。
      // fitBounds は動きつきで次のフレームに反映されるので、合わせたあとの getZoom は当てにならない
      // → 合わせる前に getBoundsZoom で縮尺を求めて決める（実機の指摘 2026-10-23）。
      const all = L.latLngBounds(allBounds);
      const wide = map.getBoundsZoom(all, false, [36, 36] as unknown as L.Point) < 10; // Leaflet は配列も Point に読む
      wholeBoundsRef.current = wide ? all : null;
      setOriginOutside(wide && !!origin);
      map.fitBounds(wide ? L.latLngBounds(planBounds) : all, {
        paddingTopLeft: [36, 64], paddingBottomRight: [36, 36],
        maxZoom: 15,
        animate: false,
      });
    }
    if (showRoute && selectedLeg) {
      const leg = routeLegs.find(
        (l) => l.from_no === selectedLeg.from_no && l.to_no === selectedLeg.to_no,
      );
      const ends = stops.filter(
        (p) => p.no === selectedLeg.from_no || p.no === selectedLeg.to_no,
      );
      const coords = leg
        ? leg.geometry.coordinates.map(([lon, lat]) => L.latLng(lat, lon))
        : ends.map((p) => L.latLng(p.lat, p.lon));
      if (coords.length > 1)
        map.fitBounds(L.latLngBounds(coords), {
          paddingTopLeft: [36, 64], paddingBottomRight: [36, 36],
          maxZoom: 15,
          animate: !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
        });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 点の中身は key が代表する
  }, [key]);

  // 位置はこの地図の層だけに保持し、プランや通信には渡さない。
  const locationBoundsRef = useRef({ points, origin, destination, legs });
  locationBoundsRef.current = { points, origin, destination, legs };
  const besideOrigin = (p?: { lat: number; lon: number }) => !!(p && origin && distanceMeters(p, origin) <= BESIDE_ORIGIN_METERS);
  useEffect(() => {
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
      else watch = geo.watchPosition(({ coords }) => {
        if (!active) return;
        const point = L.latLng(coords.latitude, coords.longitude);
        layer.clearLayers();
        L.circle(point, {
          radius: coords.accuracy, color: "#2563eb", weight: 1,
          fillColor: "#3b82f6", fillOpacity: 0.12, interactive: false,
        }).addTo(layer);
        L.circleMarker(point, {
          radius: 7, color: "#fff", weight: 3,
          fillColor: "#2563eb", fillOpacity: 1, interactive: false,
        }).addTo(layer);
        const animate = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
        if (first && manualLocateRef.current) {
          // 手で押したときは、見えていても必ず現在地へ寄せる（Google マップの現在地ボタンと同じ）。
          // 自動オン（現在地発着）は下の「プラン全体＋現在地」を優先する。
          const zoom = Number.isFinite(map.getZoom()) ? Math.max(map.getZoom(), 15) : 15;
          map.setView(point, zoom, { animate });
        } else if (first && (!Number.isFinite(map.getZoom()) || !map.getBounds().contains(point))) {
          const current = locationBoundsRef.current;
          const bounds = L.latLngBounds([point, ...[
            ...current.points,
            ...(current.origin ? [current.origin] : []),
            ...(current.destination ? [current.destination] : []),
          ].map((p) => L.latLng(p.lat, p.lon))]);
          for (const leg of current.legs ?? [])
            for (const [lon, lat] of leg.geometry.coordinates) bounds.extend([lat, lon]);
          map.fitBounds(bounds, {
            paddingTopLeft: [64, 64], paddingBottomRight: [36, 36], maxZoom: 15, animate,
          });
        }
        first = false;
      }, fail, { enableHighAccuracy: true, maximumAge: 10_000, timeout: 10_000 });
    } catch { fail(); }
    return () => {
      active = false;
      if (watch !== undefined) geo.clearWatch(watch);
      layer.remove();
    };
  }, [locating]);

  // B3：出発点が見えるところまで動かしたら、「全体を表示」は出さない。
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !originOutside || !origin) return;
    const check = () => {
      const bounds = map.getBounds?.();
      if (bounds?.contains([origin.lat, origin.lon])) setOriginOutside(false);
    };
    map.on("moveend", check);
    return () => {
      map.off("moveend", check);
    };
  }, [originOutside, originKey]);

  const showWhole = () => {
    const bounds = wholeBoundsRef.current;
    setOriginOutside(false);
    if (!bounds) return;
    mapRef.current?.fitBounds(bounds, {
      paddingTopLeft: [36, 64], paddingBottomRight: [36, 36],
      maxZoom: 15,
      animate: !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
    });
  };

  const retryTiles = () => {
    setTilesFailed(false);
    tileLayerRef.current?.redraw?.();
  };

  // 縮尺の変更では番号の札だけを組み直し、経路と表示範囲は保つ。
  useEffect(() => {
    const map = mapRef.current;
    if (!map || points.length === 0) return;
    const pins = L.layerGroup().addTo(map);
    const titleOf = (no: number) => points.find((p) => p.no === no)?.title ?? "";
    const redraw = () => {
      // 作り直すとフォーカスのある札が消えるので、番号を控えて同じ札へ戻す（B9）。
      const focusedNo = focusedPinNo(containerRef.current) ?? pendingFocusRef.current;
      pendingFocusRef.current = null;
      pins.clearLayers();
      markersRef.current.clear();
      pinNosRef.current.clear();
      for (const g of groupPixelPoints(points, (p) => map.latLngToContainerPoint([p.lat, p.lon]))) {
        const name = pinName(g);
        const marker = L.marker([g.lat, g.lon], {
          icon: pinIcon(g.nos, selectedNo, points.filter((p) => p.lunch).map((p) => p.no), focusRef.current?.seq, titleOf, besideOrigin(g)),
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
      pendingFocusRef.current = focusedPinNo(containerRef.current) ?? pendingFocusRef.current;
      pins.remove();
      markersRef.current.clear();
      pinNosRef.current.clear();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 点の中身は key が代表する
  }, [key, selectedNo]);

  // 強調するピン。
  useEffect(() => {
    for (const [no, marker] of terminalMarkersRef.current)
      marker.setOpacity?.(
        activeNo != null ||
          (selectedLeg && selectedLeg.from_no !== no && selectedLeg.to_no !== no)
          ? 0.55
          : 1,
      );
    const focusedNo = focusedPinNo(containerRef.current);
    for (const [marker, nos] of pinNosRef.current) {
      const active =
        selectedNo != null && nos.includes(selectedNo);
      marker.setIcon(
        pinIcon(
          nos,
          selectedNo,
          points.filter((p) => p.lunch).map((p) => p.no),
          focus?.seq,
          (no) => points.find((p) => p.no === no)?.title ?? "",
          besideOrigin(points.find((p) => p.no === nos[0])),
        ),
      );
      marker.setZIndexOffset(active ? 1000 : 0);
      const endpoint =
        selectedLeg &&
        nos.some((no) => no === selectedLeg.from_no || no === selectedLeg.to_no);
      marker.setOpacity?.(
        (selectedNo != null && !active) || (selectedLeg && !endpoint) ? 0.55 : 1,
      );
    }
    restorePinFocus(containerRef.current, focusedNo);
  }, [selectedNo, focus?.seq, key]);

  // カードを押したら、そのピンを中央へ。
  useEffect(() => {
    const hadFocus = previousFocus.current;
    previousFocus.current = focus;
    if (!focus) {
      if (hadFocus && !selectedLeg && points.length > 0)
        mapRef.current?.fitBounds(
          L.latLngBounds(
            [
              ...points,
              ...(origin ? [origin] : []),
              ...(destination ? [destination] : []),
            ].map((p) => L.latLng(p.lat, p.lon)),
          ),
          { paddingTopLeft: [36, 64], paddingBottomRight: [36, 36], maxZoom: points.length === 1 ? 14 : 15, animate: false },
        );
      return;
    }
    const map = mapRef.current;
    const point = points.find((p) => p.no === focus.no);
    if (!map || !point) return;
    const animate = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    // flyTo は MapLibre の地の層と動きがずれて、途中の絵（大きく伸びた記号）が残った（計画40 の実機）。setView の拡大で寄せる
    const samePlace = points.some((p) => p.no !== point.no && distanceMeters(p, point) < SAME_PLACE_METERS);
    let zoom = samePlace ? 16 : 15;
    if (!samePlace) {
      while (zoom < 17) {
        const group = groupPixelPoints(points, (p) => map.project([p.lat, p.lon], zoom))
          .find((g) => g.nos.includes(point.no));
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
  }, [focus, key]);

  return (
    <div
      ref={containerRef}
      data-testid="plan-map"
      role="region"
      aria-label={t("map.aria")}
      className={className}
    >
      {zoomContainer && createPortal(
        <button type="button" className="plan-map-locate"
          aria-label={t(locating ? "map.hide_location" : "map.show_location")}
          aria-pressed={locating}
          onClick={(event) => {
            event.stopPropagation();
            autoAttempted.current = true;
            manualLocateRef.current = true;
            setLocationError(false);
            setLocating((value) => !value);
          }}>
          {locating ? <LocateFixed size={20} aria-hidden="true" /> : <LocateOff size={20} aria-hidden="true" />}
        </button>, zoomContainer,
      )}
      {(originOutside || tilesFailed || locationError) && (
        <div className="plan-map-overlay">
          {locationError && <div className="plan-map-note" role="status">{t("map.location_error")}</div>}
          {tilesFailed && (
            <div className="plan-map-note" role="status">
              <span>{t("map.load_failed")}</span>
              <button type="button" className="plan-map-button" onClick={retryTiles}>
                {t("map.retry")}
              </button>
            </div>
          )}
          {originOutside && (
            <button type="button" className="plan-map-button plan-map-note" onClick={showWhole}>
              {t("map.show_whole")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
