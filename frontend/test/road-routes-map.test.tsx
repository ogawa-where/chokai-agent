// ルート検索の画面。
// - lib/route.ts: postRoute の本文、getOrigins、getCurrentPosition が null になる場合
// - PlanPanel の「ルートを出す」: 現在地が使えなければタップに切り替える／道なりの線と区間ラベル／
//   取れなければ直線のまま注記／道の駅の既定は先頭
// Leaflet は jsdom で動かないので、描いた線・ラベル・地図のクリックを記録する偽物に差し替える。
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import okFixture from "./fixtures/plan_ok.json";
import { PlanPanel, type PlanControls } from "../src/app/components/PlanPanel";

import type { PlanPayload, RoutePayload } from "../src/app/lib/plan";
import { setCurrentLang } from "../src/app/lib/i18n";
import { conditionRow, openConditionList } from "./helpers/conditions";
import { timelineLegs } from "../src/app/lib/timeline";

const basemap = vi.hoisted(() => ({ webglAvailable: vi.fn(() => false), loadVectorBasemap: vi.fn() }));
vi.mock("../src/app/lib/basemap", () => basemap);
import PlanMap from "../src/app/components/PlanMap";

const leaflet = vi.hoisted(() => {
  type Line = { latlngs: unknown; opts: { dashArray?: string }; tooltip?: string };
  const drawn = { lines: [] as Line[], markers: [] as { title: string }[] };
  const mapHandlers = new Map<string, (e: unknown) => void>();
  const map = {
    latLngToContainerPoint: ([lat, lon]: [number, number]) => ({ x: lon * 10000, y: -lat * 10000 }),
    project: ([lat, lon]: [number, number]) => ({ x: lon * 10000, y: -lat * 10000 }),
    attributionControl: { setPrefix: vi.fn(), addAttribution: vi.fn() },
    setView: vi.fn(),
    fitBounds: vi.fn(),
    getZoom: vi.fn(() => 12),
    getBoundsZoom: vi.fn(() => 12),
    panTo: vi.fn(),
    invalidateSize: vi.fn(),
    remove: vi.fn(),
    on: vi.fn((ev: string, fn: (e: unknown) => void) => {
      mapHandlers.set(ev, fn);
      return map;
    }),
    off: vi.fn(),
  };
  let layerCount = 0;
  const pinLayer = { addTo: () => pinLayer, clearLayers: vi.fn(), remove: vi.fn() };
  const layer = {
    addTo: () => layer,
    clearLayers: vi.fn(() => {
      drawn.lines = [];
      drawn.markers = [];
    }),
  };
  const api = {
    // 本物の Leaflet と同じく、地図を作った節に自分のクラスを足す（React に消されないことを確かめる）
    DomEvent: { stopPropagation: vi.fn() },
    map: vi.fn((el: HTMLElement) => {
      layerCount = 0;
      el.classList.add("leaflet-container", "leaflet-touch");
      return map;
    }),
    tileLayer: vi.fn(() => ({ addTo: () => undefined })),
    layerGroup: vi.fn(() => (layerCount++ === 0 ? layer : pinLayer)),
    divIcon: vi.fn((o: { html: string }) => o),
    latLng: vi.fn((lat: number, lon: number) => ({ lat, lng: lon })),
    latLngBounds: vi.fn((x: unknown) => x),
    polyline: vi.fn((latlngs: unknown, opts: { dashArray?: string }) => {
      const rec: Line = { latlngs, opts };
      const pl = {
        bindTooltip: (text: string) => {
          rec.tooltip = text;
          return pl;
        },
        addTo: () => {
          drawn.lines.push(rec);
          return pl;
        },
      };
      return pl;
    }),
    marker: vi.fn((_latlng: unknown, opts: { title: string }) => {
      const element = document.createElement("button");
      const handlers = new Map<string, (event?: unknown) => void>();
      const m = {
        on: (name: string, handler: (event?: unknown) => void) => {
          handlers.set(name, handler);
          return m;
        },
        fire: (name: string, event?: unknown) => handlers.get(name)?.(event),
        getElement: () => element,
        addTo: () => {
          drawn.markers.push({ title: opts.title });
          return m;
        },
        setIcon: vi.fn(),
        setOpacity: vi.fn(),
        setZIndexOffset: vi.fn(),
        getLatLng: () => ({ lat: 0, lng: 0 }),
      };
      return m;
    }),
  };
  return { api, drawn, map, mapHandlers };
});

