// プランの地図（18編 §4.3・21編 §8.4 段階1）。
//
// Leaflet 1.9.4 を useEffect で直接使う薄い部品（react-leaflet 5 は React 19 が必要）。
// PlanPanel から React.lazy で読み込み、会話だけの利用者には Leaflet を読ませない。
// 背景は OpenFreeMap（失敗時は国土地理院の淡色地図）。番号つきピン（カードの番号と同じ）を置き、順に直線で
// 結ぶ（移動の経路ではない＝線は目安）。出典は常に地図の右下に出す。
//
// ルート検索（spec 2026-10-17 §6.3）: legs を渡されたら直線の代わりに道なりの線（OSRM の
// GeoJSON。[lon, lat] を [lat, lon] に直す）を描き、区間ごとに「車 約◯分」のラベルを出す
// origin は番号なしの「出発」ピン。pickingOrigin の間は地図のタップを onPickOrigin へ。
// どれも渡されなければ今までどおり。
// 英語（計画6 Task 5）: ラベル・出典・aria は lib/i18n の辞書。区間ラベルは画面の上で区間が
// LEG_LABEL_MIN_PX 以上の大きさのときだけ出す（短い区間・広域ではラベルがピンに重なる。英語は長い）。
// 縮尺が変わるたびに見直す。全文は地図の下の区間の一覧（RouteNotes）にいつもある。
import { useEffect, useRef } from "react";
import * as LeafletNS from "leaflet";
import "leaflet/dist/leaflet.css";

import { loadVectorBasemap, webglAvailable } from "../lib/basemap";
import { t, useLang } from "../lib/i18n";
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
  color: getComputedStyle(document.documentElement).getPropertyValue("--primary").trim() || "#2F6A4A",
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

/** これより近い地点は1つのピンにまとめる（「1・3」）。重なって下の番号が隠れないように。 */
const SAME_PLACE_METERS = 250;

/** 区間ラベルを出す、画面の上の区間の大きさ（縦横の長い方、px）の下限。 */
const LEG_LABEL_MIN_PX = 110;

interface LegLine {
  line: LeafletNS.Polyline;
  bounds: LeafletNS.LatLngBounds;
}

