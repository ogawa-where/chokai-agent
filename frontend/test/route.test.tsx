// ルート検索の画面（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §6.3、計画5 Task 4）。
// - lib/route.ts: postRoute の本文、getOrigins、getCurrentPosition が null になる場合（Review Focus 4）
// - PlanPanel の「ルートを出す」: 現在地が使えなければタップに切り替える／道なりの線と区間ラベル／
//   取れなければ直線のまま注記／道の駅の既定は先頭
// Leaflet は jsdom で動かないので、描いた線・ラベル・地図のクリックを記録する偽物に差し替える。
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import okFixture from "./fixtures/plan_ok.json";
import { PlanPanel, type PlanControls } from "../src/app/components/PlanPanel";
import { AuthError } from "../src/app/lib/auth";
import type { PlanPayload, RoutePayload } from "../src/app/lib/plan";
import { getCurrentPosition, getOrigins, postRoute } from "../src/app/lib/route";

const leaflet = vi.hoisted(() => {
  type Line = { latlngs: unknown; opts: { dashArray?: string }; tooltip?: string };
  const drawn = { lines: [] as Line[], markers: [] as { title: string }[] };
  const mapHandlers = new Map<string, (e: unknown) => void>();
  const map = {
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
      el.classList.add("leaflet-container", "leaflet-touch");
      return map;
    }),
    tileLayer: vi.fn(() => ({ addTo: () => undefined })),
    layerGroup: vi.fn(() => layer),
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
        on: () => m,
        addTo: () => {
          drawn.markers.push({ title: opts.title });
          return m;
        },
        setIcon: vi.fn(),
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
const TAP_MESSAGE = "位置情報が使えないので、地図をタップして出発点を選んでください";
const ORIGINS = [
  { id: "ORG-0001", label: "道の駅象潟「ねむの丘」", lat: 39.220182, lon: 139.900623, kind: "michinoeki" },
  { id: "ORG-0002", label: "道の駅鳥海「ふらっと」", lat: 39.0, lon: 139.86, kind: "michinoeki" },
];
const LEGS: RoutePayload = {
  legs: [
    {
      from_no: 0,
      to_no: 1,
      geometry: { type: "LineString", coordinates: [[139.9, 39.2], [139.88, 39.07]] },
      distance_m: 15000,
      duration_s: 900,
    },
    {
      from_no: 1,
      to_no: 2,
      geometry: { type: "LineString", coordinates: [[139.88, 39.07], [139.95, 39.16]] },
      distance_m: 12000,
      duration_s: 640,
    },
  ],
  origin: { lat: 39.2, lon: 139.9 },
  error: null,
};

function controls(plan: PlanPayload): PlanControls {
  return { plan, busy: false, error: null, canUndo: false, onAction: vi.fn(), onUndo: vi.fn() };
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** /route/origins と POST /route に答える fetch。POST の本文を記録する。 */
function stubFetch(
  route: RoutePayload = LEGS,
  automatic: RoutePayload = { legs: [], origin: null, error: null },
) {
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

const straightLines = () => leaflet.drawn.lines.filter((l) => l.opts.dashArray);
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
    const init = fetchMock.mock.calls[0][1] as RequestInit;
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
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ detail: "x" }, 401)));
    await expect(postRoute(5, 42)).rejects.toBeInstanceOf(AuthError);
  });

  it("getOrigins は GET /route/origins の並びのまま", async () => {
    stubFetch();
    expect((await getOrigins()).map((o) => o.id)).toEqual(["ORG-0001", "ORG-0002"]);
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
    expect(geo.getCurrentPosition.mock.calls[0][2]).toMatchObject({ enableHighAccuracy: false });
  });

  it("getCurrentPosition: 返事が来なければ 10 秒で null", async () => {
    vi.useFakeTimers();
    setGeolocation({ getCurrentPosition: () => undefined });
    const p = getCurrentPosition();
    await vi.advanceTimersByTimeAsync(11_000);
    expect(await p).toBeNull();
  });
});