vi.mock("leaflet", () => ({ ...leaflet.api, default: leaflet.api }));
vi.mock("leaflet/dist/leaflet.css", () => ({}));

const OK = okFixture as unknown as PlanPayload;
OK.plan_state = {
  ...OK.plan_state,
  origin: {
    kind: "station" as const,
    ref: "ORG-0001",
    label: "道の駅象潟",
    lat: 39.2,
    lon: 139.9,
    status: "confirmed" as const,
    return_trip: true,
  },
};

const ORIGINS = [
  {
    id: "ORG-0001",
    label: "道の駅象潟「ねむの丘」",
    lat: 39.220182,
    lon: 139.900623,
    kind: "michinoeki",
  },
  {
    id: "ORG-0002",
    label: "道の駅鳥海「ふらっと」",
    lat: 39.0,
    lon: 139.86,
    kind: "michinoeki",
  },
];
const LEGS: RoutePayload = {
  legs: [
    {
      from_no: 0,
      to_no: 1,
      geometry: {
        type: "LineString",
        coordinates: [
          [139.9, 39.2],
          [139.88, 39.07],
        ],
      },
      distance_m: 15000,
      duration_s: 900,
    },
    {
      from_no: 1,
      to_no: 2,
      geometry: {
        type: "LineString",
        coordinates: [
          [139.88, 39.07],
          [139.95, 39.16],
        ],
      },
      distance_m: 12000,
      duration_s: 640,
    },
  ],
  origin: { lat: 39.2, lon: 139.9 },
  error: null,
};

