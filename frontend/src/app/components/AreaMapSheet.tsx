import { Suspense, useEffect, useRef, useState } from "react";
import * as LeafletNS from "leaflet";
import type { FeatureCollection, Geometry } from "geojson";
import PlanMap from "./LazyPlanMap";
import { BottomSheet } from "./BottomSheet";
import { API_BASE } from "../lib/api";
import { useLang } from "../lib/i18n";

const L: typeof LeafletNS =
  (LeafletNS as unknown as { default?: typeof LeafletNS }).default ?? LeafletNS;
type Properties = { id: string; name_ja: string; name_en: string };
type Boundaries = FeatureCollection<Geometry, Properties> & {
  sources: { name: string; url: string }[];
};
const SOURCE_NAMES_EN: Record<string, string> = {
  "国土地理院": "GSI (Geospatial Information Authority of Japan)",
  "e-Stat 国勢調査（2020年）小地域境界データ": "e-Stat 2020 Census small-area boundaries",
  "国土地理院 標高タイル（dem, z=13）": "GSI elevation tiles",
};
const EMPTY_POINTS: [] = [];

const SHORT_NAMES: Record<string, string> = {
  kisakata_nakajimadai: "象潟・中島台",
  nikaho_north: "仁賀保・金浦",
  honjo_yurihara: "本荘・由利原",
  hokodate_blueline: "鉾立（山上）",
  yashima_haraigawa: "矢島・祓川",
  yuza: "遊佐",
  sakata_yunodai: "酒田・湯ノ台",
  tobishima: "飛島",
};

