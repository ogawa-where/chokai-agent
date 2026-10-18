// 画面の英語辞書と切り替えのテスト（spec 2026-10-17-field-experiment-design.md §7・計画6 Task 5）。
//
// - 辞書：全 key に ja/en があり、差し込み {name} の名前が両方で同じ
// - en で各画面の主要な文が英語（スナップショットではなく文言の有無）
// - UserMenu の JA | EN：PUT /auth/lang と「次に組むプランから…」の1行。表示中のプラン（payload）の
//   文は切り替えても変わらない（Review Focus 5）
// - ルートの error_code は辞書で引き、無ければサーバの文のまま
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import okFixture from "./fixtures/plan_ok.json";
import tagsFixture from "./fixtures/interest_tags.json";

import App from "../src/app/App";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { LoginIdScreen } from "../src/app/components/LoginIdScreen";
import { LoginScreen } from "../src/app/components/LoginScreen";
import { OnboardingScreen } from "../src/app/components/OnboardingScreen";
import { PlanPanel, PlanSummaryCard, type PlanControls } from "../src/app/components/PlanPanel";
import { RegisterScreen } from "../src/app/components/RegisterScreen";
import { SavedPlansScreen } from "../src/app/components/SavedPlansScreen";
import type { ConversationDetail } from "../src/app/lib/conversations";
import {
  DICTIONARY,
  LangProvider,
  detectLang,
  getLang,
  t,
  type Lang,
  type TKey,
} from "../src/app/lib/i18n";
import type { PlanPayload, RoutePayload } from "../src/app/lib/plan";

const leaflet = vi.hoisted(() => {
  type Line = { opts: { dashArray?: string }; tooltip?: string; labelOpen?: boolean };
  const drawn = { lines: [] as Line[], markers: [] as { title: string }[] };
  const mapHandlers = new Map<string, (e: unknown) => void>();
  const map = {
    attributionControl: { setPrefix: () => {}, addAttribution: () => {} },
    setView: () => {},
    fitBounds: () => {},
    panTo: () => {},
    invalidateSize: () => {},
    remove: () => {},
    getZoom: () => 12,
    // 1度 = 1000px（区間ラベルの出し入れを確かめる）
    latLngToContainerPoint: (ll: { lat: number; lng: number }) => ({ x: ll.lng * 1000, y: -ll.lat * 1000 }),
    on: (ev: string, fn: (e: unknown) => void) => {
      mapHandlers.set(ev, fn);
      return map;
    },
    off: () => {},
  };
  const layer = {
    addTo: () => layer,
    clearLayers: () => {
      drawn.lines = [];
      drawn.markers = [];
    },
  };
  const api = {
    map: () => map,
    tileLayer: () => ({ addTo: () => undefined }),
    layerGroup: () => layer,
    divIcon: (o: { html: string }) => o,
    latLng: (lat: number, lon: number) => ({ lat, lng: lon }),
    latLngBounds: (x: unknown) => {
      const pts = (x as ([number, number] | { lat: number; lng: number })[]).map((p) =>
        Array.isArray(p) ? { lat: p[0], lng: p[1] } : p,
      );
      const lats = pts.map((p) => p.lat);
      const lngs = pts.map((p) => p.lng);
      return {
        getSouthWest: () => ({ lat: Math.min(...lats), lng: Math.min(...lngs) }),
        getNorthEast: () => ({ lat: Math.max(...lats), lng: Math.max(...lngs) }),
      };
    },
    polyline: (_latlngs: unknown, opts: { dashArray?: string }) => {
      const rec: Line = { opts };
      const pl = {
        bindTooltip: (text: string) => {
          rec.tooltip = text;
          return pl;
        },
        addTo: () => {
          drawn.lines.push(rec);
          return pl;
        },
        openTooltip: () => {
          rec.labelOpen = true;
          return pl;
        },
        closeTooltip: () => {
          rec.labelOpen = false;
          return pl;
        },
      };
      return pl;
    },
    marker: (_latlng: unknown, opts: { title: string }) => {
      const m = {
        on: () => m,
        addTo: () => {
          drawn.markers.push({ title: opts.title });
          return m;
        },
        setIcon: () => {},
        setZIndexOffset: () => {},
        getLatLng: () => ({ lat: 0, lng: 0 }),
      };
      return m;
    },
  };
  return { api, drawn, mapHandlers };
});

vi.mock("leaflet", () => ({ ...leaflet.api, default: leaflet.api }));
vi.mock("leaflet/dist/leaflet.css", () => ({}));

