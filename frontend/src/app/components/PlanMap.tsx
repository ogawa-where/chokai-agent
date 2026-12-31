// プランの地図。Leaflet 1.9.4 を useEffect で直接使う薄い部品（react-leaflet 5 は React 19 が必要）
// PlanPanel から React.lazy で読み込み、会話だけの利用者には Leaflet を読ませない
// 背景は OpenFreeMap（失敗時は国土地理院の淡色地図）。番号つきピンを順に直線で結ぶ（移動の経路ではない＝線は目安）。出典は右下に表示し、情報ボタンで開閉する
// 選んだ区間だけに分数・距離の札を出す。取得できない区間は点線と目安で補う
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { LocateFixed, LocateOff } from "lucide-react";
import type * as LeafletNS from "leaflet";
import "leaflet/dist/leaflet.css";

import { useLang } from "../lib/i18n";
import type { TimelineLeg } from "../lib/timeline";
import type { LatLon, RouteLeg } from "../lib/plan";
import type { ObstaclePoint, VectorBasemap } from "../lib/basemap";
import type { MapPoint } from "../lib/pinGroups";
import { MapNotes } from "./map/MapNotes";
import { drawPlanLayers } from "./map/drawPlanLayers";
import { mountBasemap } from "./map/mountBasemap";
import { mountMap } from "./map/mountMap";
import { MAP_PAD_TOP_LEFT } from "./map/pinIcons";
import { drawPins, focusPin, highlightPins } from "./map/pinLayer";
import { watchLocation } from "./map/watchLocation";

export type { MapPoint } from "../lib/pinGroups";

interface PlanMapProps {
  onMapReady?: (map: LeafletNS.Map) => () => void;
  autoLocate?: boolean;
  showRoute?: boolean;
  selectedLeg?: TimelineLeg | null;
  /** 行程と共通の所要分。区間の両端の番号で対応づける */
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
  /** 道なりの区間。あれば直線を消してこれを描く。 */
  legs?: RouteLeg[];
  /** 出発点（番号なしの「出発」ピン）。 */
  origin?: LatLon | null;
  /** 出発点をタップで選んでいる間 true（十字のカーソル）。 */
  pickingOrigin?: boolean;
  /** pickingOrigin の間に地図がタップされた点。 */
  onPickOrigin?: (p: LatLon) => void;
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
  // 地図を作る effect（1 回だけ）が使う、最新の onMapReady と t（言語が変わると t は変わる）
  const onMapReadyRef = useRef(onMapReady);
  onMapReadyRef.current = onMapReady;
  const tRef = useRef(t);
  tRef.current = t;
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
  // 遠い出発点が初期の表示範囲から外れているとき、全体を表示するための範囲。
  const wholeBoundsRef = useRef<LeafletNS.LatLngBounds | null>(null);
  const [originOutside, setOriginOutside] = useState(false);
  // 背景地図（国土地理院の代替も）が読み込めないとき。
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
  useEffect(
    () =>
      mountMap({
        containerRef,
        mapRef,
        layerRef,
        markersRef,
        basemapCleanupRef,
        onMapReadyRef,
        tRef,
        clearRef,
        pickRef,
        setZoomContainer,
      }),
    [],
  );

