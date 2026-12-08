// プランの登録と登録したプラン（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §5.1・
// 計画3 Task 3）のテスト。
// 器: backend の計画エンジンで作った本物の応答（test/fixtures/plan_ok.json）。
// Leaflet は jsdom で動かないので、地図は何もしない偽物に差し替える。
import { cloneElement, isValidElement, type ReactElement } from "react";
import { readFileSync } from "node:fs";
import path from "node:path";
import {
  act,
  fireEvent,
  render as rtlRender,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import okFixture from "./fixtures/plan_ok.json";
import removedFixture from "./fixtures/plan_removed.json";

import App from "../src/app/App";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { PlanPanel, type PlanControls } from "../src/app/components/PlanPanel";
import { SavedPlansScreen } from "../src/app/components/SavedPlansScreen";
import { setCurrentLang } from "../src/app/lib/i18n";
import { ApiError } from "../src/app/lib/api";
import { AuthError, unavailableMessage } from "../src/app/lib/auth";
import type { ChatStreamHandlers, DonePayload } from "../src/app/lib/chat-stream";
import type { ConversationDetail } from "../src/app/lib/conversations";
import type { PlanPayload } from "../src/app/lib/plan";
import {
  deleteSaved,
  getSaved,
  listSaved,
  savePlan,
  type SavedSummary,
} from "../src/app/lib/savedPlans";

const leaflet = vi.hoisted(() => {
  const map = {
    off: vi.fn(),
    latLngToContainerPoint: ([lat, lon]: [number, number]) => ({ x: lon * 10000, y: -lat * 10000 }),
    project: ([lat, lon]: [number, number]) => ({ x: lon * 10000, y: -lat * 10000 }),
    attributionControl: { setPrefix: () => {}, addAttribution: () => {} },
    setView: () => {},
    getZoom: () => 12,
    getBoundsZoom: () => 12,
    fitBounds: () => {},
    panTo: () => {},
    invalidateSize: () => {},
    remove: () => {},
    on: () => {},
  };
  let layerCount = 0;
  const pinLayer = { addTo: () => pinLayer, clearLayers: vi.fn(), remove: vi.fn() };
  const layer = { addTo: () => layer, clearLayers: () => {} };
  const marker = () => {
    const m = {
      getElement: () => document.createElement("button"),
      on: () => m,
      addTo: () => m,
      setIcon: () => {},
      setOpacity: vi.fn(),
        setZIndexOffset: () => {},
      getLatLng: () => ({ lat: 0, lng: 0 }),
    };
    return m;
  };
  return {
    map: () => { layerCount = 0; return map; },
    tileLayer: () => ({ addTo: () => undefined }),
    layerGroup: () => layerCount++ === 0 ? layer : pinLayer,
    divIcon: (o: unknown) => o,
    latLng: (lat: number, lon: number) => ({ lat, lng: lon }),
    latLngBounds: (x: unknown) => x,
    polyline: () => ({ addTo: () => undefined }),
    marker,
  };
});
vi.mock("leaflet", () => ({ ...leaflet, default: leaflet }));
vi.mock("leaflet/dist/leaflet.css", () => ({}));

const OK = { ...(okFixture as unknown as PlanPayload), snapshot_id: 42 };
const REMOVED = { ...(removedFixture as unknown as PlanPayload), snapshot_id: 43 };
/** 日付が過ぎたプラン（Review Focus 4）。payload をそのまま描くので need_date にはならない。 */
const PAST: PlanPayload = {
  ...(okFixture as unknown as PlanPayload),
  date: "2025-08-10",
  weekday_ja: "日",
  can_undo: true,
  change_note: "「もっと楽に」で組み直しました",
  snapshot_id: 9,
};

const CONV_ID = 5;
const DONE: DonePayload = {
  finish_reason: "stop",
  citations: [],
  tool_calls: 1,
  context_chars_used: 0,
};

function json(status: number, body?: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

const noConversationNow = () =>
  ({ then: (ok: (v: null) => unknown) => ok(null) }) as unknown as Promise<null>;

function render(ui: ReactElement) {
  if (
    isValidElement<{ loadLatest?: unknown }>(ui) &&
    ui.type === ChatScreen &&
    ui.props.loadLatest === undefined
  ) {
    return rtlRender(cloneElement(ui, { loadLatest: noConversationNow }));
  }
  return rtlRender(ui);
}

function controls(plan: PlanPayload, over: Partial<PlanControls> = {}): PlanControls {
  return {
    plan,
    busy: false,
    error: null,
    onAction: vi.fn(),
    ...over,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/**
 * 応答しない fetch（山道の弱い電波）。AbortSignal.timeout を差し替え、fire() でタイムアウトを起こす。
 * fetch は signal が切れたら reject する（本物の fetch と同じ）。
 */
function hangingFetch() {
  const controllers: AbortController[] = [];
  const timeout = vi.spyOn(AbortSignal, "timeout").mockImplementation(() => {
    const c = new AbortController();
    controllers.push(c);
    return c.signal;
  });
  const fetchMock = vi.fn(
    (_url: string, init?: RequestInit) =>
      new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => reject(init.signal?.reason));
      }),
  );
  vi.stubGlobal("fetch", fetchMock);
  const fire = () =>
    act(async () => {
      for (const c of controllers.splice(0))
        c.abort(new DOMException("signal timed out", "TimeoutError"));
    });
  return { fetchMock, timeout, fire };
}

/** 解決を外から決める Promise。 */
function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

// ---------------------------------------------------------------------------

describe("lib/savedPlans", () => {
  it("savePlan は {conversation_id, snapshot_id} を Cookie 付きで POST、201 は duplicate=false", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(201, { id: 3 }));
    vi.stubGlobal("fetch", fetchMock);
    expect(await savePlan(5, 42)).toEqual({ id: 3, duplicate: false });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/plans/saved");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(JSON.parse(init.body)).toEqual({ conversation_id: 5, snapshot_id: 42 });
  });

  it("200 {duplicate:true} は duplicate=true", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(200, { id: 3, duplicate: true })));
    expect(await savePlan(5, 42)).toEqual({ id: 3, duplicate: true });
  });

  it("401 は AuthError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    await expect(listSaved()).rejects.toBeInstanceOf(AuthError);
    await expect(savePlan(5, 42)).rejects.toBeInstanceOf(AuthError);
  });

  it("listSaved / getSaved / deleteSaved のパスとメソッド", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json(200, []))
      .mockResolvedValueOnce(json(200, { id: 2, title: "t", saved_at: "x", payload: OK }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    expect(await listSaved()).toEqual([]);
    expect((await getSaved(2)).payload.status).toBe("ok");
    await deleteSaved(2);
    expect(fetchMock.mock.calls.map(([u, i]) => `${i.method} ${u}`)).toEqual([
      "GET /plans/saved",
      "GET /plans/saved/2",
      "DELETE /plans/saved/2",
    ]);
    for (const [, init] of fetchMock.mock.calls) expect(init.credentials).toBe("include");
  });

  it("どの呼び出しにも 10 秒の AbortSignal が付く（計画3 最終レビュー I1）", async () => {
    const timeout = vi.spyOn(AbortSignal, "timeout");
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json(201, { id: 3 }))
      .mockResolvedValueOnce(json(200, []))
      .mockResolvedValueOnce(json(200, { id: 2, title: "t", saved_at: "x", payload: OK }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    await savePlan(5, 42);
    await listSaved();
    await getSaved(2);
    await deleteSaved(2);
    for (const [, init] of fetchMock.mock.calls) expect(init.signal).toBeInstanceOf(AbortSignal);
    expect(timeout).toHaveBeenCalledTimes(4);
    for (const [ms] of timeout.mock.calls) expect(ms).toBe(10_000);
  });

  it("タイムアウトは ApiError(0, unavailableMessage())", async () => {
    const { fire } = hangingFetch();
    const p = savePlan(5, 42);
    const caught = p.catch((e: unknown) => e);
    await fire();
    const e = await caught;
    expect(e).toBeInstanceOf(ApiError);
    expect((e as ApiError).status).toBe(0);
    expect((e as ApiError).message).toBe(unavailableMessage());
  });
});

