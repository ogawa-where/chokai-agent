// プランの登録とマイプラン（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §5.1・
// 計画3 Task 3）のテスト。
// 器: backend の計画エンジンで作った本物の応答（test/fixtures/plan_ok.json）。
// Leaflet は jsdom で動かないので、地図は何もしない偽物に差し替える。
import { cloneElement, isValidElement, type ReactElement } from "react";
import { fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import okFixture from "./fixtures/plan_ok.json";
import removedFixture from "./fixtures/plan_removed.json";

import App from "../src/app/App";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { PlanPanel, type PlanControls } from "../src/app/components/PlanPanel";
import { SavedPlansScreen } from "../src/app/components/SavedPlansScreen";
import { AuthError, UNAVAILABLE_MESSAGE } from "../src/app/lib/auth";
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
    attributionControl: { setPrefix: () => {}, addAttribution: () => {} },
    setView: () => {},
    fitBounds: () => {},
    panTo: () => {},
    invalidateSize: () => {},
    remove: () => {},
  };
  const layer = { addTo: () => layer, clearLayers: () => {} };
  const marker = () => {
    const m = {
      on: () => m,
      addTo: () => m,
      setIcon: () => {},
      setZIndexOffset: () => {},
      getLatLng: () => ({ lat: 0, lng: 0 }),
    };
    return m;
  };
  return {
    map: () => map,
    tileLayer: () => ({ addTo: () => undefined }),
    layerGroup: () => layer,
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
    canUndo: false,
    onAction: vi.fn(),
    onUndo: vi.fn(),
    ...over,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

// ---------------------------------------------------------------------------

describe("lib/savedPlans", () => {
  it("savePlan は {conversation_id, snapshot_id} を Cookie 付きで POST、201 は duplicate=false", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(201, { id: 3 }));
    vi.stubGlobal("fetch", fetchMock);
    expect(await savePlan(5, 42)).toEqual({ id: 3, duplicate: false });
    const [url, init] = fetchMock.mock.calls[0];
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
});

// ---------------------------------------------------------------------------

describe("PlanPanel: 登録ボタンと読み取り専用", () => {
  it("status ok と snapshot_id があれば「このプランを登録」（44px 以上）、押すと onSave", () => {
    const onSave = vi.fn();
    render(<PlanPanel controls={controls(OK)} onClose={vi.fn()} onSave={onSave} saveState="idle" />);
    const button = screen.getByRole("button", { name: "このプランを登録" });
    expect(button).toHaveStyle({ minHeight: "44px" });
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
        controls={controls(PAST, { canUndo: true })}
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
    expect(screen.getByText("8月10日（日）")).toBeInTheDocument();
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
    fireEvent.click(within(overlay).getByRole("button", { name: "もっと楽に" }));
    const again = await within(overlay).findByRole("button", { name: "このプランを登録" });
    fireEvent.click(again);
    expect(save).toHaveBeenLastCalledWith(CONV_ID, 43);
  });

  it("復元した会話は ConversationDetail.snapshot_id で登録する（保存した payload は snapshot_id: null）", async () => {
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
      plan: { ...OK, snapshot_id: null },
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
  });
});

describe("ChatScreen: 右上の「マイプラン」とメニュー", () => {
  const USER = { login_id: "K7M2P9QX", display_name: "はるか" };

  it("「マイプラン」（44px 以上）が右の並びの先頭、押すと onOpenPlans", () => {
    const onOpenPlans = vi.fn();
    render(
      <ChatScreen onSend={vi.fn()} user={USER} onLogout={vi.fn()} onOpenPlans={onOpenPlans} />,
    );
    const button = screen.getByRole("button", { name: "マイプラン" });
    expect(button).toHaveClass("min-h-[44px]");
    const group = screen.getByTestId("chat-header-actions");
    expect(group.querySelector("button")).toBe(button);
    fireEvent.click(button);
    expect(onOpenPlans).toHaveBeenCalledTimes(1);
  });

  it("ID のボタンでメニューを開くと名前・ID・「ログアウト」、Escape で閉じる", () => {
    render(<ChatScreen onSend={vi.fn()} user={USER} onLogout={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "ログアウト" })).not.toBeInTheDocument();
    const toggle = screen.getByTestId("chat-user-menu");
    expect(toggle).toHaveTextContent("K7M2P9QX");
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
function fakeServer(over: { list?: () => Response } = {}) {
  let rows = [...LIST];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (url === "/plans/saved" && method === "GET")
      return over.list ? over.list() : json(200, rows);
    const m = url.match(/^\/plans\/saved\/(\d+)$/);
    if (m && method === "GET")
      return json(200, { id: Number(m[1]), title: "t", saved_at: "x", payload: PAST });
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
  it("一覧は届いた順（登録の新しい順）に題・登録日時・3枠まで", async () => {
    fakeServer();
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    const rows = await screen.findAllByTestId("saved-row");
    expect(rows).toHaveLength(3);
    expect(rows.map((r) => r.querySelector("h2")?.textContent)).toEqual(
      LIST.map((x) => x.title),
    );
    expect(within(rows[0]).getAllByTestId("saved-slot-line")).toHaveLength(3);
    expect(rows[0]).toHaveTextContent("丸池様・牛渡川 周辺散策");
    expect(rows[0]).toHaveTextContent("登録");
  });

  it("空なら「登録したプランはまだありません」", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(200, [])));
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    expect(await screen.findByText("登録したプランはまだありません")).toBeInTheDocument();
  });

  it("開くと登録時の payload を読み取り専用で描く（過去の日付でもカード。Review Focus 4）", async () => {
    const fetchMock = fakeServer();
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    fireEvent.click((await screen.findAllByTestId("saved-open"))[2]);
    const panel = await screen.findByTestId("plan-panel");
    expect(fetchMock).toHaveBeenCalledWith("/plans/saved/1", expect.anything());
    expect(within(panel).getByText("8月10日（日）")).toBeInTheDocument();
    expect(within(panel).getAllByTestId("plan-slot-card")[0]).toHaveTextContent(
      PAST.slots[0].title,
    );
    expect(within(panel).queryByTestId("plan-chips")).not.toBeInTheDocument();
    expect(within(panel).queryByTestId("plan-undo")).not.toBeInTheDocument();
    expect(within(panel).queryByTestId("plan-change-bar")).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: /を外す/ })).not.toBeInTheDocument();
    // 一覧へ戻る。
    fireEvent.click(screen.getByRole("button", { name: "一覧へ戻る" }));
    expect(await screen.findAllByTestId("saved-row")).toHaveLength(3);
  });

  it("削除は2段階（confirm() を使わない）。「やめる」で戻り、「削除する」で一覧から消える", async () => {
    const confirmSpy = vi.spyOn(window, "confirm");
    const fetchMock = fakeServer();
    render(<SavedPlansScreen onBack={vi.fn()} onAuthError={vi.fn()} />);
    const rows = await screen.findAllByTestId("saved-row");
    fireEvent.click(within(rows[1]).getByRole("button", { name: "削除" }));
    fireEvent.click(within(rows[1]).getByRole("button", { name: "やめる" }));
    expect(within(rows[1]).getByRole("button", { name: "削除" })).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, i]) => i?.method === "DELETE")).toBe(false);

    fireEvent.click(within(rows[1]).getByRole("button", { name: "削除" }));
    fireEvent.click(within(rows[1]).getByRole("button", { name: "削除する" }));
    await waitFor(() => expect(screen.getAllByTestId("saved-row")).toHaveLength(2));
    expect(screen.queryByText("10月11日（日） 象潟")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/plans/saved/2",
      expect.objectContaining({ method: "DELETE" }),
    );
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
    expect(await screen.findByText(UNAVAILABLE_MESSAGE)).toBeInTheDocument();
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
    expect(await screen.findByLabelText("ログイン ID")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
  });

  it("「マイプラン」で /my-plans、「チャットへ戻る」で / に replace", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url === "/auth/me"
          ? json(200, ME)
          : url === "/plans/saved"
            ? json(200, LIST)
            : json(404, { detail: "no conversation" }),
      ),
    );
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "マイプラン" }));
    expect(await screen.findAllByTestId("saved-row")).toHaveLength(3);
    expect(window.location.pathname).toBe("/my-plans");
    const replace = vi.spyOn(window.history, "replaceState");
    fireEvent.click(screen.getByRole("button", { name: "チャットへ戻る" }));
    expect(await screen.findByTestId("chat-screen")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
    expect(replace).toHaveBeenCalled();
  });
});