  // 言語変更時は背景だけ作り直す。古い非同期処理は地図へ層を足さない。
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    return mountBasemap(map, lang, t, {
      containerRef,
      basemapCleanupRef,
      basemapRef,
      obstaclesRef,
      tileLayerRef,
      setTilesFailed,
    });
  }, [lang, t]); // t は lang が変わるときだけ変わる（useLang の useCallback）

  // 出発点を選んでいる間の印（十字のカーソル）。className に混ぜると React が class 属性を
  // 書き直して Leaflet の leaflet-container などを消し、タイルが出なくなるので、節に直接付け外しする。
  useEffect(() => {
    containerRef.current?.classList.toggle("is-picking", pickingOrigin);
  }, [pickingOrigin]);

  // ピンと線（点が変わったときだけ作り直す）。
  // 座標は数千点になりうるので、legs が変わったときだけ計算する。
  const legsKey = useMemo(
    () =>
      (legs ?? [])
        .map(
          (l) =>
            `${l.from_no}>${l.to_no}:${l.profile}:${l.duration_s}:${l.distance_m}:${JSON.stringify(l.geometry.coordinates)}`,
        )
        .join("|"),
    [legs],
  );
  const originKey = origin ? `${origin.lat},${origin.lon}` : "";
  const originLat = origin?.lat;
  const originLon = origin?.lon;
  const key =
    points.map((p) => `${p.no}:${p.lunch}:${p.lat},${p.lon}:${p.title}:${p.label}`).join("|") +
    `#${planLegs.map((l) => `${l.from_no}>${l.to_no}:${l.minutes}`).join("|")}#${showRoute}#${legsKey}#${originKey}#${lang}#${selectedLeg?.from_no}:${selectedLeg?.to_no}#${destination?.lat},${destination?.lon}`;
  // ピンの下の地名が半分隠れないよう、ピンの位置を地図の地名の衝突判定に伝える。
  useEffect(() => {
    obstaclesRef.current = [...points, ...(origin ? [origin] : []), ...(destination ? [destination] : [])].map((p) => ({
      lat: p.lat,
      lon: p.lon,
    }));
    basemapRef.current?.setObstacles?.(obstaclesRef.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 点・出発・到着の中身は key が代表する
  }, [key]);

  useEffect(() => {
    drawPlanLayers(
      { points, legs, showRoute, selectedLeg, planLegs, origin, destination, activeNo, t },
      { mapRef, layerRef, markersRef, terminalMarkersRef, pinNosRef, wholeBoundsRef, setOriginOutside },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 点の中身は key が代表する
  }, [key]);

  // 位置はこの地図の層だけに保持し、プランや通信には渡さない。
  const locationBoundsRef = useRef({ points, origin, destination, legs });
  locationBoundsRef.current = { points, origin, destination, legs };
  // 点の中身を key が代表する effect（強調・フォーカス）が、依存に入れずに最新の値を読むための ref
  const latestRef = useRef({ points, origin, destination, selectedLeg, activeNo });
  latestRef.current = { points, origin, destination, selectedLeg, activeNo };
  useEffect(
    () => watchLocation(locating, { mapRef, manualLocateRef, locationBoundsRef, setLocationError, setLocating }),
    [locating],
  );

  // 出発点が見えるところまで動かしたら、「全体を表示」は出さない。
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !originOutside || originLat === undefined || originLon === undefined) return;
    const check = () => {
      const bounds = map.getBounds?.();
      if (bounds?.contains([originLat, originLon])) setOriginOutside(false);
    };
    map.on("moveend", check);
    return () => {
      map.off("moveend", check);
    };
  }, [originOutside, originLat, originLon]);

  const showWhole = () => {
    const bounds = wholeBoundsRef.current;
    setOriginOutside(false);
    if (!bounds) return;
    mapRef.current?.fitBounds(bounds, {
      paddingTopLeft: MAP_PAD_TOP_LEFT,
      paddingBottomRight: [36, 36],
      maxZoom: 15,
      animate: !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
    });
  };

  const retryTiles = () => {
    setTilesFailed(false);
    tileLayerRef.current?.redraw?.();
  };

  useEffect(
    () =>
      drawPins(
        { points, origin, selectedNo, selectedLeg },
        { containerRef, mapRef, markersRef, pinNosRef, pendingFocusRef, focusRef, onSelectRef },
      ),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 点の中身は key が代表する
    [key, selectedNo],
  );

  useEffect(() => {
    highlightPins(latestRef.current, selectedNo, focus?.seq, { containerRef, terminalMarkersRef, pinNosRef });
  }, [selectedNo, focus?.seq, key]);

  useEffect(() => {
    focusPin(latestRef.current, focus, { mapRef, markersRef, previousFocus });
  }, [focus, key]);

  return (
    <div ref={containerRef} data-testid="plan-map" role="region" aria-label={t("map.aria")} className={className}>
      {zoomContainer &&
        createPortal(
          <button
            type="button"
            className="plan-map-locate"
            aria-label={t(locating ? "map.hide_location" : "map.show_location")}
            aria-pressed={locating}
            onClick={(event) => {
              event.stopPropagation();
              autoAttempted.current = true;
              manualLocateRef.current = true;
              setLocationError(false);
              setLocating((value) => !value);
            }}
          >
            {locating ? <LocateFixed size={20} aria-hidden="true" /> : <LocateOff size={20} aria-hidden="true" />}
          </button>,
          zoomContainer,
        )}
      {(originOutside || tilesFailed || locationError) && (
        <MapNotes
          originOutside={originOutside}
          tilesFailed={tilesFailed}
          locationError={locationError}
          onRetryTiles={retryTiles}
          onShowWhole={showWhole}
        />
      )}
    </div>
  );
}