const OK = { ...(okFixture as unknown as PlanPayload), snapshot_id: 42 };

function json(status: number, body?: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function controls(plan: PlanPayload): PlanControls {
  return { plan, busy: false, error: null, canUndo: false, onAction: vi.fn(), onUndo: vi.fn() };
}

function inLang(lang: Lang, ui: React.ReactElement) {
  return render(<LangProvider initial={lang}>{ui}</LangProvider>);
}

function setDesktop(desktop: boolean) {
  window.matchMedia = ((query: string) => ({
    matches: desktop && query.includes("min-width"),
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

const originalMatchMedia = window.matchMedia;
beforeEach(() => {
  window.history.replaceState(null, "", "/");
  leaflet.drawn.lines = [];
  leaflet.drawn.markers = [];
  leaflet.mapHandlers.clear();
});
afterEach(() => {
  window.matchMedia = originalMatchMedia;
  vi.unstubAllGlobals();
});

// ---------------------------------------------------------------------------

describe("辞書", () => {
  const placeholders = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

  it("全 key に ja と en があり、空ではない", () => {
    const keys = Object.keys(DICTIONARY) as TKey[];
    expect(keys.length).toBeGreaterThan(150);
    for (const k of keys) {
      expect(DICTIONARY[k].ja.trim(), k).not.toBe("");
      expect(DICTIONARY[k].en.trim(), k).not.toBe("");
    }
  });

  it("差し込みの名前が ja と en で同じ", () => {
    for (const [k, v] of Object.entries(DICTIONARY)) {
      expect(placeholders(v.en), k).toEqual(placeholders(v.ja));
    }
  });

  it("en の文に日本語の字が混ざらない", () => {
    const jp = /[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Han}]/u;
    for (const [k, v] of Object.entries(DICTIONARY)) expect(jp.test(v.en), k).toBe(false);
  });

  it("t は差し込みを埋め、言語を指定できる", () => {
    expect(t("route.leg_label", { min: 15 }, "en")).toBe("approx. 15 min by car");
    expect(t("route.leg_label", { min: 15 }, "ja")).toBe("車 約15分");
  });

  it("ログイン前の初期値：navigator.language が ja* なら ja、ほかの言語は en（無い・空は ja）", () => {
    expect(detectLang("en-US")).toBe("en");
    expect(detectLang("en")).toBe("en");
    expect(detectLang("ja-JP")).toBe("ja");
    expect(detectLang("ja")).toBe("ja");
    expect(detectLang("JA")).toBe("ja");
    expect(detectLang("fr-FR")).toBe("en");
    expect(detectLang("zh-CN")).toBe("en");
    expect(detectLang("ko-KR")).toBe("en");
    expect(detectLang("de")).toBe("en");
    expect(detectLang("garbage!!")).toBe("en");
    expect(detectLang("")).toBe("ja");
    // 引数が無いときは navigator.language（無い・空なら ja）
    const spy = vi.spyOn(navigator, "language", "get").mockReturnValue("");
    expect(detectLang()).toBe("ja");
    spy.mockReturnValue("zh-TW");
    expect(detectLang(null)).toBe("en");
    spy.mockRestore();
  });
});

// ---------------------------------------------------------------------------

describe("en で各画面の固定の文が英語", () => {
  it("登録", () => {
    inLang("en", <RegisterScreen onRegistered={() => {}} onLogin={() => {}} />);
    expect(screen.getByRole("heading", { name: "New here" })).toBeInTheDocument();
    expect(screen.getByText("User name")).toBeInTheDocument();
    expect(screen.getByText("Conversations and plans are stored for research")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Register" })).toBeInTheDocument();
    expect(screen.getByText("Already have a login ID?")).toBeInTheDocument();
  });

  it("ログイン（ID が無いときの1行も）", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(404, { detail: "no" })));
    inLang("en", <LoginScreen onLoggedIn={() => {}} onRegister={() => {}} />);
    expect(screen.getByRole("heading", { name: "Log in" })).toBeInTheDocument();
    expect(screen.getByText("New here? Register")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "AAAA1111" } });
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByText("That ID wasn't found")).toBeInTheDocument();
  });

  it("ログイン ID の表示", () => {
    inLang("en", <LoginIdScreen loginId="K7M2P9QX" onNext={() => {}} />);
    expect(screen.getByText("You're registered")).toBeInTheDocument();
    expect(screen.getByText(/write it on the questionnaire/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next" })).toBeInTheDocument();
  });

  it("関心のオンボーディング：チップは label_en（interest_tags.json）", () => {
    inLang("en", <OnboardingScreen onDone={() => {}} onAuthError={() => {}} />);
    const chips = screen
      .getAllByRole("button")
      .filter((b) => b.hasAttribute("aria-pressed"))
      .map((b) => b.textContent);
    expect(chips).toEqual(tagsFixture.tags.map((x) => x.label_en));
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Decide later" })).toBeInTheDocument();
  });

  it("チャットの空の画面", () => {
    inLang(
      "en",
      <ChatScreen
        onSend={vi.fn()}
        loadLatest={async () => null}
        user={{ login_id: "K7M2P9QX", display_name: "Haruka" }}
        onLogout={() => {}}
        onOpenPlans={() => {}}
      />,
    );
    expect(screen.getByRole("heading", { name: "Chokai Quasi-National Park Guide AI" })).toBeInTheDocument();
    expect(screen.getByText("Chokai Guide AI")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Ask about Chokai park")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "My plans" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "What is Maruike-sama like?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Account (K7M2P9QX)" })).toBeInTheDocument();
  });

  it("プランのパネル（見出し・前提・登録・ルート・地図の下の1行）", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(404, {})));
    inLang(
      "en",
      <PlanPanel
        controls={controls(OK)}
        onClose={() => {}}
        onSave={() => {}}
        conversationId={5}
        snapshotId={42}
      />,
    );
    await screen.findByTestId("plan-map");
    expect(screen.getByText("Assumptions (tap to change)")).toBeInTheDocument();
    expect(screen.getByText("Sun, Oct 18")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Morning" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Afternoon" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Save this plan/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "From here" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tap the map" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "From a roadside station" })).toBeInTheDocument();
    expect(screen.getByTestId("plan-map-caption")).toHaveTextContent(/^The lines are approximate/);
    expect(screen.getByTestId("plan-weather")).toHaveTextContent("Weather: 晴れ, rain 10%, high 20°C");
    expect(screen.getByRole("button", { name: "Close plan" })).toBeInTheDocument();
    // サーバの文（payload）はそのまま
    expect(screen.getByText("サケの遡上・採捕見学（月光川水系）")).toBeInTheDocument();
  });

  it("スマホの要約カード", () => {
    inLang("en", <PlanSummaryCard plan={OK} onOpen={() => {}} />);
    expect(screen.getByRole("button", { name: "View plan (with map)" })).toBeInTheDocument();
    expect(screen.getByLabelText("Plan summary")).toHaveTextContent("Sun, Oct 18");
  });

  it("マイプラン（一覧が空）", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(200, [])));
    window.history.replaceState(null, "", "/my-plans");
    inLang("en", <SavedPlansScreen onBack={() => {}} onAuthError={() => {}} />);
    expect(await screen.findByText("No saved plans yet")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "My plans" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Back to conversation" })).toBeInTheDocument();
  });

  it("マイプラン（1行：登録日時と削除）", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        json(200, [
          { id: 1, title: "10月18日（日） 遊佐", saved_at: "2026-10-17T05:30:00Z", slots_summary: ["午前 ①"] },
        ]),
      ),
    );
    window.history.replaceState(null, "", "/my-plans");
    inLang("en", <SavedPlansScreen onBack={() => {}} onAuthError={() => {}} />);
    const row = await screen.findByTestId("saved-row");
    expect(row).toHaveTextContent(/Saved 10\/17/);
    fireEvent.click(within(row).getByRole("button", { name: "Delete" }));
    expect(within(row).getByText("Delete this plan?")).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Cancel" })).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------

