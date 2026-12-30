import { readFileSync } from "node:fs";
import path from "node:path";
// ルート検索の画面。
// - lib/route.ts: postRoute の本文、getOrigins、getCurrentPosition が null になる場合
// - PlanPanel の「ルートを出す」: 現在地が使えなければタップに切り替える／道なりの線と区間ラベル／
//   取れなければ直線のまま注記／道の駅の既定は先頭
// Leaflet は jsdom で動かないので、描いた線・ラベル・地図のクリックを記録する偽物に差し替える。
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import okFixture from "./fixtures/plan_ok.json";
import { PlanPanel, type PlanControls } from "../src/app/components/PlanPanel";
import { AuthError } from "../src/app/lib/auth";
import type { PlanPayload, RoutePayload } from "../src/app/lib/plan";
import { getCurrentPosition, getOrigins, postRoute, resetOriginsCache } from "../src/app/lib/route";

const leaflet = vi.hoisted(() => {
  type Line = { latlngs: unknown; opts: { dashArray?: string }; tooltip?: string };
  const drawn = { lines: [] as Line[], markers: [] as { title: string }[] };
  const mapHandlers = new Map<string, (e: unknown) => void>();
  const map = {
    latLngToContainerPoint: ([lat, lon]: [number, number]) => ({ x: lon * 10000, y: -lat * 10000 }),
    project: ([lat, lon]: [number, number]) => ({ x: lon * 10000, y: -lat * 10000 }),
    attributionControl: { setPrefix: vi.fn(), addAttribution: vi.fn() },
    setView: vi.fn(),
    getZoom: () => 12,
    getBoundsZoom: () => 12,
    fitBounds: vi.fn(),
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
      const m = {
        getElement: () => document.createElement("button"),
        on: () => m,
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
  { id: "ORG-0001", label: "道の駅象潟「ねむの丘」", lat: 39.220182, lon: 139.900623, kind: "michinoeki" },
  { id: "ORG-0002", label: "道の駅鳥海「ふらっと」", lat: 39.0, lon: 139.86, kind: "michinoeki" },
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
  return { plan, busy: false, error: null, onAction: vi.fn() };
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** /route/origins と POST /route に答える fetch。POST の本文を記録する。 */
function stubFetch(route: RoutePayload = LEGS, automatic: RoutePayload = { legs: [], origin: null, error: null }) {
  const posts: Record<string, unknown>[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/route/origins")) return jsonResponse(ORIGINS);
    if (url.endsWith("/route") && init?.method === "POST") {
      const body = JSON.parse(String(init.body));
      posts.push(body);
      return jsonResponse(body.trigger === "auto" ? automatic : route);
    }
    return jsonResponse({ detail: "not found" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, posts, userPosts: () => posts.filter((body) => body.trigger === "user") };
}

function setGeolocation(geo: unknown, secure = true) {
  Object.defineProperty(window, "isSecureContext", { value: secure, configurable: true });
  Object.defineProperty(navigator, "geolocation", { value: geo, configurable: true });
}

const routeLines = () => leaflet.drawn.lines.filter((l) => !l.opts.dashArray);

beforeEach(() => {
  leaflet.drawn.lines = [];
  leaflet.drawn.markers = [];
  leaflet.mapHandlers.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  setGeolocation(undefined, false);
});

describe("lib/route", () => {
  it("postRoute は {conversation_id, snapshot_id, origin, origin_mode, origin_ref} を Cookie 付きで POST する", async () => {
    const { fetchMock, posts } = stubFetch();
    const out = await postRoute(5, 42, { lat: 39.2, lon: 139.9 }, { mode: "station", ref: "ORG-0002" });
    expect(out.legs).toHaveLength(2);
    expect(posts[0]).toEqual({
      profile: "driving",
      trigger: "user",
      conversation_id: 5,
      snapshot_id: 42,
      origin: { lat: 39.2, lon: 139.9 },
      origin_mode: "station",
      origin_ref: "ORG-0002",
    });
    const init = fetchMock.mock.calls[0]![1] as RequestInit;
    expect(init.credentials).toBe("include");
    expect(init.signal).toBeDefined();
  });

  it("postRoute の出発点なしは origin: null、401 は AuthError", async () => {
    const { posts } = stubFetch();
    await postRoute(5, 42);
    expect(posts[0]).toEqual({
      profile: "driving",
      trigger: "user",
      conversation_id: 5,
      snapshot_id: 42,
      origin: null,
      origin_mode: null,
      origin_ref: null,
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse({ detail: "x" }, 401)),
    );
    await expect(postRoute(5, 42)).rejects.toBeInstanceOf(AuthError);
  });

  it("getOrigins は GET /route/origins の並びのまま", async () => {
    resetOriginsCache();
    stubFetch();
    expect((await getOrigins()).map((o) => o.id)).toEqual(["ORG-0001", "ORG-0002"]);
  });

  it("getOrigins は何度呼んでも取りに行くのは 1 回（失敗したら次は取り直す）", async () => {
    resetOriginsCache();
    const fetchMock = stubFetch().fetchMock;
    await Promise.all([getOrigins(), getOrigins(), getOrigins()]);
    await getOrigins();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    resetOriginsCache();
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockRejectedValueOnce(new Error("offline"))
        .mockResolvedValue(new Response("[]", { status: 200 })),
    );
    await expect(getOrigins()).rejects.toBeDefined();
    await expect(getOrigins()).resolves.toEqual([]);
  });

  it("getCurrentPosition: geolocation が無ければ null", async () => {
    setGeolocation(undefined, true);
    expect(await getCurrentPosition()).toBeNull();
  });

  it("getCurrentPosition: HTTP（安全でない文脈）なら問い合わせずに null", async () => {
    const geo = { getCurrentPosition: vi.fn() };
    setGeolocation(geo, false);
    expect(await getCurrentPosition()).toBeNull();
    expect(geo.getCurrentPosition).not.toHaveBeenCalled();
  });

  it("getCurrentPosition: 拒否されたら null", async () => {
    setGeolocation({
      getCurrentPosition: (_ok: unknown, err: (e: unknown) => void) => err({ code: 1 }),
    });
    expect(await getCurrentPosition()).toBeNull();
  });

  it("getCurrentPosition: 取れたら {lat, lon}（高精度は求めない）", async () => {
    const geo = {
      getCurrentPosition: vi.fn((ok: (p: unknown) => void, _err?: unknown, _opts?: PositionOptions) =>
        ok({ coords: { latitude: 39.21, longitude: 139.9 } }),
      ),
    };
    setGeolocation(geo);
    expect(await getCurrentPosition()).toEqual({ lat: 39.21, lon: 139.9 });
    expect(geo.getCurrentPosition.mock.calls[0]![2]).toMatchObject({ enableHighAccuracy: false });
  });

  it("getCurrentPosition: 返事が来なければ 10 秒で null", async () => {
    vi.useFakeTimers();
    setGeolocation({ getCurrentPosition: () => undefined });
    const p = getCurrentPosition();
    await vi.advanceTimersByTimeAsync(11_000);
    expect(await p).toBeNull();
  });
});

describe("PlanPanel の自動経路", () => {
  it("会話と snapshot が分からなければ操作を出さない", async () => {
    stubFetch();
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} />);
    expect(screen.queryByTestId("route-controls")).toBeNull();
  });
  it("表示時に道なりの線を取得し、出発のピンを出す", async () => {
    const { posts } = stubFetch(LEGS, LEGS);
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    await waitFor(() => expect(routeLines().length).toBeGreaterThan(0));
    expect(posts).toHaveLength(1);
    expect(posts[0]!.trigger).toBe("auto");
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.queryByRole("button", { name: "この道の駅から出す" })).toBeNull();
  });
  it.each(["failed", "origin_far"] as const)("自動経路のエラーを表示し、直線を残す: %s", async (code) => {
    stubFetch(LEGS, { legs: [], origin: null, error: "失敗", error_code: code });
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    const alert = await screen.findByRole("alert");
    expect(routeLines()).toHaveLength(0);
    // 左端に貼りつかないよう、左右の余白を持つ（.route-walk-note）
    expect(alert).toHaveClass("route-walk-note");
  });
  it("経路エラーの余白の規則が CSS にある（ja・en 共通）", () => {
    const css = readFileSync(path.resolve(__dirname, "../src/styles/plan.css"), "utf8");
    expect(css).toMatch(/\.route-walk-note\s*\{\s*padding:\s*4px 16px;\s*\}/);
  });
});