// ---------------------------------------------------------------------------

describe("PlanPanel: 登録ボタンと読み取り専用", () => {
  it("status ok と snapshot_id があれば「このプランを登録」（44px 以上）、押すと onSave", () => {
    const onSave = vi.fn();
    render(<PlanPanel controls={controls(OK)} onClose={vi.fn()} onSave={onSave} saveState="idle" />);
    const button = screen.getByRole("button", { name: "このプランを登録" });
    expect(button).toHaveStyle({ minHeight: "44px" });
    expect(button.querySelector("svg")).toBeNull();
    fireEvent.click(button);
    expect(onSave).toHaveBeenCalledTimes(1);
  });

  it("snapshot_id が無いプランには登録ボタンを出さない", () => {
    const noId = { ...OK, snapshot_id: null };
    render(<PlanPanel controls={controls(noId)} onClose={vi.fn()} onSave={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "このプランを登録" })).not.toBeInTheDocument();
  });

  it("saved → 「登録しました」、duplicate → 「登録済みです」", () => {
    const { rerender } = render(
      <PlanPanel controls={controls(OK)} onClose={vi.fn()} onSave={vi.fn()} saveState="saved" />,
    );
    expect(screen.getByTestId("plan-save")).toHaveTextContent("登録しました");
    rerender(
      <PlanPanel
        controls={controls(OK)}
        onClose={vi.fn()}
        onSave={vi.fn()}
        saveState="duplicate"
      />,
    );
    expect(screen.getByTestId("plan-save")).toHaveTextContent("登録済みです");
  });

  it("readOnly はチップ・固定・外す・元に戻す・前提の切り替え・登録ボタンを出さない", () => {
    render(
      <PlanPanel
        controls={controls({ ...PAST, can_undo: true })}
        onClose={vi.fn()}
        readOnly
        onSave={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("plan-chips")).not.toBeInTheDocument();
    expect(screen.queryByTestId("plan-undo")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /固定/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /を外す/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /押すと変えられます/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "このプランを登録" })).not.toBeInTheDocument();
    // カードは出る（過去の日付でも。Review Focus 4）。
    expect(screen.getAllByTestId("plan-slot-card").length).toBeGreaterThan(0);
    expect(screen.getByText("8月10日（日）のプラン")).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------

function sendWithPlan(plan: PlanPayload) {
  return vi.fn(async (_text: string, handlers: ChatStreamHandlers) => {
    handlers.onConversation?.(CONV_ID);
    handlers.onPlan?.(plan);
    handlers.onToken?.("10月18日の日曜はどうでしょう。");
    return DONE;
  });
}

async function openPlan(props: Partial<Parameters<typeof ChatScreen>[0]> = {}) {
  render(<ChatScreen onSend={sendWithPlan(OK)} {...props} />);
  fireEvent.change(screen.getByTestId("chat-input"), {
    target: { value: "今度の土曜、子どもと" },
  });
  fireEvent.click(screen.getByTestId("chat-send"));
  await screen.findByTestId("chat-message-assistant", {}, { timeout: 3000 });
  fireEvent.click(screen.getByTestId("plan-summary-open"));
  return screen.findByTestId("plan-overlay");
}

describe("ChatScreen: 「このプランを登録」", () => {
  it("押すと savePlan(会話の id, snapshot_id) → 「登録しました」", async () => {
    const save = vi.fn().mockResolvedValue({ id: 1, duplicate: false });
    const overlay = await openPlan({ savePlan: save });
    fireEvent.click(within(overlay).getByRole("button", { name: "このプランを登録" }));
    expect(save).toHaveBeenCalledWith(CONV_ID, 42);
    expect(await within(overlay).findByText("登録しました")).toBeInTheDocument();
  });

  it("同じ内容が登録済みなら「登録済みです」", async () => {
    const save = vi.fn().mockResolvedValue({ id: 1, duplicate: true });
    const overlay = await openPlan({ savePlan: save });
    fireEvent.click(within(overlay).getByRole("button", { name: "このプランを登録" }));
    expect(await within(overlay).findByText("登録済みです")).toBeInTheDocument();
  });

  it("失敗は「登録できませんでした」でボタンを残す", async () => {
    const save = vi.fn().mockRejectedValue(new Error("x"));
    const overlay = await openPlan({ savePlan: save });
    fireEvent.click(within(overlay).getByRole("button", { name: "このプランを登録" }));
    expect(await within(overlay).findByText(/登録できませんでした/)).toBeInTheDocument();
    expect(within(overlay).getByRole("button", { name: "このプランを登録" })).toBeEnabled();
  });

  it("401 は onAuthError", async () => {
    const onAuthError = vi.fn();
    const save = vi.fn().mockRejectedValue(new AuthError());
    const overlay = await openPlan({ savePlan: save, onAuthError });
    fireEvent.click(within(overlay).getByRole("button", { name: "このプランを登録" }));
    await waitFor(() => expect(onAuthError).toHaveBeenCalledTimes(1));
  });

  it("プランを直すと（新しい snapshot）登録の表示は戻り、次は新しい snapshot_id で送る", async () => {
    const save = vi.fn().mockResolvedValue({ id: 1, duplicate: false });
    const post = vi.fn().mockResolvedValue(REMOVED);
    const overlay = await openPlan({ savePlan: save, postPlan: post });
    fireEvent.click(within(overlay).getByRole("button", { name: "このプランを登録" }));
    await within(overlay).findByText("登録しました");
    // 設計書 2026-10-20 計画11：組み直す操作はカードの詳細から。
    fireEvent.click(within(within(overlay).getAllByTestId("plan-slot-card")[0]!).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: "詳しく見る" }));
    fireEvent.click(screen.getByRole("button", { name: /を固定する$/ }));
    const again = await within(overlay).findByRole("button", { name: "このプランを登録" });
    fireEvent.click(again);
    expect(save).toHaveBeenLastCalledWith(CONV_ID, 43);
  });

  it("復元した会話は plan.snapshot_id（サーバが載せる会話の最新 snapshot の id）で登録する（M1）", async () => {
    const restored: ConversationDetail = {
      conversation: {
        id: 31,
        title: "今度の日曜",
        started_at: "2026-10-17T01:00:00Z",
        last_at: "2026-10-17T01:05:00Z",
      },
      messages: [
        { id: 1, role: "user", content: "今度の日曜", created_at: "x", meta: {} },
        { id: 2, role: "assistant", content: "どうでしょう。", created_at: "x", meta: { plan: true } },
      ],
      // GET /conversations/{id} は plan にも snapshot_id を載せる（計画3 最終レビュー M1）。
      plan: { ...OK, snapshot_id: 7 },
      snapshot_id: 7,
    };
    const save = vi.fn().mockResolvedValue({ id: 1, duplicate: false });
    render(
      <ChatScreen
        onSend={vi.fn()}
        savePlan={save}
        loadLatest={vi.fn().mockResolvedValue(restored)}
      />,
    );
    fireEvent.click(await screen.findByTestId("plan-summary-open"));
    const overlay = await screen.findByTestId("plan-overlay");
    fireEvent.click(within(overlay).getByRole("button", { name: "このプランを登録" }));
    expect(save).toHaveBeenCalledWith(31, 7);
    expect(await within(overlay).findByText("登録しました")).toBeInTheDocument();
  });

  it("タイムアウトでは「登録中」から抜け、「登録できませんでした」でボタンを押し直せる（I1）", async () => {
    const { fetchMock, fire } = hangingFetch();
    const overlay = await openPlan(); // savePlan は本物（lib/savedPlans）
    const button = within(overlay).getByRole("button", { name: "このプランを登録" });
    fireEvent.click(button);
    expect(fetchMock).toHaveBeenCalledWith("/plans/saved", expect.anything());
    await waitFor(() => expect(button).toBeDisabled());
    await fire();
    expect(await within(overlay).findByText(/登録できませんでした/)).toBeInTheDocument();
    expect(within(overlay).getByRole("button", { name: "このプランを登録" })).toBeEnabled();
  });

  it("同じフレームの2回押しでも POST は1回（M2）", async () => {
    const d = deferred<{ id: number; duplicate: boolean }>();
    const save = vi.fn().mockReturnValue(d.promise);
    const overlay = await openPlan({ savePlan: save });
    const button = within(overlay).getByRole("button", { name: "このプランを登録" });
    act(() => {
      button.click();
      button.click();
    });
    expect(save).toHaveBeenCalledTimes(1);
    await act(async () => d.resolve({ id: 1, duplicate: false }));
    expect(await within(overlay).findByText("登録しました")).toBeInTheDocument();
  });

  it("登録の応答が届く前にプランが変わったら、古い結果は新しいプランに出さない（M2）", async () => {
    const d = deferred<{ id: number; duplicate: boolean }>();
    const save = vi.fn().mockReturnValueOnce(d.promise);
    const post = vi.fn().mockResolvedValue(REMOVED);
    const overlay = await openPlan({ savePlan: save, postPlan: post });
    fireEvent.click(within(overlay).getByRole("button", { name: "このプランを登録" }));
    expect(save).toHaveBeenCalledWith(CONV_ID, 42);
    // 設計書 2026-10-20 計画11：組み直す操作はカードの詳細から。
    fireEvent.click(within(within(overlay).getAllByTestId("plan-slot-card")[0]!).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: "詳しく見る" }));
    fireEvent.click(screen.getByRole("button", { name: /を固定する$/ }));
    await waitFor(() => expect(post).toHaveBeenCalled());
    const again = await within(overlay).findByRole("button", { name: "このプランを登録" });
    await act(async () => d.resolve({ id: 1, duplicate: false }));
    expect(within(overlay).queryByText("登録しました")).not.toBeInTheDocument();
    expect(again).toBeEnabled();
  });
});