function controls(plan: PlanPayload): PlanControls {
  return {
    plan,
    busy: false,
    error: null,
    onAction: vi.fn(),
  };
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** /route/origins と POST /route に答える fetch。POST の本文を記録する。 */
function stubFetch(route: RoutePayload = LEGS) {
  const posts: unknown[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/route/origins")) return jsonResponse(ORIGINS);
    if (url.endsWith("/route") && init?.method === "POST") {
      posts.push(JSON.parse(String(init.body)));
      return jsonResponse(route);
    }
    return jsonResponse({ detail: "not found" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, posts };
}

function setGeolocation(geo: unknown, secure = true) {
  Object.defineProperty(window, "isSecureContext", { value: secure, configurable: true });
  Object.defineProperty(navigator, "geolocation", { value: geo, configurable: true });
}

const straightLines = () => leaflet.drawn.lines.filter((l) => l.opts.dashArray);
const routeLines = () => leaflet.drawn.lines.filter((l) => !l.opts.dashArray);

beforeEach(() => {
  leaflet.drawn.lines = [];
  leaflet.drawn.markers = [];
  leaflet.mapHandlers.clear();
  leaflet.map.fitBounds.mockClear();
  leaflet.map.getZoom.mockReset().mockReturnValue(12);
  leaflet.map.getBoundsZoom.mockReset().mockReturnValue(12);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  setGeolocation(undefined, false);
  setCurrentLang("ja");
});

// 表示中の線・ラベル・失敗時の補完を実際のパネルで確かめる。
it.each(["ja", "en"] as const)("%s：徒歩ラベルと長距離の注記は1行", async (lang) => {
  setCurrentLang(lang);
  const route: RoutePayload = {
    ...LEGS,
    origin: null,
    warnings: ["walk_long"],
    legs: [{ ...LEGS.legs[1]!, profile: "foot" }],
  };
  const { posts } = stubFetch(route);
  const plan = structuredClone(OK);
  plan.plan_state.conditions.has_car.value = false;
  render(<PlanPanel controls={controls(plan)} onClose={() => {}} conversationId={5} snapshotId={42} />);
  await waitFor(() => expect(routeLines()).toHaveLength(1));
  expect(posts[0]).toMatchObject({ origin: null, profile: "foot", trigger: "auto" });
  expect(routeLines()[0]!.tooltip).toBeUndefined();
  expect(
    screen.getAllByText(
      lang === "ja"
        ? "徒歩では遠い区間があります（車の利用を想定した行程です）"
        : "Some legs are long on foot; this plan assumes a car.",
    ),
  ).toHaveLength(1);
});
it("一部失敗は欠けた区間だけ点線", async () => {
  // 既存2点に3点目を足し、片方だけ成功させる。
  const { default: PlanMap } = await import("../src/app/components/PlanMap");
  render(
    <PlanMap
      points={[
        { no: 1, lat: 39.07, lon: 139.88, title: "a", label: "a" },
        { no: 2, lat: 39.16, lon: 139.95, title: "b", label: "b" },
        { no: 3, lat: 39.2, lon: 140, title: "c", label: "c" },
      ]}
      legs={[LEGS.legs[1]!]}
    />,
  );
  await waitFor(() => expect(routeLines()).toHaveLength(1));
  expect(straightLines()).toHaveLength(1);
});
it.each(["disabled", "failed"] as const)("%s：全区間が失敗しても点線と案内1行", async (code) => {
  stubFetch({ legs: [], origin: null, error: "fallback", error_code: code });
  render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    code === "disabled" ? "ルート検索は使えません" : "経路を取得できませんでした",
  );
  expect(screen.getAllByRole("alert")).toHaveLength(1);
  expect(straightLines()).toHaveLength(1);
  expect(routeLines()).toHaveLength(0);
});

it.each(["ja", "en"] as const)("%s：車の既存ラベルを保つ", async (lang) => {
  setCurrentLang(lang);
  stubFetch({ ...LEGS, origin: null, legs: [{ ...LEGS.legs[1]!, profile: "driving" }] });
  render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
  await waitFor(() => expect(routeLines()).toHaveLength(1));
  expect(routeLines()[0]!.tooltip).toBeUndefined();
  openConditionList();
  expect(screen.getByRole("radio", { name: lang === "ja" ? "車" : "Car" })).toHaveAttribute("aria-checked", "true");
});
it("出発点つきの部分成功でも欠けた出発区間を点線で補う", async () => {
  const { default: PlanMap } = await import("../src/app/components/PlanMap");
  render(
    <PlanMap
      origin={{ lat: 39.2, lon: 139.9 }}
      points={[
        { no: 1, lat: 39.07, lon: 139.88, title: "a", label: "a" },
        { no: 2, lat: 39.16, lon: 139.95, title: "b", label: "b" },
      ]}
      legs={[LEGS.legs[1]!]}
    />,
  );
  await waitFor(() => expect(routeLines()).toHaveLength(1));
  expect(straightLines()).toHaveLength(1);
  expect(straightLines()[0]!.latlngs).toEqual([
    { lat: 39.2, lng: 139.9 },
    { lat: 39.07, lng: 139.88 },
  ]);
});

// 広域になったときだけ、出発点と出発区間を除いて合わせ直す。
it.each([8, 12])("出発点を含む縮尺が %i のときの範囲合わせ", async (zoom) => {
  const { default: PlanMap } = await import("../src/app/components/PlanMap");
  leaflet.map.getBoundsZoom.mockReturnValueOnce(zoom);
  const points = [
    { no: 1, lat: 39.07, lon: 139.88, title: "a", label: "a" },
    { no: 2, lat: 39.16, lon: 139.95, title: "b", label: "b" },
  ];
  const interSlotLeg = {
    ...LEGS.legs[1]!,
    geometry: {
      ...LEGS.legs[1]!.geometry,
      coordinates: [
        [139.88, 39.07],
        [140, 39.1],
        [139.95, 39.16],
      ] as [number, number][],
    },
  };
  const pins = points.map(({ lat, lon }) => ({ lat, lng: lon }));
  const route = interSlotLeg.geometry.coordinates.map(([lng, lat]) => ({ lat, lng }));
  render(<PlanMap points={points} origin={LEGS.origin} legs={[LEGS.legs[0]!, interSlotLeg]} />);
  const options = { paddingTopLeft: [72, 64], paddingBottomRight: [36, 36], maxZoom: 15, animate: false };
  const all = [
    ...pins,
    ...LEGS.legs[0]!.geometry.coordinates.map(([lng, lat]) => ({ lat, lng })),
    ...route,
    { lat: 39.2, lng: 139.9 },
  ];
  // 合わせる前に全体の縮尺を getBoundsZoom で求め、広域（10 未満）なら行程だけに 1 回で合わせる
  expect(leaflet.map.getBoundsZoom).toHaveBeenCalledWith(all, false, expect.anything());
  expect(leaflet.map.fitBounds).toHaveBeenCalledTimes(1);
  expect(leaflet.map.fitBounds).toHaveBeenCalledWith(zoom < 10 ? [...pins, ...route] : all, options);
});

// WebGL の可否と非同期の背景切替を、既存の Leaflet の偽物で確かめる。
it("WebGL があればベクトル背景を読み、成功なら地理院を足さない", async () => {
  basemap.webglAvailable.mockReturnValue(true);
  const remove = vi.fn();
  basemap.loadVectorBasemap.mockResolvedValue({ layer: {}, remove });
  leaflet.api.tileLayer.mockClear();
  const view = render(<PlanMap points={[]} />);
  await waitFor(() => expect(basemap.loadVectorBasemap).toHaveBeenCalled());
  expect(leaflet.api.tileLayer).not.toHaveBeenCalled();
  view.unmount();
  expect(remove).toHaveBeenCalledOnce();
  basemap.webglAvailable.mockReturnValue(false);
});
it("ベクトル背景の失敗なら地理院の淡色地図と出典に戻る", async () => {
  basemap.webglAvailable.mockReturnValue(true);
  basemap.loadVectorBasemap.mockResolvedValue(null);
  leaflet.api.tileLayer.mockClear();
  render(<PlanMap points={[]} />);
  await waitFor(() =>
    expect(leaflet.api.tileLayer).toHaveBeenCalledWith(
      expect.stringContaining("cyberjapandata.gsi.go.jp/xyz/pale"),
      expect.objectContaining({ attribution: expect.stringContaining("地理院タイル") }),
    ),
  );
  basemap.webglAvailable.mockReturnValue(false);
});

it("言語変更時は背景だけを作り直し、古い層を先に外す", async () => {
  basemap.webglAvailable.mockReturnValue(true);
  const remove = vi.fn();
  basemap.loadVectorBasemap.mockClear();
  basemap.loadVectorBasemap.mockResolvedValue({ layer: {}, remove });
  const view = render(<PlanMap points={[]} />);
  await waitFor(() => expect(basemap.loadVectorBasemap).toHaveBeenCalledTimes(1));
  setCurrentLang("en");
  view.rerender(<PlanMap points={[]} />);
  await waitFor(() => expect(basemap.loadVectorBasemap).toHaveBeenCalledTimes(2));
  expect(remove).toHaveBeenCalledOnce();
  expect(basemap.loadVectorBasemap.mock.calls[1]![1]).toBe("en");
  view.unmount();
  basemap.webglAvailable.mockReturnValue(false);
});
it("破棄後に背景が返ってきても地図に残さない", async () => {
  basemap.webglAvailable.mockReturnValue(true);
  let resolve!: (value: { layer: object; remove: () => void }) => void;
  basemap.loadVectorBasemap.mockReturnValue(
    new Promise((done) => {
      resolve = done;
    }),
  );
  const remove = vi.fn();
  const view = render(<PlanMap points={[]} />);
  view.unmount();
  resolve({ layer: {}, remove });
  await waitFor(() => expect(remove).toHaveBeenCalledOnce());
  basemap.webglAvailable.mockReturnValue(false);
});

it("選択した区間だけ札と濃い線を出し、解除で札を消す", () => {
  const points = [
    { no: 1, lat: 39.1, lon: 140, title: "滝", label: "滝" },
    { no: 2, lat: 39.2, lon: 140.1, title: "森", label: "森" },
  ];
  const selected = { from_no: 0, to_no: 1, from: "出発", to: "滝", minutes: 45, label: "車で約45分" };
  const legs = [
    { ...LEGS.legs[0]!, from_no: 0, to_no: 1, duration_s: 2460, distance_m: 31000 },
    { ...LEGS.legs[1]!, from_no: 1, to_no: 2 },
  ];
  const { rerender } = render(
    <PlanMap points={points} origin={{ lat: 39, lon: 140 }} legs={legs} planLegs={[selected]} selectedLeg={selected} />,
  );
  expect(leaflet.drawn.lines.filter((l) => l.tooltip)).toHaveLength(1);
  expect(leaflet.drawn.lines[0]!.tooltip).toBe("車 約45分・31km");
  expect(leaflet.drawn.lines[1]!.opts).toMatchObject({ opacity: 0.25 });
  rerender(<PlanMap points={points} origin={{ lat: 39, lon: 140 }} legs={legs} />);
  expect(leaflet.drawn.lines.every((l) => !l.tooltip)).toBe(true);
});
it("帰着の経路が無いときは到着地へ点線と目安を出す", () => {
  render(
    <PlanMap
      points={[{ no: 1, lat: 39.1, lon: 140, title: "滝", label: "滝" }]}
      destination={{ lat: 39.2, lon: 140.1 }}
      selectedLeg={{ from_no: 1, to_no: 100, from: "滝", to: "到着地", minutes: 42, label: "車で約42分" }}
    />,
  );
  expect(leaflet.drawn.lines).toHaveLength(1);
  expect(leaflet.drawn.lines[0]!.opts).toMatchObject({ dashArray: "6 6", opacity: 0.85, weight: 5 });
  expect(leaflet.drawn.lines[0]!.tooltip).toBe("車で約42分（目安）");
});
it("動きを減らす設定では縮尺15への移動をアニメーションしない", () => {
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({ matches: true })),
  );
  render(
    <PlanMap
      points={[{ no: 1, lat: 39.1, lon: 140, title: "滝", label: "滝" }]}
      focus={{ no: 1, seq: 1 }}
      activeNo={1}
    />,
  );
  expect(leaflet.map.setView).toHaveBeenLastCalledWith(expect.anything(), 15, { animate: false });
  vi.unstubAllGlobals();
});