/** 画面の上で小さい区間のラベルを閉じ、大きい区間のラベルを開く。 */
function updateLegLabels(map: LeafletNS.Map, legs: LegLine[]) {
  // テストの地図の偽物には座標の変換が無い（そのときは何もしない）。
  if (typeof map.latLngToContainerPoint !== "function") return;
  for (const { line, bounds } of legs) {
    if (typeof line.openTooltip !== "function") return;
    const a = map.latLngToContainerPoint(bounds.getSouthWest());
    const b = map.latLngToContainerPoint(bounds.getNorthEast());
    const size = Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y));
    if (size < LEG_LABEL_MIN_PX) line.closeTooltip();
    else line.openTooltip();
  }
}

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
  for (const p of points) {
    const g = groups.find((x) => x.lunch === p.lunch && distanceMeters(x, p) < SAME_PLACE_METERS);
    if (g) {
      g.nos.push(p.no);
      g.titles.push(p.title);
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

function originIcon() {
  return L.divIcon({
    className: "plan-pin plan-pin-origin",
    html: `<span>${t("route.start")}</span>`,
    iconSize: [48, 28],
    iconAnchor: [24, 14],
  });
}

function pinIcon(nos: number[], active: boolean, lunch = false) {
  const width = 28 + (nos.length - 1) * 16;
  return L.divIcon({
    className: active ? "plan-pin is-active" : "plan-pin",
    html: `<span style="${lunch ? "border-radius:12px;border:2px solid currentColor" : ""}">${lunch ? t("plan.lunch_pin") : nos.join(t("sep"))}</span>`,
    iconSize: [width, 28],
    iconAnchor: [width / 2, 14],
  });
}

export default function PlanMap({
  points,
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
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<LeafletNS.Map | null>(null);
  const layerRef = useRef<LeafletNS.LayerGroup | null>(null);
  // 番号 → ピン（まとめたピンは複数の番号から同じものを指す）と、ピンごとの番号。
  const markersRef = useRef(new Map<number, LeafletNS.Marker>());
  const pinNosRef = useRef(new Map<LeafletNS.Marker, number[]>());
  const onSelectRef = useRef(onSelect);

  const pickRef = useRef<((p: LatLon) => void) | null>(null);
  const legLinesRef = useRef<LegLine[]>([]);

  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);
  useEffect(() => {
    pickRef.current = pickingOrigin && onPickOrigin ? onPickOrigin : null;
  }, [pickingOrigin, onPickOrigin]);

  const basemapCleanupRef = useRef<(() => void) | null>(null);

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
    map.attributionControl.setPrefix(
      '<a href="https://leafletjs.com" target="_blank" rel="noopener noreferrer">Leaflet</a>',
    );
    // 地点の一部は OSM から取った座標（21編 §2.2）なので、ODbL の出典も常に出す。
    map.attributionControl.addAttribution(OSM_ATTRIBUTION);
    layerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    // 出発点を選んでいる間だけ、タップした点を返す（§6.3「地図をタップして選ぶ」）。
    map.on("click", (e: LeafletNS.LeafletMouseEvent) => {
      pickRef.current?.({ lat: e.latlng.lat, lon: e.latlng.lng });
    });
    // 縮尺が変わったら区間ラベルを見直す（画面の上で小さくなった区間は閉じる）。
    map.on("zoomend", () => updateLegLabels(map, legLinesRef.current));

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
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
    };
  }, []);

  // 言語変更時は背景だけ作り直す。古い非同期処理は地図へ層を足さない。
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const controller = new AbortController();
    let remove: (() => void) | undefined;
    const fallback = () => {
      if (controller.signal.aborted) return;
      const layer = L.tileLayer(GSI_PALE, {
        attribution: gsiAttribution(), minZoom: 5, maxZoom: 18, maxNativeZoom: 18,
      }).addTo(map);
      remove = () => layer?.remove();
    };
    if (webglAvailable()) {
      void loadVectorBasemap(map, lang, { signal: controller.signal, onFailure: fallback }).then(result => {
        if (controller.signal.aborted) { result?.remove(); return; }
        if (result) remove = result.remove;
        else fallback();
      });
    } else fallback();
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
  const legsKey = (legs ?? [])
    .map(
      (l) => `${l.from_no}>${l.to_no}:${l.duration_s}:${l.geometry.coordinates.length}`,
    )
    .join("|");
  const originKey = origin ? `${origin.lat},${origin.lon}` : "";
  const key =
    points.map((p) => `${p.no}:${p.lunch}:${p.lat},${p.lon}`).join("|") +
    `#${legsKey}#${originKey}#${lang}`;
  useEffect(() => {
    const map = mapRef.current;
    const layer = layerRef.current;
    if (!map || !layer) return;
    layer.clearLayers();
    markersRef.current.clear();
    pinNosRef.current.clear();
    if (points.length === 0) {
      map.setView([39.099, 140.049], 10); // 鳥海山の山頂付近
      return;
    }
    const ordered = points;
    const latlngs = ordered.map((p) => L.latLng(p.lat, p.lon));
    const routeLegs = legs ?? [];
    // 行程と、出発点・出発区間も含めた範囲を分ける。
    const planBounds = [...latlngs];
    const allBounds = [...latlngs];
    legLinesRef.current = [];
    for (const leg of routeLegs) {
      const line = leg.geometry.coordinates.map(
        ([lon, lat]) => [lat, lon] as [number, number],
      );
      const pl = L.polyline(line, routeStyle())
        // 区間ラベル（§6.3）。スマホの幅で重ならないよう地図の上は「車 約◯分」だけにし、
        .bindTooltip(
          t(leg.profile === "foot" ? "route.leg_label_walk" : "route.leg_label", {
            min: Math.round(leg.duration_s / 60),
          }),
          {
            permanent: true,
            direction: "center",
            className: "route-label",
            interactive: false,
          },
        )
        .addTo(layer);
      legLinesRef.current.push({ line: pl, bounds: L.latLngBounds(line) });
      for (const [lat, lon] of line) {
        const point = L.latLng(lat, lon);
        allBounds.push(point);
        if (leg.from_no !== 0) planBounds.push(point);
      }
    }
    if (origin) {
      L.marker([origin.lat, origin.lon], {
        icon: originIcon(),
        title: t("route.start"),
        alt: t("route.start"),
        keyboard: false,
        zIndexOffset: 500,
      }).addTo(layer);
      allBounds.push(L.latLng(origin.lat, origin.lon));
    }
    // 設計書 2026-10-20 §5：取れない区間だけ点線で補い、順路を途切れさせない。
    const stops = origin ? [{ no: 0, ...origin }, ...ordered] : ordered;
    const style = {
      color: "#3D3D3D",
      weight: 2,
      opacity: 0.7,
      dashArray: "6 6",
      interactive: false,
    };
    if (routeLegs.length === 0 && stops.length > 1) {
      L.polyline(
        stops.map((p) => L.latLng(p.lat, p.lon)),
        style,
      ).addTo(layer);
    } else {
      for (let i = 1; i < stops.length; i++) {
        const a = stops[i - 1],
          b = stops[i];
        if (!routeLegs.some((l) => l.from_no === a.no && l.to_no === b.no)) {
          L.polyline([L.latLng(a.lat, a.lon), L.latLng(b.lat, b.lon)], style).addTo(
            layer,
          );
        }
      }
    }
    for (const g of groupPoints(ordered)) {
      const name = `${g.lunch ? t("plan.lunch_pin") : g.nos.join(t("sep"))} ${g.titles.join(" / ")}`;
      const marker = L.marker([g.lat, g.lon], {
        icon: pinIcon(g.nos, false, g.lunch),
        title: `${name}（${g.label}）`,
        alt: name,
        keyboard: true,
        riseOnHover: true,
      });
      marker.on("click", () => onSelectRef.current?.(g.nos[0]));
      marker.addTo(layer);
      for (const no of g.nos) markersRef.current.set(no, marker);
      pinNosRef.current.set(marker, g.nos);
    }
    // ボタンの下の行（出発点の選択・「道順を出しています…」）の出し入れで地図の高さが変わった直後でも
    // 正しく収まるよう、Leaflet が覚えている大きさを測り直してから合わせる。
    map.invalidateSize();
    if (allBounds.length === 1) map.setView(allBounds[0], 14);
    else {
      // 遠い出発点で広域（縮尺 10 未満）になるなら、行程のピンが読める範囲だけに合わせる。
      // fitBounds は動きつきで次のフレームに反映されるので、合わせたあとの getZoom は当てにならない
      // → 合わせる前に getBoundsZoom で縮尺を求めて決める（実機の指摘 2026-10-23）。
      const all = L.latLngBounds(allBounds);
      const wide = map.getBoundsZoom(all, false, [36, 36] as unknown as L.Point) < 10; // Leaflet は配列も Point に読む
      map.fitBounds(wide ? L.latLngBounds(planBounds) : all, { padding: [36, 36], maxZoom: 15 });
    }
    updateLegLabels(map, legLinesRef.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 点の中身は key が代表する
  }, [key]);

  // 強調するピン。
  useEffect(() => {
    for (const [marker, nos] of pinNosRef.current) {
      const active =
        activeNo !== null && activeNo !== undefined && nos.includes(activeNo);
      marker.setIcon(pinIcon(nos, active, points.some(p => p.lunch && nos.includes(p.no))));
      marker.setZIndexOffset(active ? 1000 : 0);
    }
  }, [activeNo, key]);

  // カードを押したら、そのピンを中央へ。
  useEffect(() => {
    if (!focus) return;
    const map = mapRef.current;
    const marker = markersRef.current.get(focus.no);
    if (!map || !marker) return;
    map.panTo(marker.getLatLng(), { animate: true });
  }, [focus]);

  return (
    <div
      ref={containerRef}
      data-testid="plan-map"
      role="region"
      aria-label={t("map.aria")}
      className={className}
    />
  );
}
