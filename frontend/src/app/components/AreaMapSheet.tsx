import { lazy, Suspense, useEffect, useRef, useState } from "react";
import * as LeafletNS from "leaflet";
import type { FeatureCollection, Geometry } from "geojson";
const PlanMap = lazy(() => import("./PlanMap"));
import { BottomSheet } from "./BottomSheet";
import { API_BASE } from "../lib/api";
import { useLang } from "../lib/i18n";

const L: typeof LeafletNS =
  (LeafletNS as unknown as { default?: typeof LeafletNS }).default ?? LeafletNS;
type Properties = { id: string; name_ja: string; name_en: string };
type Boundaries = FeatureCollection<Geometry, Properties> & {
  sources: { name: string; url: string }[];
};
const EMPTY_POINTS: [] = [];

// Pick the widest interior scanline of the largest polygon. Its midpoint stays
// inside the real boundary, including concave polygons and polygons with holes.
function interiorCandidates(geometry: Geometry): [number, number][] {
  if (geometry.type !== "Polygon" && geometry.type !== "MultiPolygon")
    throw new Error("polygon required");
  const polygons =
    geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
  const area = (ring: number[][]) =>
    Math.abs(
      ring.reduce((sum, p, i) => {
        const q = ring[(i + 1) % ring.length];
        return sum + p[0] * q[1] - q[0] * p[1];
      }, 0),
    );
  const rings = [...polygons].sort((a, b) => area(b[0]) - area(a[0]))[0];
  const ys = rings[0].map((p) => p[1]);
  const min = Math.min(...ys),
    max = Math.max(...ys);
  const candidates: { point: [number, number]; width: number }[] = [];
  for (let n = 1; n < 80; n++) {
    const y = min + ((max - min) * n) / 80;
    const xs: number[] = [];
    for (const ring of rings)
      ring.forEach((a, i) => {
        const b = ring[(i + 1) % ring.length];
        if (a[1] > y !== b[1] > y)
          xs.push(a[0] + ((y - a[1]) * (b[0] - a[0])) / (b[1] - a[1]));
      });
    xs.sort((a, b) => a - b);
    for (let i = 0; i + 1 < xs.length; i += 2) {
      for (const fraction of [0.5, 0.25, 0.75])
        candidates.push({
          point: [y, xs[i] + (xs[i + 1] - xs[i]) * fraction],
          width: xs[i + 1] - xs[i],
        });
    }
  }
  return candidates.sort((a, b) => b.width - a.width).map((c) => c.point);
}

export function interiorPoint(geometry: Geometry): [number, number] {
  return interiorCandidates(geometry)[0];
}