// Search every polygon, subtract holes, and refine the grid around the point
// furthest from any boundary. Longitude is scaled to local ground distance.
export function interiorPoint(geometry: Geometry): [number, number] {
  if (geometry.type !== "Polygon" && geometry.type !== "MultiPolygon")
    throw new Error("polygon required");
  const polygons =
    geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
  let best = { x: 0, y: 0, distance: -Infinity };
  for (const rings of polygons) {
    const scale = Math.cos((rings[0]![0]![1]! * Math.PI) / 180);
    const projected = rings.map((ring) => ring.map<[number, number]>((p) => [p[0]! * scale, p[1]!]));
    const xs = projected[0]!.map((p) => p[0]),
      ys = projected[0]!.map((p) => p[1]);
    const distance = (x: number, y: number) => {
      let inside = false,
        nearest = Infinity;
      for (const ring of projected)
        for (let i = 0; i < ring.length; i++) {
          const a = ring[i]!,
            b = ring[(i + 1) % ring.length]!;
          if (
            a[1] > y !== b[1] > y &&
            x < a[0] + ((y - a[1]) * (b[0] - a[0])) / (b[1] - a[1])
          )
            inside = !inside;
          const dx = b[0] - a[0],
            dy = b[1] - a[1];
          const t = Math.max(
            0,
            Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy || 1)),
          );
          nearest = Math.min(nearest, Math.hypot(x - a[0] - t * dx, y - a[1] - t * dy));
        }
      return inside ? nearest : -nearest;
    };
    let left = Math.min(...xs),
      right = Math.max(...xs),
      bottom = Math.min(...ys),
      top = Math.max(...ys);
    let local = { x: left, y: bottom, distance: -Infinity };
    for (let pass = 0; pass < 4; pass++) {
      const dx = (right - left) / 24,
        dy = (top - bottom) / 24;
      for (let i = 0; i <= 24; i++)
        for (let j = 0; j <= 24; j++) {
          const x = left + i * dx,
            y = bottom + j * dy,
            d = distance(x, y);
          if (d > local.distance) local = { x, y, distance: d };
        }
      left = local.x - dx;
      right = local.x + dx;
      bottom = local.y - dy;
      top = local.y + dy;
    }
    if (local.distance > best.distance) best = { ...local, x: local.x / scale };
  }
  return [best.y, best.x];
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
  const { lang, t } = useLang();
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
  const [islandView, setIslandView] = useState(false);
  const mainlandRef = useRef<LeafletNS.FeatureGroup | null>(null);
  const layersRef = useRef(new Map<string, LeafletNS.GeoJSON>());
  const style = (pressed: boolean, hovered = false) => {
    const tokens = getComputedStyle(document.documentElement);
    return {
      color: tokens.getPropertyValue("--primary-active").trim(),
      fillColor: tokens.getPropertyValue("--primary").trim(),
      opacity: 1,
      weight: pressed ? 2.5 : 1.5,
      fillOpacity: pressed ? 0.5 : hovered ? 0.32 : 0.22,
    };
  };
  useEffect(() => {
    if (!open || !map || mapRef.current !== map || !data) return;
    const group = L.layerGroup().addTo(map);
    const mainland = L.featureGroup();
    mainlandRef.current = mainland;
    setIslandView(false);
    const labels: {
      marker: LeafletNS.Marker;
      point: [number, number];
      polygon: LeafletNS.GeoJSON;
      text: HTMLElement;
    }[] = [];
    for (const feature of data.features) {
      const { id } = feature.properties;
      const name =
        lang === "en" ? feature.properties.name_en : feature.properties.name_ja;
      const polygon = L.geoJSON(feature, {
        interactive: true,
        style: style(selectedRef.current.includes(id)),
        onEachFeature: (_, layer) =>
          layer.on({
            click: () => toggle(id),
            mouseover: () => {
              if (window.matchMedia("(hover: hover)").matches)
                polygon.setStyle(style(selectedRef.current.includes(id), true));
            },
            mouseout: () => polygon.setStyle(style(selectedRef.current.includes(id))),
          }),
      }).addTo(group);
      layersRef.current.set(id, polygon);
      if (id !== "tobishima") mainland.addLayer(polygon);
      const text = document.createElement("span");
      text.className = "area-map-label";
      text.style.pointerEvents = "none";
      text.textContent = lang === "en" ? name : (SHORT_NAMES[id] ?? name);
      text.setAttribute("aria-label", name);
      const point = interiorPoint(feature.geometry);
      const marker = L.marker(point, {
        icon: L.divIcon({
          html: text,
          className: "area-map-marker",
          iconSize: [0, 0],
          iconAnchor: [0, 0],
        }),
        keyboard: false,
        interactive: false,
      }).addTo(group);
      labels.push({ marker, point, polygon, text });
    }
    map.fitBounds(mainland.getBounds(), { padding: [12, 12], animate: false });
    const arrange = () => {
      for (const label of labels) {
        label.marker.setLatLng(label.point);
        const bounds = label.polygon.getBounds();
        const nw = map.latLngToContainerPoint(bounds.getNorthWest());
        const se = map.latLngToContainerPoint(bounds.getSouthEast());
        label.text.hidden = Math.abs(se.x - nw.x) < 70 || Math.abs(se.y - nw.y) < 28;
      }
    };
    arrange();
    map.on("zoom move zoomend moveend", arrange);
    const observer = new ResizeObserver(() => {
      map.invalidateSize();
      arrange();
    });
    observer.observe(map.getContainer());
    const themeObserver = new MutationObserver(() => {
      for (const [id, layer] of layersRef.current)
        layer.setStyle(style(selectedRef.current.includes(id)));
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "style", "data-theme"],
    });
    return () => {
      map.off("zoom move zoomend moveend", arrange);
      observer.disconnect();
      themeObserver.disconnect();
      group.remove();
      mainlandRef.current = null;
      layersRef.current.clear();
    };
  }, [map, data, lang, open]);
  useEffect(() => {
    for (const [id, layer] of layersRef.current)
      layer.setStyle(style(selected.includes(id)));
  }, [selected]);
  return (
    <BottomSheet open={open} title={t("area.map_title")} tall onClose={onClose}>
      <div className="relative">
        <Suspense fallback={<p role="status">{t("area.loading")}</p>}>
          <PlanMap
            points={EMPTY_POINTS}
            showRoute={false}
            className="plan-map area-selection-map w-full"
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
            const target = islandView
              ? mainlandRef.current
              : layersRef.current.get("tobishima");
            if (target && mapRef.current) {
              mapRef.current.fitBounds(target.getBounds(), { padding: [12, 12] });
              setIslandView(!islandView);
            }
          }}
        >
          {t(islandView ? "area.whole" : "area.island")}
        </button>
      </div>
      {error && (
        <p role="alert">{t("area.error")}</p>
      )}
      {!data && !error && <p role="status">{t("area.loading")}</p>}
      <p className="text-sm">
        ©OpenStreetMap ·{" "}
        {data?.sources.map((source, i) => (
          <span key={source.url}>
            {i > 0 && " · "}
            <a href={source.url} target="_blank" rel="noreferrer" title={lang === "en" ? SOURCE_NAMES_EN[source.name] ?? source.name : source.name}>
              {lang === "en" ? SOURCE_NAMES_EN[source.name] ?? source.name : source.name.split(" ")[0]}
            </a>
          </span>
        ))}
      </p>
      <div className="area-map-toggles" role="group" aria-label={t("area.names")}>
        {data?.features.map(({ properties: { id, name_ja, name_en } }) => (
          <button
            type="button"
            key={id}
            className="area-map-toggle"
            aria-label={t(selected.includes(id) ? "area.remove" : "area.select", { name: lang === "en" ? name_en : name_ja })}
            aria-pressed={selected.includes(id)}
            onClick={() => toggle(id)}
          >
            {lang === "en" ? name_en : name_ja}
          </button>
        ))}
      </div>
      <button
        type="button"
        className="min-h-11 w-full rounded-full bg-primary text-primary-foreground p-3"
        onClick={() => onApply(selected)}
      >
        {t(selected.length ? "area.apply" : "area.any")}
      </button>
    </BottomSheet>
  );
}