describe("ChatScreen: 右上の「登録したプラン」とメニュー", () => {
  const USER = { login_id: "K7M2P9QX", display_name: "はるか" };

  it("登録したプランの旧ボタンをヘッダーから除きメニューを表示", () => {
    render(<ChatScreen onSend={vi.fn()} user={USER} onOpenPlans={vi.fn()} />);
    expect(within(screen.getByTestId("chat-header-actions")).queryByRole("button", { name: "登録したプラン" })).not.toBeInTheDocument();
    expect(screen.getByTestId("sidebar-menu")).toHaveAccessibleName("メニュー");
  });

  it("ID のボタンでメニューを開くと名前・ID・「ログアウト」、Escape で閉じる", () => {
    render(<ChatScreen onSend={vi.fn()} user={USER} onLogout={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "ログアウト" })).not.toBeInTheDocument();
    const toggle = screen.getByTestId("chat-user-menu");
    expect(toggle).toHaveTextContent("はるか");
    expect(toggle).toHaveAccessibleName("はるか さんのアカウント");
    expect(toggle).not.toHaveTextContent("K7M2P9QX");
    expect(toggle).toHaveClass("min-h-[44px]");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("chat-user")).toHaveTextContent("はるか");
    expect(screen.getByRole("button", { name: "ログアウト" })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("button", { name: "ログアウト" })).not.toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------

const LIST: SavedSummary[] = [
  {
    id: 3,
    title: "10月18日（日） 遊佐（吹浦・丸池様）",
    saved_at: "2026-10-17T05:00:00Z",
    date: "2026-10-18",
    area: { id: "yuza", name: "遊佐（吹浦・丸池様）" },
    slots_summary: ["午前 サケの遡上・採捕見学", "昼 旧青山本邸の見学", "午後 丸池様・牛渡川 周辺散策、遊佐町の無料レンタサイクル"],
  },
  {
    id: 2,
    title: "10月11日（日） 象潟",
    saved_at: "2026-10-10T05:00:00Z",
    date: "2026-10-11",
    area: { id: "kisakata", name: "象潟" },
    slots_summary: ["午前 九十九島めぐり"],
  },
  {
    id: 1,
    title: "8月10日（日） 遊佐（吹浦・丸池様）",
    saved_at: "2025-08-01T05:00:00Z",
    date: "2025-08-10",
    area: { id: "yuza", name: "遊佐（吹浦・丸池様）" },
    slots_summary: ["午前 サケの遡上・採捕見学"],
  },
];

/** /plans/saved の偽サーバ。削除すると一覧から消える。 */
function fakeServer(
  over: {
    list?: () => Response;
    detail?: (id: number) => Response;
    del?: (id: number) => Response;
    title?: string;
  } = {},
) {
  let rows = [...LIST];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (url === "/plans/saved" && method === "GET")
      return over.list ? over.list() : json(200, rows);
    const m = url.match(/^\/plans\/saved\/(\d+)$/);
    if (m && method === "GET" && over.detail) return over.detail(Number(m[1]));
    if (m && method === "DELETE" && over.del) return over.del(Number(m[1]));
    if (m && method === "GET")
      return json(200, { id: Number(m[1]), title: over.title ?? "t", saved_at: "x", payload: PAST });
    if (m && method === "DELETE") {
      rows = rows.filter((r) => r.id !== Number(m[1]));
      return new Response(null, { status: 204 });
    }
    return json(404, { detail: "no" });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("SavedPlansScreen（/my-plans）", () => {
  it.each([ ["en", "Oct 23, 7:30 AM"], ["ja", "10/23 07:30"] ] as const)("formats saved timestamps in %s", async (lang, label) => {
    setCurrentLang(lang);
    window.history.replaceState(null, "", "/my-plans");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(200, [{ ...LIST[0], saved_at: "2026-10-22T22:30:00Z" }])));
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    expect((await screen.findByTestId("saved-row")).textContent).toContain(label);
  });

  beforeEach(() => window.history.replaceState(null, "", "/my-plans"));

  it("一覧のタイムアウトは「保存先に接続できません」と再試行（I1）", async () => {
    const { fire } = hangingFetch();
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    expect(await screen.findByText("読み込み中…")).toBeInTheDocument();
    await fire();
    expect(await screen.findByText(unavailableMessage())).toBeInTheDocument();
    vi.restoreAllMocks();
    fakeServer();
    fireEvent.click(screen.getByRole("button", { name: "もう一度試す" }));
    expect(await screen.findAllByTestId("saved-row")).toHaveLength(3);
  });

  it("詳細が 404（別の端末で削除）なら一覧へ戻り、その行を消して「このプランは削除されています」（M5）", async () => {
    fakeServer({ detail: () => json(404, { detail: "見つかりません" }) });
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    fireEvent.click((await screen.findAllByTestId("saved-open"))[1]!);
    expect(await screen.findByText("このプランは削除されています")).toBeInTheDocument();
    expect(screen.queryByTestId("saved-detail")).not.toBeInTheDocument();
    expect(screen.getAllByTestId("saved-row")).toHaveLength(2);
    expect(screen.queryByText("10月11日（日） 象潟")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "もう一度試す" })).not.toBeInTheDocument();
    expect(window.location.pathname).toBe("/my-plans");
  });

  it("削除が 404 なら削除済みとして行を消す（エラーは出さない。M5）", async () => {
    fakeServer({ del: () => json(404, { detail: "見つかりません" }) });
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    const rows = await screen.findAllByTestId("saved-row");
    fireEvent.click(within(rows[1]!).getByRole("button", { name: "削除" }));
    await waitFor(() => expect(screen.getAllByTestId("saved-row")).toHaveLength(2));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("戻るボタン（.back-button）は 44px 以上（M4）", () => {
    const css = readFileSync(path.join(__dirname, "../src/styles/plan.css"), "utf8");
    const block = css.match(/\.back-button \{[^}]*\}/)?.[0] ?? "";
    expect(block).toMatch(/min-height:\s*44px/);
  });
  it("一覧は届いた順（登録の新しい順）に題・登録日時・3枠まで", async () => {
    fakeServer();
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    const rows = await screen.findAllByTestId("saved-row");
    expect(rows).toHaveLength(3);
    expect(rows.map((r) => r.querySelector("h2")?.textContent)).toEqual(
      LIST.map((x) => x.title),
    );
    expect(within(rows[0]!).getAllByTestId("saved-slot-line")).toHaveLength(3);
    expect(rows[0]).toHaveTextContent("丸池様・牛渡川 周辺散策");
    expect(rows[0]).toHaveTextContent("登録");
  });

  it("空なら「まだ登録したプランはありません。相談でプランを組み、「このプランを登録」で残せます」", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(200, [])));
    const onBack = vi.fn();
    render(<SavedPlansScreen onBack={onBack} onAuthError={vi.fn()} />);
    expect(await screen.findByText("まだ登録したプランはありません。相談でプランを組み、「このプランを登録」で残せます")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "相談を始める" }));
    expect(onBack).toHaveBeenCalledOnce();
  });

  it("開くと登録時の payload を読み取り専用で描く（過去の日付でもカード。Review Focus 4）", async () => {
    const fetchMock = fakeServer();
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    fireEvent.click((await screen.findAllByTestId("saved-open"))[2]!);
    const panel = await screen.findByTestId("plan-panel");
    expect(fetchMock).toHaveBeenCalledWith("/plans/saved/1", expect.anything());
    expect(within(panel).getByRole("heading", { level: 2, name: "t" })).toBeInTheDocument();
    expect(within(panel).getAllByTestId("plan-slot-card")[0]).toHaveTextContent(
      PAST.slots[0]!.title,
    );
    expect(within(panel).queryByTestId("plan-chips")).not.toBeInTheDocument();
    expect(within(panel).queryByTestId("plan-undo")).not.toBeInTheDocument();
    expect(within(panel).queryByTestId("plan-change-bar")).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: /を外す/ })).not.toBeInTheDocument();
    // 一覧へ戻る。
    fireEvent.click(screen.getByRole("button", { name: "一覧へ戻る" }));
    expect(await screen.findAllByTestId("saved-row")).toHaveLength(3);
  });

  it("詳細の見出しは登録した（改名した）名前で、日付は副題に出す", async () => {
    fakeServer({ title: "秋の家族旅行" });
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    fireEvent.click((await screen.findAllByTestId("saved-open"))[2]!);
    const panel = await screen.findByTestId("plan-panel");
    expect(within(panel).getByRole("heading", { level: 2, name: "秋の家族旅行" })).toBeInTheDocument();
    expect(within(panel).getByText("8月10日（日）")).toBeInTheDocument();
  });

  it("詳細の名前が既定の題（日付入り）なら、副題に日付を重ねない", async () => {
    fakeServer({ title: "8月10日（日） 遊佐" });
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    fireEvent.click((await screen.findAllByTestId("saved-open"))[2]!);
    const panel = await screen.findByTestId("plan-panel");
    expect(within(panel).getByRole("heading", { level: 2, name: "8月10日（日） 遊佐" })).toBeInTheDocument();
    expect(within(panel).queryByText("8月10日（日）")).not.toBeInTheDocument();
  });

  it("確認なしで削除し、一覧から消える", async () => {
    const confirmSpy = vi.spyOn(window, "confirm");
    const fetchMock = fakeServer();
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    const rows = await screen.findAllByTestId("saved-row");
    fireEvent.click(within(rows[1]!).getByRole("button", { name: "削除" }));
    await waitFor(() => expect(screen.getAllByTestId("saved-row")).toHaveLength(2));
    expect(fetchMock).toHaveBeenCalledWith("/plans/saved/2", expect.objectContaining({ method: "DELETE" }));
    expect(confirmSpy).not.toHaveBeenCalled();
  });

  it("401 は onAuthError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    const onAuthError = vi.fn();
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={onAuthError} />);
    await waitFor(() => expect(onAuthError).toHaveBeenCalledTimes(1));
  });

  it("5xx は「保存先に接続できません」と再試行", async () => {
    let fail = true;
    fakeServer({ list: () => (fail ? json(503, { detail: "db" }) : json(200, LIST)) });
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    expect(await screen.findByText(unavailableMessage())).toBeInTheDocument();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "もう一度試す" }));
    expect(await screen.findAllByTestId("saved-row")).toHaveLength(3);
  });

  it("「チャットへ戻る」で onBack", async () => {
    fakeServer();
    const onBack = vi.fn();
    render(<SavedPlansScreen onBack={onBack} onAuthError={vi.fn()} />);
    await screen.findAllByTestId("saved-row");
    fireEvent.click(screen.getByRole("button", { name: "チャットへ戻る" }));
    expect(onBack).toHaveBeenCalledTimes(1);
  });
});

