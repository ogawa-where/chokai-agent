// エリア選択の地図に、境界のポリゴンと名前の札を描く。
import * as LeafletNS from "leaflet";
import type { FeatureCollection, Geometry } from "geojson";
import type { MutableRefObject } from "react";
import { interiorPoint } from "../../lib/interiorPoint";

const L: typeof LeafletNS = (LeafletNS as unknown as { default?: typeof LeafletNS }).default ?? LeafletNS;
type Properties = { id: string; name_ja: string; name_en: string };
export type Boundaries = FeatureCollection<Geometry, Properties> & {
  sources: { name: string; url: string }[];
};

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

// 選択・ホバーの状態に応じた、ポリゴンの塗りと線の見た目（色は CSS の変数から読む）。
export function areaStyle(pressed: boolean, hovered = false) {
  const tokens = getComputedStyle(document.documentElement);
  return {
    color: tokens.getPropertyValue("--primary-active").trim(),
    fillColor: tokens.getPropertyValue("--primary").trim(),
    opacity: 1,
    weight: pressed ? 2.5 : 1.5,
    fillOpacity: pressed ? 0.5 : hovered ? 0.32 : 0.22,
  };
}

// 境界と名前の札を地図に描き、その後始末の関数を返す。
export function drawAreaLayers(
  map: LeafletNS.Map,
  data: Boundaries,
  lang: string,
  refs: {
    selectedRef: MutableRefObject<string[]>;
    mainlandRef: MutableRefObject<LeafletNS.FeatureGroup | null>;
    layersRef: MutableRefObject<Map<string, LeafletNS.GeoJSON>>;
  },
  toggle: (id: string) => void,
  setIslandView: (value: boolean) => void,
): () => void {
  const { selectedRef, mainlandRef, layersRef } = refs;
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
    const name = lang === "en" ? feature.properties.name_en : feature.properties.name_ja;
    const polygon = L.geoJSON(feature, {
      interactive: true,
      style: areaStyle(selectedRef.current.includes(id)),
      onEachFeature: (_, layer) =>
        layer.on({
          click: () => toggle(id),
          mouseover: () => {
            if (window.matchMedia("(hover: hover)").matches)
              polygon.setStyle(areaStyle(selectedRef.current.includes(id), true));
          },
          mouseout: () => polygon.setStyle(areaStyle(selectedRef.current.includes(id))),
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
    for (const [id, layer] of layersRef.current) layer.setStyle(areaStyle(selectedRef.current.includes(id)));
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
}
