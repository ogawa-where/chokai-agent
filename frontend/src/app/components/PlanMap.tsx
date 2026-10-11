// プランの地図（18編 §4.3・21編 §8.4 段階1）。
//
// Leaflet 1.9.4 を useEffect で直接使う薄い部品（react-leaflet 5 は React 19 が必要）。
// PlanPanel から React.lazy で読み込み、会話だけの利用者には Leaflet を読ませない。
// 背景は国土地理院の淡色地図。番号つきピン（カードの番号と同じ）を置き、順に直線で
// 結ぶ（移動の経路ではない＝線は目安）。出典は常に地図の右下に出す。
import { useEffect, useRef } from "react";
import * as LeafletNS from "leaflet";
import "leaflet/dist/leaflet.css";

// leaflet は UMD（CJS）。バンドラによって名前空間の下に default が付くので両方を受ける。
const L: typeof LeafletNS =
  (LeafletNS as unknown as { default?: typeof LeafletNS }).default ?? LeafletNS;

export interface MapPoint {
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
}

const GSI_PALE = "https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png";
const GSI_ATTRIBUTION =
  '<a href="https://maps.gsi.go.jp/development/ichiran.html" target="_blank" rel="noopener noreferrer">地理院タイル</a>';
const OSM_ATTRIBUTION =
  '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors';

/** これより近い地点は1つのピンにまとめる（「1・3」）。重なって下の番号が隠れないように。 */
const SAME_PLACE_METERS = 250;

interface PinGroup {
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
    const g = groups.find((x) => distanceMeters(x, p) < SAME_PLACE_METERS);
    if (g) {
      g.nos.push(p.no);
      g.titles.push(p.title);
    } else {
      groups.push({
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

function pinIcon(nos: number[], active: boolean) {
  const width = 28 + (nos.length - 1) * 16;
  return L.divIcon({
    className: active ? "plan-pin is-active" : "plan-pin",
    html: `<span>${nos.join("・")}</span>`,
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
}: PlanMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<LeafletNS.Map | null>(null);
  const layerRef = useRef<LeafletNS.LayerGroup | null>(null);
  // 番号 → ピン（まとめたピンは複数の番号から同じものを指す）と、ピンごとの番号。
  const markersRef = useRef(new Map<number, LeafletNS.Marker>());
  const pinNosRef = useRef(new Map<LeafletNS.Marker, number[]>());
  const onSelectRef = useRef(onSelect);

  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);

  // 地図は1回だけ作る。
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const map = L.map(el, {
      zoomControl: true,
      scrollWheelZoom: false,
      attributionControl: true,
    });
    map.attributionControl.setPrefix(
      '<a href="https://leafletjs.com" target="_blank" rel="noopener noreferrer">Leaflet</a>',
    );
    L.tileLayer(GSI_PALE, {
      attribution: GSI_ATTRIBUTION,
      minZoom: 5,
      maxZoom: 18,
      maxNativeZoom: 18,
    }).addTo(map);
    // 地点の一部は OSM から取った座標（21編 §2.2）なので、ODbL の出典も常に出す。
    map.attributionControl.addAttribution(OSM_ATTRIBUTION);
    layerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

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
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
    };
  }, []);

  // ピンと線（点が変わったときだけ作り直す）。
  const key = points.map((p) => `${p.no}:${p.lat},${p.lon}`).join("|");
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
    const ordered = [...points].sort((a, b) => a.no - b.no);
    const latlngs = ordered.map((p) => L.latLng(p.lat, p.lon));
    if (latlngs.length > 1) {
      L.polyline(latlngs, {
        color: "#3d3d3a",
        weight: 2,
        opacity: 0.7,
        dashArray: "6 6",
        interactive: false,
      }).addTo(layer);
    }
    for (const g of groupPoints(ordered)) {
      const name = `${g.nos.join("・")} ${g.titles.join(" / ")}`;
      const marker = L.marker([g.lat, g.lon], {
        icon: pinIcon(g.nos, false),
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
    if (latlngs.length === 1) map.setView(latlngs[0], 14);
    else map.fitBounds(L.latLngBounds(latlngs), { padding: [36, 36], maxZoom: 15 });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 点の中身は key が代表する
  }, [key]);

  // 強調するピン。
  useEffect(() => {
    for (const [marker, nos] of pinNosRef.current) {
      const active =
        activeNo !== null && activeNo !== undefined && nos.includes(activeNo);
      marker.setIcon(pinIcon(nos, active));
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
      aria-label="プランの地図（番号はカードの番号）"
      className={className}
    />
  );
}
