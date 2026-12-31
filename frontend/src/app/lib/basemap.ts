// 背景だけをベクトル地図にする。ピン・経路・操作は Leaflet に任せる。
import type * as L from "leaflet";
import type { StyleSpecification, ExpressionSpecification, Map as MaplibreMap } from "maplibre-gl";
import type { Lang } from "./i18n";

export const OFM_STYLE_URL = "https://tiles.openfreemap.org/styles/liberty";
export const STYLE_TIMEOUT_MS = 5000;
export const FIRST_RENDER_TIMEOUT_MS = 8000;
export const OFM_ATTRIBUTION =
  '<a href="https://openfreemap.org" target="_blank" rel="noopener noreferrer">OpenFreeMap</a> © <a href="https://www.openmaptiles.org/" target="_blank" rel="noopener noreferrer">OpenMapTiles</a>';

function containsName(value: unknown): boolean {
  if (typeof value === "string") return value.includes("name");
  return Array.isArray(value) && value.some(containsName);
}

export function localizeStyle(style: StyleSpecification, lang: Lang): StyleSpecification {
  const result = structuredClone(style);
  for (const layer of result.layers) {
    if (layer.type !== "symbol" || !layer.layout) continue;
    const field = layer.layout["text-field"];
    if (containsName(field)) {
      layer.layout["text-field"] = [
        "coalesce",
        ...(lang === "ja" ? ["name:ja", "name"] : ["name:en", "name:latin", "name"]).map((name) => ["get", name]),
      ] as ExpressionSpecification;
    } else if (JSON.stringify(field) === JSON.stringify(["to-string", ["get", "ref"]])) {
      // 同じ let の中の束縛は互いに見えないので、入れ子にする。
      layer.layout["text-field"] = [
        "let",
        "ref",
        ["to-string", ["get", "ref"]],
        [
          "let",
          "end",
          ["index-of", ";", ["var", "ref"]],
          ["case", [">=", ["var", "end"], 0], ["slice", ["var", "ref"], 0, ["var", "end"]], ["var", "ref"]],
        ],
      ];
    }
  }
  return result;
}

export function webglAvailable(): boolean {
  // jsdom には WebGL がなく、getContext 自体が未実装。
  if (
    typeof window === "undefined" ||
    (typeof WebGLRenderingContext === "undefined" && typeof WebGL2RenderingContext === "undefined")
  )
    return false;
  try {
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
    return Boolean(gl);
  } catch {
    return false;
  }
}

export interface ObstaclePoint {
  lat: number;
  lon: number;
}
export interface VectorBasemap {
  layer: L.Layer;
  remove: () => void;
  setObstacles: (points: ObstaclePoint[]) => void;
}

const OBSTACLE_SOURCE = "pin-obstacles";
const OBSTACLE_IMAGE = "pin-obstacle";
// ピン（番号の札・出発の札）が覆う範囲。ここに重なる地名は描かない（透明な記号で衝突判定に参加する）。
const OBSTACLE_W = 64;
const OBSTACLE_H = 56;

// 地名を避けさせたい点の GeoJSON。
function obstacleCollection(points: ObstaclePoint[]) {
  return {
    type: "FeatureCollection",
    features: points.map((p) => ({
      type: "Feature",
      properties: {},
      geometry: { type: "Point", coordinates: [p.lon, p.lat] },
    })),
  };
}

// 地名の重なりを避けるための、透明な記号の層を足す。
function addObstacleLayer(libre: MaplibreMap) {
  libre.addImage(OBSTACLE_IMAGE, {
    width: OBSTACLE_W,
    height: OBSTACLE_H,
    data: new Uint8Array(OBSTACLE_W * OBSTACLE_H * 4),
  });
  libre.addSource(OBSTACLE_SOURCE, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  // 最後に足した層は最初に配置される＝地名より優先される。自分は必ず置き、ほかを避けさせる。
  libre.addLayer({
    id: OBSTACLE_SOURCE,
    type: "symbol",
    source: OBSTACLE_SOURCE,
    layout: {
      "icon-image": OBSTACLE_IMAGE,
      "icon-allow-overlap": true,
      "icon-ignore-placement": false,
      "icon-anchor": "center",
      "icon-offset": [0, -14],
    },
  });
}

export async function loadVectorBasemap(
  map: L.Map,
  lang: Lang,
  options: { signal?: AbortSignal; onFailure?: () => void } = {},
): Promise<VectorBasemap | null> {
  let remove: (() => void) | undefined;
  try {
    const response = await fetch(OFM_STYLE_URL, { signal: AbortSignal.timeout(STYLE_TIMEOUT_MS) });
    if (!response.ok || options.signal?.aborted) return null;
    const style = localizeStyle(await response.json(), lang);
    const [gl, plugin, worker] = await Promise.all([
      import("maplibre-gl"),
      import("@maplibre/maplibre-gl-leaflet"),
      import("maplibre-gl/dist/maplibre-gl-worker.mjs?url"),
      import("maplibre-gl/dist/maplibre-gl.css"),
    ]);
    if (options.signal?.aborted) return null;
    gl.setWorkerUrl(worker.default);
    // プラグイン側の出典収集を止め、Leaflet に明示した出典だけを出す。
    const layer = plugin.maplibreGL({ style, interactive: false, attributionControl: false });
    let removed = false;
    let loaded = false;
    let obstacles: ObstaclePoint[] = [];
    const sendObstacles = () => {
      const source = libre.getSource?.(OBSTACLE_SOURCE) as { setData?: (d: unknown) => void } | undefined;
      source?.setData?.(obstacleCollection(obstacles));
    };
    let settle: (value: VectorBasemap | null) => void = () => {};
    // addTo などが同期で失敗すると、タイマーを張る前に remove() が走る。const にすると未初期化の参照で落ちる。
    // eslint-disable-next-line prefer-const
    let timer: ReturnType<typeof setTimeout> | undefined;
    const fail = () => {
      if (removed) return;
      remove?.();
      settle(null);
      if (loaded && !options.signal?.aborted) options.onFailure?.();
    };
    remove = () => {
      if (removed) return;
      removed = true;
      clearTimeout(timer);
      options.signal?.removeEventListener("abort", fail);
      layer.remove();
      map.attributionControl.removeAttribution(OFM_ATTRIBUTION);
    };
    // 初期描画まで透明にして、途中の灰色の背景を見せない。
    layer.addTo(map);
    layer.getContainer().style.opacity = "0";
    const libre = layer.getMaplibreMap();
    const ready = new Promise<VectorBasemap | null>((resolve) => {
      settle = resolve;
    });
    libre.on("error", () => {
      if (!loaded) fail();
    });
    libre.on("webglcontextlost", fail);
    libre.once("load", () => {
      if (removed) return;
      loaded = true;
      clearTimeout(timer);
      try {
        addObstacleLayer(libre);
        sendObstacles();
      } catch {
        /* 地名の重なり回避だけが効かなくなる。地図は出す */
      }
      layer.getContainer().style.opacity = "1";
      map.attributionControl.addAttribution(OFM_ATTRIBUTION);
      settle({
        layer,
        remove: remove!,
        setObstacles: (points) => {
          obstacles = points;
          if (loaded && !removed) sendObstacles();
        },
      });
    });
    timer = setTimeout(fail, FIRST_RENDER_TIMEOUT_MS);
    options.signal?.addEventListener("abort", fail, { once: true });
    return await ready;
  } catch {
    remove?.();
    return null;
  }
}