describe("JA | EN の切り替え（UserMenu）", () => {
  const PLAN_NOTE = "（プランを更新しました：水辺を増やしました）";
  function conversation(): ConversationDetail {
    return {
      conversation: { id: 5, title: "x", started_at: "2026-10-17T01:00:00Z", last_at: "2026-10-17T01:00:00Z" },
      messages: [
        { id: 1, role: "user", content: "明日、子どもと", created_at: "2026-10-17T01:00:00Z", meta: {} },
        { id: 2, role: "assistant", content: "プランを組みました。", created_at: "2026-10-17T01:00:05Z", meta: { plan: true } },
        { id: 3, role: "user", content: PLAN_NOTE, created_at: "2026-10-17T01:01:00Z", meta: { kind: "plan_note" } },
      ],
      plan: OK,
      snapshot_id: 42,
    };
  }

  function stubApi() {
    const puts: unknown[] = [];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/auth/lang") && init?.method === "PUT") {
        puts.push(JSON.parse(String(init.body)));
        return new Response(null, { status: 204 });
      }
      return json(404, {});
    });
    vi.stubGlobal("fetch", fetchMock);
    return puts;
  }

  async function renderChat(desktop: boolean) {
    setDesktop(desktop);
    inLang(
      "ja",
      <ChatScreen
        onSend={vi.fn()}
        loadLatest={async () => conversation()}
        user={{ login_id: "K7M2P9QX", display_name: "はるか" }}
        onLogout={() => {}}
        onOpenPlans={() => {}}
      />,
    );
    await screen.findByTestId("chat-plan-note");
  }

  function switchTo(label: "EN" | "JA") {
    if (!screen.queryByTestId("chat-user-menu-panel"))
      fireEvent.click(screen.getByTestId("chat-user-menu"));
    const btn = screen.getByRole("button", { name: label });
    expect(btn).toHaveStyle({ minHeight: "44px" });
    fireEvent.click(btn);
  }

  it("EN を押すと PUT /auth/lang {lang: en}、枠の文が英語になり、1行の注記が出る", async () => {
    const puts = stubApi();
    await renderChat(false);
    expect(screen.getByRole("button", { name: "マイプラン" })).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("chat-user-menu"));
    expect(screen.getByRole("button", { name: "JA" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "EN" }));
    await waitFor(() => expect(puts).toEqual([{ lang: "en" }]));
    expect(await screen.findByTestId("chat-lang-note")).toHaveTextContent(
      "Plans you build from now on will be in English",
    );
    expect(screen.getByRole("button", { name: "My plans" })).toBeInTheDocument();
    expect(getLang()).toBe("en");
  });

  it("表示中のプランと会話の文（payload）は切り替えても変わらない（Review Focus 5）", async () => {
    stubApi();
    await renderChat(true);
    const panel = screen.getByTestId("plan-panel");
    const payloadTexts = [
      OK.slots[0].title,
      OK.assumptions[1].value_label,
      OK.chips[0].label,
      OK.slots[0].reason!.text,
    ];
    for (const s of payloadTexts) expect(within(panel).getAllByText(s, { exact: false }).length).toBeGreaterThan(0);
    expect(screen.getByTestId("chat-plan-note")).toHaveTextContent("プランを更新しました：水辺を増やしました");

    switchTo("EN");
    await screen.findByTestId("chat-lang-note");
    // 枠は英語
    expect(within(panel).getByText("Assumptions (tap to change)")).toBeInTheDocument();
    // payload の文は組んだときの日本語のまま
    for (const s of payloadTexts) expect(within(panel).getAllByText(s, { exact: false }).length).toBeGreaterThan(0);
    expect(screen.getByTestId("chat-plan-note")).toHaveTextContent("プランを更新しました：水辺を増やしました");
    expect(screen.getByText("プランを組みました。")).toBeInTheDocument();
  });

  it("<html lang> は今の言語に合わせる", async () => {
    stubApi();
    await renderChat(false);
    expect(document.documentElement.lang).toBe("ja");
    switchTo("EN");
    await screen.findByTestId("chat-lang-note");
    expect(document.documentElement.lang).toBe("en");
  });

  it("PUT /auth/lang が失敗したら言語は変えず、1行のエラーを出す", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) =>
        url.endsWith("/auth/lang") && init?.method === "PUT" ? json(500, { detail: "x" }) : json(404, {}),
      ),
    );
    await renderChat(false);
    switchTo("EN");
    expect(await screen.findByText("言語を切り替えられませんでした")).toBeInTheDocument();
    expect(getLang()).toBe("ja");
    expect(document.documentElement.lang).toBe("ja");
    expect(screen.getByRole("button", { name: "マイプラン" })).toBeInTheDocument();
    expect(screen.queryByTestId("chat-lang-note")).toBeNull();
  });

  it("JA に戻すと日本語の注記", async () => {
    const puts = stubApi();
    await renderChat(false);
    switchTo("EN");
    await screen.findByTestId("chat-lang-note");
    switchTo("JA");
    await waitFor(() => expect(puts).toEqual([{ lang: "en" }, { lang: "ja" }]));
    await waitFor(() =>
      expect(screen.getByTestId("chat-lang-note")).toHaveTextContent("次に組むプランから日本語になります"),
    );
  });

  it("App：ログイン後は /auth/me の lang で始める", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url === "/auth/me"
          ? json(200, { login_id: "K7M2P9QX", display_name: "Haruka", lang: "en" })
          : json(404, { detail: "none" }),
      ),
    );
    window.history.replaceState(null, "", "/my-plans");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "My plans" })).toBeInTheDocument();
  });

  it("App：ログイン前は navigator.language（en-US なら英語のログイン画面）", async () => {
    const spy = vi.spyOn(navigator, "language", "get").mockReturnValue("en-US");
    vi.stubGlobal("fetch", vi.fn(async () => json(401, { detail: "no" })));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Log in" })).toBeInTheDocument();
    spy.mockRestore();
  });
});