it("帰着の to_no=100 に道なりの線があればその形を使う", () => {
  const geometry: { type: string; coordinates: [number, number][] } = {
    type: "LineString",
    coordinates: [
      [140, 39.1],
      [140.04, 39.15],
      [140.1, 39.2],
    ],
  };
  render(
    <PlanMap
      points={[{ no: 1, lat: 39.1, lon: 140, title: "滝", label: "滝" }]}
      destination={{ lat: 39.2, lon: 140.1 }}
      legs={[{ from_no: 1, to_no: 100, geometry, duration_s: 1200, distance_m: 9000 }]}
      selectedLeg={{ from_no: 1, to_no: 100, from: "滝", to: "祓川登山口", minutes: 42, label: "車で約42分" }}
    />,
  );
  expect(leaflet.drawn.lines).toHaveLength(1);
  expect(leaflet.drawn.lines[0]!.latlngs).toEqual([
    [39.1, 140],
    [39.15, 140.04],
    [39.2, 140.1],
  ]);
  expect(leaflet.drawn.lines[0]!.opts.dashArray).toBeUndefined();
});

it("without a start the panel shows pins without routes or fallback lines", async () => {
  const { posts } = stubFetch(LEGS);
  const plan = { ...OK, plan_state: { ...OK.plan_state, origin: null, destination: null } };
  render(<PlanPanel controls={controls(plan)} onClose={() => {}} conversationId={5} snapshotId={42} />);
  await screen.findByTestId("plan-map");
  expect(leaflet.drawn.markers.length).toBeGreaterThan(0);
  expect(leaflet.drawn.lines).toHaveLength(0);
  expect(posts).toHaveLength(0);
  openConditionList();
  expect(conditionRow("origin")).toHaveTextContent("未選択");
  expect(leaflet.map.attributionControl.setPrefix).toHaveBeenCalledWith(false);
});