describe("PlanPanel の「ルートを出す」", () => {
  it("会話と snapshot が分からなければ出さない（今までどおり）", async () => {
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} />);
    await screen.findByTestId("plan-map");
    expect(screen.queryByTestId("route-controls")).toBeNull();
  });

  it("現在地が使えない → タップのモードに切り替えて案内、地図をタップしたらそこから道順", async () => {
    setGeolocation(undefined, true);
    const { userPosts } = stubFetch(LEGS, { legs: [], origin: null, error: "自動検索は使えません" });
    // 出発点→1→2 の成功応答に合わせ、全区間が取得できる2地点のプランを使う。
    render(<PlanPanel controls={controls({ ...OK, slots: OK.slots.slice(0, 2) })} onClose={() => {}} conversationId={5} snapshotId={42} />);
    await screen.findByTestId("plan-map");
    expect(straightLines()).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "現在地から" }));
    expect(await screen.findByText(TAP_MESSAGE)).toBeInTheDocument();
    expect(screen.getByTestId("plan-map")).toHaveClass("is-picking");
    expect(userPosts()).toHaveLength(0);

    act(() => leaflet.mapHandlers.get("click")!({ latlng: { lat: 39.2, lng: 139.9 } }));
    await waitFor(() => expect(userPosts()).toHaveLength(1));
    expect(userPosts()[0]).toEqual({
      profile: "driving",
      trigger: "user",
      conversation_id: 5,
      snapshot_id: 42,
      origin: { lat: 39.2, lon: 139.9 },
      origin_mode: "tap",
      origin_ref: null,
    });

    // 道なりの線が直線に代わる。区間ラベルは「車 約15分（渋滞・規制は含みません）」
    await waitFor(() => expect(routeLines()).toHaveLength(2));
    expect(straightLines()).toHaveLength(0);
    expect(routeLines()[0].tooltip).toBe("車 約15分");
    expect(routeLines()[1].tooltip).toBe("車 約11分");
    // 全文は地図の下の区間の一覧（スマホの幅でラベルが重ならないように）
    expect(screen.getByText("車 約15分（渋滞・規制は含みません）")).toBeInTheDocument();
    expect(screen.getByText("車 約11分（渋滞・規制は含みません）")).toBeInTheDocument();
    // GeoJSON の [lon, lat] を [lat, lon] にして描く
    expect(routeLines()[0].latlngs).toEqual([[39.2, 139.9], [39.07, 139.88]]);
    expect(leaflet.drawn.markers.some((m) => m.title.includes("出発"))).toBe(true);
    expect(screen.getByText(/移動時間はプランの時間に含めていません/)).toBeInTheDocument();
    // 「線は目安です」は地図の下の MAP_CAPTION にあるので重ねない
    expect(screen.queryByText(/実際の道路状況・規制をご確認ください/)).toBeNull();
    expect(screen.queryByText(TAP_MESSAGE)).toBeNull();
    expect(screen.getByTestId("plan-map")).not.toHaveClass("is-picking");
    // 選んでいる間の出し入れで Leaflet のクラスを消さない（消えるとタイルが出なくなる）
    expect(screen.getByTestId("plan-map")).toHaveClass("leaflet-container", "leaflet-touch", "plan-map");
  });

  it("出発点を選ぶ間の切り替えで Leaflet が足したクラスを消さない", async () => {
    stubFetch();
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    const el = await screen.findByTestId("plan-map");
    expect(el).toHaveClass("leaflet-container");
    fireEvent.click(screen.getByRole("button", { name: "地図をタップして選ぶ" }));
    expect(el).toHaveClass("is-picking", "leaflet-container", "leaflet-touch", "plan-map");
    fireEvent.click(screen.getByRole("button", { name: "現在地から" }));
    await screen.findByText(TAP_MESSAGE);
    expect(el).toHaveClass("is-picking", "leaflet-container", "leaflet-touch");
  });

  it("現在地が拒否されても同じくタップに切り替える（Review Focus 4）", async () => {
    setGeolocation({
      getCurrentPosition: (_ok: unknown, err: (e: unknown) => void) => err({ code: 1 }),
    });
    stubFetch();
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    fireEvent.click(screen.getByRole("button", { name: "現在地から" }));
    expect(await screen.findByText(TAP_MESSAGE)).toBeInTheDocument();
  });

  it("現在地が取れたらそこから道順", async () => {
    setGeolocation({
      getCurrentPosition: (ok: (p: unknown) => void) => ok({ coords: { latitude: 39.21, longitude: 139.9 } }),
    });
    const { userPosts } = stubFetch();
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    fireEvent.click(screen.getByRole("button", { name: "現在地から" }));
    await waitFor(() => expect(userPosts()).toHaveLength(1));
    expect(userPosts()[0]).toMatchObject({ origin: { lat: 39.21, lon: 139.9 }, origin_mode: "here", origin_ref: null });
  });

  it("「地図をタップして選ぶ」はそのままタップのモード", async () => {
    stubFetch();
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    await screen.findByTestId("plan-map");
    fireEvent.click(screen.getByRole("button", { name: "地図をタップして選ぶ" }));
    expect(screen.getByText("地図をタップして出発点を選んでください")).toBeInTheDocument();
    expect(screen.getByTestId("plan-map")).toHaveClass("is-picking");
  });

  it("サーバの error（区間なし）はその文を出し、線は直線のまま", async () => {
    const { userPosts } = stubFetch({ legs: [], origin: null, error: "ルート検索は使えません" });
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    await screen.findByTestId("plan-map");
    fireEvent.click(screen.getByRole("button", { name: "地図をタップして選ぶ" }));
    act(() => leaflet.mapHandlers.get("click")!({ latlng: { lat: 39.2, lng: 139.9 } }));
    await waitFor(() => expect(userPosts()).toHaveLength(1));
    expect(await screen.findByText("ルート検索は使えません")).toBeInTheDocument();
    expect(screen.queryByText("経路を取得できませんでした")).toBeNull();
    expect(straightLines()).toHaveLength(1);
    expect(routeLines()).toHaveLength(0);
  });

  it("通信が失敗したら「経路を取得できませんでした」、線は直線のまま", async () => {
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.body && JSON.parse(String(init.body)).trigger === "auto") {
        return jsonResponse({ legs: [], origin: null, error: "自動検索は使えません" });
      }
      return jsonResponse({ detail: "x" }, 502);
    }));
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    await screen.findByTestId("plan-map");
    fireEvent.click(screen.getByRole("button", { name: "地図をタップして選ぶ" }));
    act(() => leaflet.mapHandlers.get("click")!({ latlng: { lat: 39.2, lng: 139.9 } }));
    expect(await screen.findByText("経路を取得できませんでした")).toBeInTheDocument();
    expect(straightLines()).toHaveLength(1);
    expect(routeLines()).toHaveLength(0);
  });

  it("道の駅から: 開いただけでは送らない。先頭（道の駅象潟）が選ばれ、「この道の駅から出す」で送る", async () => {
    const { userPosts } = stubFetch();
    render(
      <PlanPanel controls={controls(OK)} onClose={() => {}} readOnly conversationId={5} snapshotId={42} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "道の駅から" }));
    const select = (await screen.findByLabelText("出発点")) as HTMLSelectElement;
    expect(select.value).toBe("ORG-0001");
    const confirm = screen.getByRole("button", { name: "この道の駅から出す" });
    expect(confirm).toHaveClass("route-button"); // 高さ 44px（plan.css の .route-button）
    // 選んだだけ（開いた・選び直した）では道順を出さない（events に選んでいない出発点を残さない）
    await act(async () => {
      await Promise.resolve();
    });
    expect(userPosts()).toHaveLength(0);
    fireEvent.click(confirm);
    await waitFor(() => expect(userPosts()).toHaveLength(1));
    expect(userPosts()[0]).toEqual({
      profile: "driving",
      trigger: "user",
      conversation_id: 5,
      snapshot_id: 42,
      origin: { lat: 39.220182, lon: 139.900623 },
      origin_mode: "station",
      origin_ref: "ORG-0001",
    });
    await waitFor(() => expect(routeLines()).toHaveLength(2));
  });

  it("道の駅から: 選び直しても送らず、確かめてから選んだ候補で送る", async () => {
    const { userPosts } = stubFetch();
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    fireEvent.click(screen.getByRole("button", { name: "道の駅から" }));
    const select = (await screen.findByLabelText("出発点")) as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "ORG-0002" } });
    expect(select.value).toBe("ORG-0002");
    expect(userPosts()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "この道の駅から出す" }));
    await waitFor(() => expect(userPosts()).toHaveLength(1));
    expect(userPosts()[0]).toMatchObject({
      origin: { lat: 39.0, lon: 139.86 },
      origin_mode: "station",
      origin_ref: "ORG-0002",
    });
  });

  it("出発点が道路から遠い（サーバの error）はその文を出し、線は直線のまま", async () => {
    const far = "出発点が道路から離れすぎています。道路の近くを選んでください";
    const { userPosts } = stubFetch({ legs: [], origin: { lat: 39.1, lon: 139.5 }, error: far, error_code: "origin_far" });
    render(<PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    await screen.findByTestId("plan-map");
    fireEvent.click(screen.getByRole("button", { name: "地図をタップして選ぶ" }));
    act(() => leaflet.mapHandlers.get("click")!({ latlng: { lat: 39.1, lng: 139.5 } }));
    await waitFor(() => expect(userPosts()).toHaveLength(1));
    expect(await screen.findByText(far)).toBeInTheDocument();
    expect(routeLines()).toHaveLength(0);
    expect(straightLines()).toHaveLength(1);
  });
});
