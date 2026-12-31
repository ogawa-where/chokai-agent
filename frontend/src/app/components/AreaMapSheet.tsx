// エリアを地図の境界から選ぶシート
import { Suspense, useEffect, useRef, useState } from "react";
import type * as LeafletNS from "leaflet";
import PlanMap from "./LazyPlanMap";
import { areaStyle, drawAreaLayers, type Boundaries } from "./area/areaMapLayers";
import { AreaSourcesLine, AreaToggles } from "./area/AreaMapParts";
import { BottomSheet } from "./BottomSheet";
import { API_BASE } from "../lib/api";
import { useLang } from "../lib/i18n";

const EMPTY_POINTS: [] = [];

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
        if (value?.type !== "FeatureCollection" || !Array.isArray(value.features) || !Array.isArray(value.sources))
          throw new Error("invalid boundaries");
        setData(value);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, [open]);
  const toggle = (id: string) => setSelected((old) => (old.includes(id) ? old.filter((a) => a !== id) : [...old, id]));
  const selectedRef = useRef(selected);
  selectedRef.current = selected;
  const [islandView, setIslandView] = useState(false);
  const mainlandRef = useRef<LeafletNS.FeatureGroup | null>(null);
  const layersRef = useRef(new Map<string, LeafletNS.GeoJSON>());
  useEffect(() => {
    if (!open || !map || mapRef.current !== map || !data) return;
    return drawAreaLayers(map, data, lang, { selectedRef, mainlandRef, layersRef }, toggle, setIslandView);
  }, [map, data, lang, open]);
  useEffect(() => {
    for (const [id, layer] of layersRef.current) layer.setStyle(areaStyle(selected.includes(id)));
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
            const target = islandView ? mainlandRef.current : layersRef.current.get("tobishima");
            if (target && mapRef.current) {
              mapRef.current.fitBounds(target.getBounds(), { padding: [12, 12] });
              setIslandView(!islandView);
            }
          }}
        >
          {t(islandView ? "area.whole" : "area.island")}
        </button>
      </div>
      {error && <p role="alert">{t("area.error")}</p>}
      {!data && !error && <p role="status">{t("area.loading")}</p>}
      <AreaSourcesLine sources={data?.sources} lang={lang} />
      <AreaToggles features={data?.features} selected={selected} lang={lang} toggle={toggle} />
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