// ---------------------------------------------------------------------------

describe("ルート（en）", () => {
  function stubRoute(route: RoutePayload) {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) =>
        url.endsWith("/route") && init?.method === "POST" ? json(200, route) : json(404, {}),
      ),
    );
  }

  async function tapRoute() {
    inLang("en", <PlanPanel controls={controls(OK)} onClose={() => {}} conversationId={5} snapshotId={42} />);
    await screen.findByTestId("plan-map");
    fireEvent.click(screen.getByRole("button", { name: "Tap the map" }));
    expect(screen.getByText("Tap the map to choose a starting point")).toBeInTheDocument();
    act(() => leaflet.mapHandlers.get("click")!({ latlng: { lat: 39.2, lng: 139.9 } }));
  }

  it("区間のラベル・出発のピン・一覧は英語", async () => {
    stubRoute({
      legs: [
        {
          from_no: 0,
          to_no: 1,
          geometry: { type: "LineString", coordinates: [[139.9, 39.2], [139.88, 39.07]] },
          distance_m: 15000,
          duration_s: 900,
        },
      ],
      origin: { lat: 39.2, lon: 139.9 },
      error: null,
    });
    await tapRoute();
    expect(
      await screen.findByText("approx. 15 min by car (traffic and restrictions not included)"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("route-notes")).toHaveTextContent("Start → ①");
    expect(leaflet.drawn.lines.find((l) => !l.opts.dashArray)?.tooltip).toBe("approx. 15 min by car");
    expect(leaflet.drawn.markers.some((m) => m.title === "Start")).toBe(true);
    expect(screen.getByText(/Travel time is not included in the plan's times/)).toBeInTheDocument();
  });

  it("画面の上で短い区間はラベルを閉じる（ピンに重ねない）", async () => {
    stubRoute({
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
          geometry: { type: "LineString", coordinates: [[139.88, 39.07], [139.89, 39.06]] },
          distance_m: 1500,
          duration_s: 240,
        },
      ],
      origin: { lat: 39.2, lon: 139.9 },
      error: null,
    });
    await tapRoute();
    await waitFor(() => expect(leaflet.drawn.lines.filter((l) => !l.opts.dashArray)).toHaveLength(2));
    const [long, short] = leaflet.drawn.lines.filter((l) => !l.opts.dashArray);
    expect(long.labelOpen).toBe(true); // 130px
    expect(short.labelOpen).toBe(false); // 10px
    // 縮尺が変わったら見直す
    expect(leaflet.mapHandlers.has("zoomend")).toBe(true);
  });

  it("error_code があれば辞書の文（origin_far）。出発のピンは消す", async () => {
    stubRoute({ legs: [], origin: { lat: 39.2, lon: 139.9 }, error: "出発点が道路から離れすぎています。", error_code: "origin_far" });
    await tapRoute();
    expect(
      await screen.findByText("The starting point is too far from a road. Choose a point near a road"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/出発点が道路から/)).toBeNull();
    expect(leaflet.drawn.markers.some((m) => m.title === "Start")).toBe(false);
  });

  it("error_code が無ければサーバの文のまま", async () => {
    stubRoute({ legs: [], origin: null, error: "サーバの1行" });
    await tapRoute();
    expect(await screen.findByText("サーバの1行")).toBeInTheDocument();
  });

  it("辞書に無い error_code はサーバの文のまま（例外で止めない）", async () => {
    // 新しいサーバが足した code（型の外）を古い画面が受けた場合
    const route = { legs: [], origin: null, error: "新しい種類のエラー", error_code: "brand_new_code" };
    stubRoute(route as unknown as RoutePayload);
    await tapRoute();
    expect(await screen.findByText("新しい種類のエラー")).toBeInTheDocument();
  });
});
