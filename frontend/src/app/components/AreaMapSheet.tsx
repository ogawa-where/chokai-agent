// エリアを地図の境界から選ぶシート
import { Suspense, useEffect, useRef, useState } from "react";
import * as LeafletNS from "leaflet";
import type { FeatureCollection, Geometry } from "geojson";
import PlanMap from "./LazyPlanMap";
import { interiorPoint } from "../lib/interiorPoint";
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
  // 開くたびに親の初期値へ戻す。initial は既定の [] が毎回作り直されるので依存に入れず、最新の値を ref から読む
  const initialRef = useRef(initial);
  initialRef.current = initial;
  useEffect(() => {
    if (open) setSelected(initialRef.current);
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
    const layers = layersRef.current;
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
      layers.clear();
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