it.each(["foot", "driving"] as const)("%s rounds unmatched OSRM minutes up to five", (profile) => {
  const selected = { from_no: 1, to_no: 2, from: "a", to: "b", minutes: 60, label: "車で約60分" };
  render(
    <PlanMap
      points={[{ no: 1, lat: 39.1, lon: 140, title: "a", label: "a" }]}
      legs={[{ ...LEGS.legs[1]!, profile, duration_s: 241, distance_m: 2400 }]}
      planLegs={profile === "foot" ? [selected] : []}
      selectedLeg={selected}
    />,
  );
  expect(routeLines()[0]!.tooltip).toBe(`${profile === "foot" ? "徒歩" : "車"} 約5分・2.4km`);
});

it("uses the timeline band minutes for the departure highlight and refreshes them with the plan", async () => {
  setCurrentLang("ja");
  stubFetch({ ...LEGS, legs: [{ ...LEGS.legs[0]!, duration_s: 2460, distance_m: 2400 }] });
  const plan = structuredClone(OK);
  plan.departure = { label: "出発", time: "9:00", travel_minutes: 45, travel_estimated: false };
  const view = render(<PlanPanel controls={controls(plan)} onClose={() => {}} conversationId={5} snapshotId={99} />);
  await waitFor(() => expect(routeLines()).toHaveLength(1));
  const band = screen.getAllByTestId("timeline-leg")[0]!;
  expect(band).toHaveTextContent("車で約45分");
  fireEvent.click(band);
  expect(routeLines()[0]!.tooltip).toBe("車 約45分・2.4km");
  const updated = structuredClone(plan);
  updated.departure!.travel_minutes = 50;
  view.rerender(<PlanPanel controls={controls(updated)} onClose={() => {}} conversationId={5} snapshotId={99} />);
  expect(routeLines()[0]!.tooltip).toBe("車 約50分・2.4km");
});