// ---------------------------------------------------------------------------

describe("App: /my-plans", () => {
  const ME = { login_id: "K7M2P9QX", display_name: "はるか", lang: "ja" };
  beforeEach(() => window.history.replaceState(null, "", "/"));

  it("未ログインで /my-plans → /login", async () => {
    window.history.replaceState(null, "", "/my-plans");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    render(<App />);
    expect(await screen.findByLabelText("登録した呼び名")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
  });

  /** /auth/me・一覧・詳細だけ答える偽サーバ（会話は無い）。 */
  function appServer() {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/auth/me") return json(200, ME);
        if (url === "/plans/saved") return json(200, LIST);
        if (url === "/conversations") return json(200, []);
        const m = url.match(/^\/plans\/saved\/(\d+)$/);
        if (m) return json(200, { id: Number(m[1]), title: "t", saved_at: "x", payload: PAST });
        return json(404, { detail: "no conversation" });
      }),
    );
  }

  /** ブラウザの「戻る」：URL が先に変わり、popstate が届く。 */
  function browserBack(to: string) {
    act(() => {
      window.history.replaceState(null, "", to);
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
  }

  it("チャットから「登録したプラン」で push、「チャットへ戻る」は history.back()（/ が2つ積まれない。M3）", async () => {
    appServer();
    render(<App />);
    const push = vi.spyOn(window.history, "pushState");
    fireEvent.click(await screen.findByTestId("sidebar-menu"));
    fireEvent.click((await screen.findAllByTestId("sidebar-saved-row"))[0]!);
    await screen.findByTestId("plan-panel");
    expect(window.location.pathname).toBe(`/my-plans/${LIST[0]!.id}`);
    expect(push).toHaveBeenCalledTimes(1);
    const replace = vi.spyOn(window.history, "replaceState");
    const back = vi.spyOn(window.history, "back").mockImplementation(() => browserBack("/"));
    fireEvent.click(screen.getByRole("button", { name: "チャットへ戻る" }));
    expect(await screen.findByTestId("chat-screen")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
    expect(back).toHaveBeenCalledTimes(1);
    expect(push).toHaveBeenCalledTimes(1);
    // replace は browserBack が URL を変えた1回だけ（アプリは / を replace しない）。
    expect(replace).toHaveBeenCalledTimes(1);
  });

  it("/my-plans を直接開いたときの「チャットへ戻る」は / に replace（M3）", async () => {
    window.history.replaceState(null, "", "/my-plans");
    appServer();
    render(<App />);
    await screen.findAllByTestId("saved-row");
    const replace = vi.spyOn(window.history, "replaceState");
    const back = vi.spyOn(window.history, "back");
    fireEvent.click(screen.getByRole("button", { name: "チャットへ戻る" }));
    expect(await screen.findByTestId("chat-screen")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
    expect(replace).toHaveBeenCalledWith(null, "", "/");
    expect(back).not.toHaveBeenCalled();
  });

  it("一覧 → 詳細は /my-plans/{id} へ push、ブラウザの「戻る」で一覧に戻る（M3）", async () => {
    window.history.replaceState(null, "", "/my-plans");
    appServer();
    render(<App />);
    const push = vi.spyOn(window.history, "pushState");
    fireEvent.click((await screen.findAllByTestId("saved-open"))[2]!);
    expect(await screen.findByTestId("saved-detail")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/my-plans/1");
    expect(push).toHaveBeenCalledWith(null, "", "/my-plans/1");
    browserBack("/my-plans");
    await waitFor(() => expect(screen.queryByTestId("saved-detail")).not.toBeInTheDocument());
    expect(screen.getAllByTestId("saved-row")).toHaveLength(3);
  });

  it("詳細の「一覧へ戻る」は push で来たなら history.back()、直接開いたなら /my-plans に replace（M3）", async () => {
    window.history.replaceState(null, "", "/my-plans");
    appServer();
    const { unmount } = render(<App />);
    fireEvent.click((await screen.findAllByTestId("saved-open"))[2]!);
    await screen.findByTestId("saved-detail");
    const back = vi.spyOn(window.history, "back").mockImplementation(() => browserBack("/my-plans"));
    fireEvent.click(screen.getByRole("button", { name: "一覧へ戻る" }));
    expect(await screen.findAllByTestId("saved-row")).toHaveLength(3);
    expect(back).toHaveBeenCalledTimes(1);
    unmount();
    back.mockRestore();

    // 詳細の URL を直接開いた（再読込など）。
    window.history.replaceState(null, "", "/my-plans/1");
    render(<App />);
    expect(await screen.findByTestId("saved-detail")).toBeInTheDocument();
    const replace = vi.spyOn(window.history, "replaceState");
    const back2 = vi.spyOn(window.history, "back");
    fireEvent.click(screen.getByRole("button", { name: "一覧へ戻る" }));
    expect(await screen.findAllByTestId("saved-row")).toHaveLength(3);
    expect(replace).toHaveBeenCalledWith(null, "", "/my-plans");
    expect(back2).not.toHaveBeenCalled();
  });
});