export function AreaMapSheet({
  open,
  initial = [],
  onClose,
  onApply,
}: {
  open: boolean;
  initial?: string[];
  onClose: () => void;
  onApply: (areas: string[]) => void;
}) {
  const { lang } = useLang();
  const [data, setData] = useState<Boundaries | null>(null);
  const [error, setError] = useState(false);
  const [selected, setSelected] = useState<string[]>(initial);
  const mapRef = useRef<LeafletNS.Map | null>(null);
  const [map, setMap] = useState<LeafletNS.Map | null>(null);
  useEffect(() => {
    if (open) setSelected(initial);
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setError(false);
    void fetch(`${API_BASE}/areas/boundaries`, { signal: controller.signal })
      .then((r) => {
        if (!r.ok) throw new Error("boundaries");
        return r.json();
      })
      .then((value) => {
        if (controller.signal.aborted) return;
        if (
          value?.type !== "FeatureCollection" ||
          !Array.isArray(value.features) ||
          !Array.isArray(value.sources)
        )
          throw new Error("invalid boundaries");
        setData(value);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, [open]);
  const toggle = (id: string) =>
    setSelected((old) => (old.includes(id) ? old.filter((a) => a !== id) : [...old, id]));
  const selectedRef = useRef(selected);
  selectedRef.current = selected;
  const labelsRef = useRef(new Map<string, HTMLButtonElement>());
  const layersRef = useRef(new Map<string, LeafletNS.GeoJSON>());
  const style = (pressed: boolean) => ({
    color:
      getComputedStyle(document.documentElement).getPropertyValue("--primary").trim() ||
      "#2f6a4a",
    weight: pressed ? 3 : 1,
    fillOpacity: pressed ? 0.45 : 0.12,
  });
  useEffect(() => {
    if (!open || !map || mapRef.current !== map || !data) return;
    const group = L.layerGroup().addTo(map);
    const mainland = L.featureGroup();
    const labels: {
      marker: LeafletNS.Marker;
      candidates: [number, number][];
      size: number;
    }[] = [];
    for (const feature of data.features) {
      const { id } = feature.properties;
      const name =
        lang === "en" ? feature.properties.name_en : feature.properties.name_ja;
      const polygon = L.geoJSON(feature, {
        style: style(selectedRef.current.includes(id)),
        onEachFeature: (_, layer) => layer.on("click", () => toggle(id)),
      }).addTo(group);
      layersRef.current.set(id, polygon);
      if (id !== "tobishima") mainland.addLayer(polygon);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "area-map-label";
      button.textContent = name;
      button.onclick = (event) => {
        event.stopPropagation();
        toggle(id);
      };
      button.setAttribute("aria-pressed", String(selectedRef.current.includes(id)));
      button.setAttribute(
        "aria-label",
        `${name}を${selectedRef.current.includes(id) ? "外す" : "選ぶ"}`,
      );
      labelsRef.current.set(id, button);
      const candidates = interiorCandidates(feature.geometry);
      const marker = L.marker(candidates[0], {
        icon: L.divIcon({
          html: button,
          className: "area-map-marker",
          iconSize: [96, 64],
          iconAnchor: [48, 32],
        }),
        keyboard: false,
      }).addTo(group);
      const bounds = polygon.getBounds();
      labels.push({
        marker,
        candidates,
        size:
          (bounds.getEast() - bounds.getWest()) * (bounds.getNorth() - bounds.getSouth()),
      });
    }
    map.fitBounds(mainland.getBounds(), { padding: [20, 30], animate: false });
    const arrange = () => {
      const occupied: LeafletNS.Point[] = [];
      for (const label of [...labels].sort((a, b) => a.size - b.size)) {
        const candidate =
          label.candidates.find((point) => {
            const pixel = map.latLngToContainerPoint(point);
            return occupied.every(
              (p) => Math.abs(p.x - pixel.x) >= 100 || Math.abs(p.y - pixel.y) >= 68,
            );
          }) ?? label.candidates[0];
        label.marker.setLatLng(candidate);
        occupied.push(map.latLngToContainerPoint(candidate));
      }
    };
    arrange();
    map.on("zoomend moveend", arrange);
    const observer = new ResizeObserver(() => {
      map.invalidateSize();
      arrange();
    });
    observer.observe(map.getContainer());
    return () => {
      map.off("zoomend moveend", arrange);
      observer.disconnect();
      group.remove();
      labelsRef.current.clear();
      layersRef.current.clear();
    };
  }, [map, data, lang, open]);
  useEffect(() => {
    for (const [id, button] of labelsRef.current) {
      const pressed = selected.includes(id);
      button.setAttribute("aria-pressed", String(pressed));
      button.setAttribute(
        "aria-label",
        `${button.textContent}を${pressed ? "外す" : "選ぶ"}`,
      );
      layersRef.current.get(id)?.setStyle(style(pressed));
    }
  }, [selected]);
  return (
    <BottomSheet open={open} title="地図でエリアを選ぶ" tall onClose={onClose}>
      <div className="relative">
        <Suspense fallback={<p role="status">地図を読み込み中</p>}>
          <PlanMap
            points={EMPTY_POINTS}
            showRoute={false}
            className="plan-map area-selection-map h-[52dvh] min-h-[300px] w-full"
            onMapReady={(value) => {
              mapRef.current = value;
              setMap(value);
              return () => {
                mapRef.current = null;
              };
            }}
          />
        </Suspense>
        <button
          type="button"
          className="area-map-island"
          onClick={() => {
            const island = layersRef.current.get("tobishima");
            if (island)
              mapRef.current?.fitBounds(island.getBounds(), { padding: [40, 40] });
          }}
        >
          飛島はこちら
        </button>
        <button
          type="button"
          className="min-h-11 px-3 text-sm"
          onClick={() => {
            if (data && map)
              map.fitBounds(L.geoJSON(data).getBounds(), { padding: [30, 30] });
          }}
        >
          全エリアを表示
        </button>
      </div>
      {error && (
        <p role="alert">境界を読み込めませんでした。閉じてもう一度お試しください。</p>
      )}
      {!data && !error && <p role="status">地図を読み込み中</p>}
      <p className="text-sm">
        ©OpenStreetMap ·{" "}
        {data?.sources.map((source, i) => (
          <span key={source.url}>
            {i > 0 && " · "}
            <a href={source.url} target="_blank" rel="noreferrer" title={source.name}>
              {source.name.split(" ")[0]}
            </a>
          </span>
        ))}
      </p>
      <div className="flex flex-wrap gap-2 my-3" aria-label="選んだエリア">
        {selected.map((id) => (
          <button
            type="button"
            key={id}
            className="plan-chip min-h-11 px-3 text-sm"
            aria-label={`${data?.features.find((f) => f.properties.id === id)?.properties.name_ja ?? id}を外す`}
            onClick={() => toggle(id)}
          >
            {data?.features.find((f) => f.properties.id === id)?.properties.name_ja ?? id}{" "}
            ×
          </button>
        ))}
      </div>
      <button
        type="button"
        className="min-h-11 w-full rounded-full bg-primary text-primary-foreground p-3"
        onClick={() => onApply(selected)}
      >
        {selected.length ? "この範囲で組む" : "おまかせで組む"}
      </button>
    </BottomSheet>
  );
}