it("matches every scheduled endpoint pair including lunch and return", () => {
  const plan = structuredClone(OK);
  plan.departure = { label: "出発", time: "9:00", travel_minutes: 45, travel_estimated: false };
  plan.return_leg = { label: "帰着", time: "17:00", travel_minutes: 35, travel_estimated: false };
  plan.slots[1]!.kind = "lunch";
  for (const slot of plan.slots) slot.travel_minutes = 25;
  const scheduled = timelineLegs(plan);
  expect(plan.slots.some((slot) => slot.kind === "lunch")).toBe(true);
  const points = plan.slots
    .filter((slot) => slot.kind === "activity" || slot.kind === "lunch")
    .map((slot) => ({ no: slot.no, lat: 39.1, lon: 140, title: slot.title, label: slot.title }));
  const legs = scheduled.map((leg) => ({ ...LEGS.legs[0]!, from_no: leg.from_no, to_no: leg.to_no, duration_s: 2460 }));
  const view = render(<PlanMap points={points} legs={legs} planLegs={scheduled} />);
  for (const selected of scheduled) {
    view.rerender(<PlanMap points={points} legs={legs} planLegs={scheduled} selectedLeg={selected} />);
    expect(routeLines().find((line) => line.tooltip)?.tooltip).toBe(`車 約${selected.minutes}分・15km`);
  }
});
it("uses fallback for a changed drawn origin while retaining internal plan minutes", async () => {
  setCurrentLang("ja");
  stubFetch({ ...LEGS, origin: { lat: 38, lon: 139 }, legs: [{ ...LEGS.legs[0]!, duration_s: 241 }] });
  const plan = structuredClone(OK);
  plan.departure = { label: "出発", time: "9:00", travel_minutes: 45, travel_estimated: false };
  render(<PlanPanel controls={controls(plan)} onClose={() => {}} conversationId={5} snapshotId={101} />);
  await waitFor(() => expect(routeLines()).toHaveLength(1));
  fireEvent.click(screen.getAllByTestId("timeline-leg")[0]!);
  expect(routeLines()[0]!.tooltip).toBe("車 約5分・15km");
});

it("shows lunch visit numbers, including shared pins in visit order", async () => {
  setCurrentLang("ja");
  render(
    <PlanMap
      points={[
        { no: 3, lat: 39, lon: 140, title: "Evening", label: "Evening" },
        { no: 2, lat: 39.1, lon: 140, title: "Lunch", label: "Lunch", lunch: true },
        { no: 1, lat: 39, lon: 140, title: "Morning", label: "Morning" },
      ]}
      activeNo={2}
    />,
  );
  await waitFor(() => expect(leaflet.drawn.markers.some((m) => m.title === "2 Lunch（Lunch）")).toBe(true));
  expect(leaflet.drawn.markers.some((m) => m.title === "1 Morning、3 Evening（Morning）")).toBe(true);
  expect(leaflet.api.divIcon.mock.calls.some(([o]) => o.html.includes(">2</span>"))).toBe(true);
  expect(leaflet.api.divIcon.mock.calls.some(([o]) => o.html.includes(">昼</span>"))).toBe(false);
});

it("重なるピンのクリックと Space は最初の番号を選ぶ", () => {
  const onSelect = vi.fn();
  render(
    <PlanMap
      points={[
        { no: 1, lat: 39.2, lon: 140, title: "最初", label: "同じ場所" },
        { no: 3, lat: 39.2, lon: 140, title: "次", label: "同じ場所" },
      ]}
      onSelect={onSelect}
    />,
  );
  expect(leaflet.api.marker).toHaveBeenLastCalledWith([39.2, 140], expect.objectContaining({ keyboard: false }));
  const marker = leaflet.api.marker.mock.results.at(-1)!.value;
  // Enter は Leaflet が click に変換する。Space も同じ click に渡す。
  marker.fire("click");
  expect(onSelect).toHaveBeenLastCalledWith(1);
  onSelect.mockClear();
  const event = new KeyboardEvent("keydown", { key: " ", cancelable: true });
  marker.getElement().dispatchEvent(event);
  expect(event.defaultPrevented).toBe(true);
  expect(onSelect).toHaveBeenCalledExactlyOnceWith(1);
  marker.getElement().dispatchEvent(new KeyboardEvent("keydown", { key: " ", repeat: true }));
  expect(onSelect).toHaveBeenCalledTimes(1);
});

it("座標の数が同じでも経路の内容が変われば線を描き直す", async () => {
  const props = {
    points: [
      { no: 1, lat: 39.07, lon: 139.88, title: "a", label: "A" },
      { no: 2, lat: 39.16, lon: 139.95, title: "b", label: "B" },
    ],
    legs: LEGS.legs,
    origin: LEGS.origin,
    className: "map",
  };
  const view = render(<PlanMap {...props} />);
  await waitFor(() => expect(routeLines()).toHaveLength(2));
  const legs = LEGS.legs.map((leg) => ({
    ...leg,
    geometry: {
      ...leg.geometry,
      coordinates: leg.geometry.coordinates.map(([lon, lat]) => [lon + 0.01, lat] as [number, number]),
    },
  }));
  view.rerender(<PlanMap {...props} legs={legs} />);
  await waitFor(() =>
    expect(routeLines().at(-1)!.latlngs).toEqual(legs[1]!.geometry.coordinates.map(([lon, lat]) => [lat, lon])),
  );
});
