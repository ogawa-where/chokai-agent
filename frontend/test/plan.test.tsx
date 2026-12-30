import { getChatInput, getChatSend } from "./helpers/chat";
// 1日プランの画面のテスト。
// 器: backend の計画エンジンで作った本物の応答（test/fixtures/plan_*.json）。
// Leaflet は jsdom で動かないので、地図は呼び出しを記録するだけの偽物に差し替える。
import { openConditionRow } from "./helpers/conditions";
import { cloneElement, isValidElement, type ReactElement } from "react";
import { act, fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import okFixture from "./fixtures/plan_ok.json";
import removedFixture from "./fixtures/plan_removed.json";
import needDateFixture from "./fixtures/plan_need_date.json";
import tozanFixture from "./fixtures/plan_tozan.json";
import dayOverFixture from "./fixtures/plan_day_over.json";

import { LangProvider } from "../src/app/lib/i18n";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { PlanPanel, PlanSummaryCard, type PlanControls } from "../src/app/components/PlanPanel";
import type { ChatStreamHandlers, DonePayload } from "../src/app/lib/chat-stream";
import { sendChatStream } from "../src/app/lib/chat-stream";
import type { ConversationDetail } from "../src/app/lib/conversations";
import { groupSlots, postPlan, type PlanAction, type PlanPayload } from "../src/app/lib/plan";

// 読み込み中は composer が押せない。描画の直後に打つテストのため、
// 「会話なし」をその場で（同期で）返す thenable にする。Promise だと解決が次の tick になる。
const noConversationNow = () => ({ then: (ok: (v: null) => unknown) => ok(null) }) as unknown as Promise<null>;

// ChatScreen は loadLatest を渡されないと本物の fetch で最新の会話を取りに行く。jsdom で
// 実ネットワークに触れないよう、指定の無い描画では「会話なし」を既定にする。
function render(ui: ReactElement) {
  if (isValidElement<{ loadLatest?: unknown }>(ui) && ui.type === ChatScreen && ui.props.loadLatest === undefined) {
    return rtlRender(cloneElement(ui, { loadLatest: noConversationNow }));
  }
  return rtlRender(ui);
}

const leaflet = vi.hoisted(() => {
  const calls = {
    markers: [] as { latlng: [number, number]; title: string }[],
    polylines: 0,
    fitBounds: 0,
    panTo: 0,
  };
  const handlers = new Map<number, () => void>();
  const chain = <T extends object>(o: T) => o;
  const map = {
    off: vi.fn(),
    latLngToContainerPoint: ([lat, lon]: [number, number]) => ({ x: lon * 10000, y: -lat * 10000 }),
    project: ([lat, lon]: [number, number]) => ({ x: lon * 10000, y: -lat * 10000 }),
    attributionControl: chain({ setPrefix: vi.fn(), addAttribution: vi.fn() }),
    setView: vi.fn(),
    getZoom: () => 12,
    getBoundsZoom: () => 12,
    fitBounds: vi.fn(() => {
      calls.fitBounds += 1;
    }),
    panTo: vi.fn(() => {
      calls.panTo += 1;
    }),
    invalidateSize: vi.fn(),
    remove: vi.fn(),
    on: vi.fn(),
  };
  let layerCount = 0;
  const pinLayer = { addTo: () => pinLayer, clearLayers: vi.fn(), remove: vi.fn() };
  const layer = { addTo: () => layer, clearLayers: vi.fn() };
  const api = {
    map: vi.fn(() => {
      layerCount = 0;
      return map;
    }),
    tileLayer: vi.fn((url: string, opts: { attribution: string }) => ({
      url,
      opts,
      addTo: () => undefined,
    })),
    layerGroup: vi.fn(() => (layerCount++ === 0 ? layer : pinLayer)),
    divIcon: vi.fn((o: { html: string }) => o),
    latLng: vi.fn((lat: number, lon: number) => ({ lat, lng: lon })),
    latLngBounds: vi.fn((x: unknown) => x),
    polyline: vi.fn(() => {
      calls.polylines += 1;
      return { addTo: () => undefined };
    }),
    marker: vi.fn((latlng: [number, number], opts: { title: string }) => {
      calls.markers.push({ latlng, title: opts.title });
      // title に含む番号ごとに、押した時の処理を引けるようにする。
      const nos = opts.title.split("、").map((entry) => Number(entry.split(" ")[0]));
      const m = {
        getElement: () => document.createElement("button"),
        on: (_ev: string, fn: () => void) => {
          for (const no of nos) handlers.set(no, fn);
          return m;
        },
        addTo: () => m,
        setIcon: vi.fn(),
        setOpacity: vi.fn(),
        setZIndexOffset: vi.fn(),
        getLatLng: () => ({ lat: latlng[0], lng: latlng[1] }),
      };
      return m;
    }),
  };
  return { api, calls, handlers, map };
});

vi.mock("leaflet", () => ({ ...leaflet.api, default: leaflet.api }));
vi.mock("leaflet/dist/leaflet.css", () => ({}));

function rebuildTomorrow() {
  openConditionRow("date");
  fireEvent.click(screen.getByRole("button", { name: "明日" }));
  fireEvent.click(screen.getByRole("button", { name: "決定" }));
  fireEvent.click(screen.getByTestId("conditions-rebuild"));
}

const OK = { ...okFixture } as PlanPayload;
const REMOVED = removedFixture as unknown as PlanPayload;
const NEED_DATE = needDateFixture as unknown as PlanPayload;
const TOZAN = tozanFixture as unknown as PlanPayload;
const DAY_OVER = dayOverFixture as unknown as PlanPayload;

const DONE: DonePayload = {
  finish_reason: "stop",
  citations: [],
  tool_calls: 1,
  context_chars_used: 0,
};

function setDesktop(desktop: boolean) {
  window.matchMedia = (query: string) => ({
    matches: desktop && query.includes("min-width"),
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  });
}

const originalMatchMedia = window.matchMedia;
beforeEach(() => {
  leaflet.calls.markers = [];
  leaflet.calls.polylines = 0;
  leaflet.calls.fitBounds = 0;
  leaflet.calls.panTo = 0;
  leaflet.handlers.clear();
});
afterEach(() => {
  window.matchMedia = originalMatchMedia;
  vi.unstubAllGlobals();
});

/** サーバが新しく作った会話の id（応答ヘッダ X-Conversation-Id の役）。 */
const CONV_ID = 5;

/** onSend が 会話 id → plan イベント → token → done を流す。 */
function sendWithPlan(plan: PlanPayload, text = "10月18日の日曜はどうでしょう。") {
  return vi.fn(async (_text: string, handlers: ChatStreamHandlers) => {
    handlers.onConversation?.(CONV_ID);
    handlers.onPlan?.(plan);
    handlers.onToken?.(text);
    return DONE;
  });
}

async function startPlan(plan: PlanPayload, postPlanMock = vi.fn()) {
  const onSend = sendWithPlan(plan);
  render(<ChatScreen onSend={onSend} postPlan={postPlanMock} />);
  fireEvent.change(getChatInput(), {
    target: { value: "今度の日曜、子どもと" },
  });
  fireEvent.click(getChatSend());
  await screen.findByTestId("chat-plan-block");
  // タイプライターが吐き切って応答が確定するまで（それまでは操作できない）。
  await screen.findByTestId("chat-message-assistant", {}, { timeout: 3000 });
  return { onSend, postPlanMock };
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

describe("SSE の plan イベントと /plan", () => {
  function eventStream(chunks: string[]): Response {
    const encoder = new TextEncoder();
    return new Response(
      new ReadableStream({
        start(c) {
          for (const x of chunks) c.enqueue(encoder.encode(x));
          c.close();
        },
      }),
      { status: 200, headers: { "content-type": "text/event-stream" } },
    );
  }

  it("plan イベントを onPlan に渡し、本文より先に届く順を保つ", async () => {
    const order: string[] = [];
    const json = JSON.stringify(OK);
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          eventStream([
            `event: plan\ndata: ${json.slice(0, 500)}`,
            `${json.slice(500)}\n\n`,
            'event: token\ndata: {"text":"どうぞ"}\n\n',
            `event: done\ndata: ${JSON.stringify(DONE)}\n\n`,
          ]),
        ),
    );
    await sendChatStream("x", null, {
      onPlan: (p) => order.push(`plan:${p.area?.id}`),
      onToken: (t) => order.push(`token:${t}`),
    });
    expect(order).toEqual(["plan:yuza", "token:どうぞ"]);
  });

  it("postPlan は {conversation_id, action} を Cookie 付きで送り、plan を取り出す", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          plan: REMOVED,
          snapshot_id: 2,
          conversation_id: CONV_ID,
          reply_highlights: [{ start: 0, end: 2, kind: "plan", text: "変更" }],
        }),
        { status: 200 },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    const action: PlanAction = {
      kind: "remove",
      activity_id: "ACT-0905",
      reason: "visited",
    };
    const got = await postPlan(CONV_ID, action);
    expect(fetchMock.mock.calls[0]![0]).toBe("/plan");
    const init = fetchMock.mock.calls[0]![1] as RequestInit;
    expect(init.credentials).toBe("include");
    expect(JSON.parse(String(init.body))).toEqual({ conversation_id: CONV_ID, action });
    expect(got.change_note).toBe(REMOVED.change_note);
    expect(got.reply_highlights).toEqual([{ start: 0, end: 2, kind: "plan", text: "変更" }]);
  });

  it("/plan の 200 でも plan を含まない本文なら、TypeError ではなく読み取れなかった旨の Error にする", async () => {
    for (const body of ["", "null", "{}", '{"plan": 3}']) {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(body, { status: 200 })));
      const error = await postPlan(CONV_ID, { kind: "remove", activity_id: "ACT-0905", reason: "visited" }).catch(
        (e: unknown) => e,
      );
      expect(error).toBeInstanceOf(Error);
      expect(error).not.toBeInstanceOf(TypeError);
      expect((error as Error).message).toBe(
        "答えを表示できませんでした。届いた内容を読み取れなかったため、もう一度送ってください。",
      );
    }
  });

  it("/plan の 422 は ApiError の detail を出す", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "チップが不正です: x" }), {
          status: 422,
        }),
      ),
    );
    await expect(postPlan(CONV_ID, { kind: "chip", chip_id: "x" })).rejects.toThrow("チップが不正です: x");
  });
});

describe("枠のまとめ方", () => {
  it("同じ枠に2件（order_in_slot）入っても1つの見出しの下に並べる", () => {
    const a = OK.slots[0]!;
    const slots = [
      { ...a, no: 1, order_in_slot: 1 },
      { ...a, no: 2, order_in_slot: 2, activity_id: "ACT-X", title: "二つ目" },
      { ...OK.slots[1]!, no: 3 },
      { ...OK.slots[2]!, no: 4 },
    ];
    const g = groupSlots(slots);
    expect(g.map((x) => [x.heading, x.items.map((i) => i.no)])).toEqual([
      ["午前", [1, 2]],
      ["昼", [3]],
      ["午後", [4]],
    ]);
  });

  it("3枠を使う体験は「午前〜午後」", () => {
    expect(groupSlots(TOZAN.slots)[0]!.heading).toBe("午前〜午後");
  });
});

describe("PlanPanel（パソコン）", () => {
  it("見出し・前提・天気・カード・地図の注記を出す", async () => {
    render(<PlanPanel controls={controls(OK)} onClose={vi.fn()} />);
    const panel = screen.getByTestId("plan-panel");
    expect(within(panel).getByRole("heading", { level: 2 })).toHaveTextContent("10月18日（日）");
    expect(within(panel).getByText("エリア：遊佐（吹浦・丸池様）")).toBeInTheDocument();
    // 条件と詳細は行程から移す。
    expect(screen.queryByTestId("plan-assumptions")).toBeNull();
    expect(screen.getByTestId("plan-weather")).toHaveTextContent("10%");
    expect(screen.getByTestId("plan-weather")).toHaveAttribute("aria-label", "晴れ・降水確率10%");
    expect(screen.getByTestId("plan-weather").querySelector(".lucide-sun")).not.toBeNull();
    expect(screen.getByTestId("plan-weather").querySelector(".lucide-umbrella")).not.toBeNull();
    expect(screen.queryByTestId("plan-travel-note")).toBeNull();
    expect(screen.queryByText("この日のテーマ")).toBeNull();
    const cards = screen.getAllByTestId("plan-slot-card");
    expect(cards.map((c) => c.getAttribute("data-no"))).toEqual(["1", "2", "3", "4"]);
    expect(cards[0]).toHaveTextContent(OK.slots[0]!.reason!.clauses![0]!);
    expect(within(cards[0]!).queryByRole("link")).toBeNull();
    expect(screen.getByTestId("plan-notices-line")).toHaveTextContent(`当日の注意 ${OK.day_checks.length} 件`);
    expect(screen.queryByTestId("plan-map-caption")).toBeNull();

    // 見出しは 午前／昼／午後。午後は2件（order_in_slot 1・2）を同じ見出しの下に並べる。
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["午前", "昼", "午後"]);
    const afternoon = screen.getAllByRole("heading", { level: 3 })[2]!.parentElement!;
    expect(
      within(afternoon)
        .getAllByTestId("plan-slot-card")
        .map((c) => c.getAttribute("data-no")),
    ).toEqual(["3", "4"]);
    // 公式・地図リンクは詳細へ移る。
    fireEvent.click(within(cards[0]!).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: "詳しく見る" }));
    expect(within(screen.getByRole("dialog")).getByRole("link", { name: /Google マップで開く/ })).toHaveAttribute(
      "href",
      OK.slots[0]!.maps_url!,
    );
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "閉じる" }));
    // 地図（遅延読み込み）: 番号ピン・直線・範囲合わせ・地理院と OSM の出典。
    // ①（サケの採捕場）と③（丸池様）は約60m なので1つのピン「1・3」にまとめる。
    await screen.findByTestId("plan-map");
    expect(
      leaflet.calls.markers.map((m) =>
        m.title
          .split("、")
          .map((entry) => entry.split(" ")[0])
          .join("・"),
      ),
    ).toEqual(["1・3", "2", "4"]);
    expect(leaflet.calls.polylines).toBe(0);
    expect(leaflet.calls.fitBounds).toBe(1);
    const tile = leaflet.api.tileLayer.mock.calls[0]!;
    expect(tile[0]).toBe("https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png");
    expect(tile[1].attribution).toContain("地理院タイル");
    expect(tile[1].attribution).toContain("https://maps.gsi.go.jp/development/ichiran.html");
    expect(leaflet.map.attributionControl.addAttribution).toHaveBeenCalledWith(
      expect.stringContaining("OpenStreetMap"),
    );
  });

  it("注意は3段階の色分けで、理由は開いて読む。たたまれた確認は件数で出す", () => {
    render(<PlanPanel controls={controls(TOZAN)} onClose={vi.fn()} />);
    fireEvent.click(within(screen.getByTestId("plan-slot-card")).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: "詳しく見る" }));
    const card = screen.getByRole("dialog");
    const caution = within(card)
      .getAllByTestId("plan-notice")
      .find((n) => n.getAttribute("data-level") === "caution")!;
    expect(caution).toHaveClass("notice-caution");
    expect(within(caution).getByText("注意")).toBeInTheDocument();
    expect(within(caution).getByText("理由").tagName).toBe("SUMMARY");
    expect(within(card).getByText("ほかの確認（7件）")).toBeInTheDocument();
    expect(screen.getByTestId("plan-verdict")).toHaveTextContent("注意");
    // 登山届
    expect(within(screen.getByTestId("plan-tozan")).getByText("登山届が必要です")).toBeInTheDocument();
    expect(within(screen.getByTestId("plan-tozan")).getAllByRole("link")).toHaveLength(4);
  });

  it("行程には前提の選択肢を出さない", () => {
    render(<PlanPanel controls={controls(OK)} onClose={vi.fn()} />);
    expect(screen.queryByTestId("assumption-effort")).toBeNull();
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("固定は pin（枠と体験）、固定中なら unpin", () => {
    const onAction = vi.fn();
    const pinned = {
      ...OK,
      slots: OK.slots.map((s, i) => (i === 2 ? { ...s, pinned: true } : s)),
    };
    render(<PlanPanel controls={controls(pinned, { onAction })} onClose={vi.fn()} />);
    fireEvent.click(within(screen.getAllByTestId("plan-slot-card")[0]!).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: "詳しく見る" }));
    for (const button of screen.getAllByRole("button", { name: /を固定する$|を外す$/ })) {
      expect(button.querySelector("svg")).toBeNull();
    }
    fireEvent.click(
      screen.getByRole("button", {
        name: "「サケの遡上・採捕見学（月光川水系）」を固定する",
      }),
    );
    expect(onAction).toHaveBeenLastCalledWith({
      kind: "pin",
      slot: "morning",
      activity_id: "ACT-0905",
    });
    fireEvent.click(within(screen.getAllByTestId("plan-slot-card")[2]!).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: "詳しく見る" }));
    const unpin = screen.getByRole("button", {
      name: "「丸池様・牛渡川 周辺散策」の固定を外す",
    });
    expect(unpin).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(unpin);
    expect(onAction).toHaveBeenLastCalledWith({ kind: "unpin", slot: "afternoon" });
  });

  it("ピンを押すとカードへ、カードを押すとピンを中央へ", async () => {
    const scroll = vi.spyOn(Element.prototype, "scrollIntoView");
    render(<PlanPanel controls={controls(OK)} onClose={vi.fn()} />);
    await screen.findByTestId("plan-map");
    act(() => leaflet.handlers.get(2)!());
    const cards = screen.getAllByTestId("plan-slot-card");
    expect(scroll.mock.instances.at(-1)).toBe(cards[1]);
    expect(cards[1]).toHaveClass("is-active");
    expect(screen.getByRole("dialog", { name: OK.slots[1]!.title })).toBeInTheDocument();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    fireEvent.click(within(cards[0]!).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: "詳しく見る" }));
    expect(leaflet.map.setView).toHaveBeenCalled();
    scroll.mockRestore();
  });
});

describe("会話の画面とプラン", () => {
  it("パソコン: plan が届くと右にパネルを開き、閉じて開き直せる", async () => {
    setDesktop(true);
    await startPlan(OK);
    expect(screen.getByTestId("plan-panel")).toBeInTheDocument();
    // パネルの開閉でも候補や直し方を会話に出さない。
    expect(screen.queryByTestId("plan-suggestions")).toBeNull();
    expect(screen.queryByTestId("plan-chips")).toBeNull();
    expect(within(screen.getByTestId("plan-panel")).queryByTestId("plan-chips")).toBeNull();
    fireEvent.click(screen.getByTestId("plan-close"));
    expect(screen.queryByTestId("plan-panel")).toBeNull();
    // 閉じても会話の下には何も足さない
    expect(within(screen.getByTestId("chat-plan-block")).queryByTestId("plan-suggestions")).toBeNull();
    for (const button of screen.getAllByRole("button", { name: /^プランを(?:開く|表示)$/ })) {
      expect(button.querySelector("svg")).toBeNull();
    }
    fireEvent.click(screen.getByTestId("plan-reopen"));
    expect(screen.getByTestId("plan-panel")).toBeInTheDocument();
    expect(screen.queryByTestId("plan-suggestions")).toBeNull();
    expect(screen.queryByTestId("plan-chips")).toBeNull();
  });

  it("次の /chat には今回の発話だけを送る（plan_state は添えない）", async () => {
    setDesktop(true);
    const { onSend } = await startPlan(OK);
    fireEvent.change(getChatInput(), {
      target: { value: "もっと静かなところ" },
    });
    fireEvent.click(getChatSend());
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(2));
    // プランの状態は送らない（サーバが会話の最新のスナップショットから組み立てる）。
    expect(onSend.mock.calls[1]).toEqual(["もっと静かなところ", expect.any(Object)]);
  });

  it("外す→理由のチップ4つ→選ぶと /plan に remove を送り、変化の記録を非表示のアンカーとして残す", async () => {
    setDesktop(true);
    const postPlanMock = vi.fn().mockResolvedValue(REMOVED);
    const { onSend } = await startPlan(OK, postPlanMock);
    const panel = screen.getByTestId("plan-panel");
    fireEvent.click(within(within(panel).getAllByTestId("plan-slot-card")[0]!).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: "詳しく見る" }));
    fireEvent.click(
      screen.getByRole("button", {
        name: "「サケの遡上・採捕見学（月光川水系）」を外す",
      }),
    );
    const box = screen.getByTestId("plan-remove-reasons");
    expect(
      within(box)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["興味がない", "きつそう", "行ったことがある", "理由なしで外す", "やめる"]);
    fireEvent.click(within(box).getByRole("button", { name: "興味がない" }));
    expect(postPlanMock).toHaveBeenCalledWith(CONV_ID, {
      kind: "remove",
      activity_id: "ACT-0905",
      reason: "not_interested",
    });
    // /chat には送らない
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(await screen.findByTestId("chat-plan-anchor")).toBeEmptyDOMElement();
    expect(screen.queryByText(/プランを更新しました/)).not.toBeInTheDocument();
    expect(screen.queryByTestId("plan-change-note")).toBeNull();
    expect(within(screen.getByTestId("plan-panel")).getAllByTestId("plan-slot-card")[0]).toHaveTextContent(
      REMOVED.slots[0]!.title,
    );

    // 会話の1行はサーバが保存する。次の /chat には今回の発話だけを送る。
    fireEvent.change(getChatInput(), {
      target: { value: "ありがとう" },
    });
    fireEvent.click(getChatSend());
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(2));
    expect(onSend.mock.calls[1]).toEqual(["ありがとう", expect.any(Object)]);
  });

  it("地点変更は吹き出しを増やさず、新しい snapshot の経路と帰着先を表示する", async () => {
    setDesktop(true);
    const candidate = {
      id: "trail",
      label: "祓川登山口",
      name_en: "Haraigawa Trailhead",
      aliases: ["はらいがわ"],
      kind: "trailhead",
      lat: 39.2,
      lon: 140.1,
    };
    const requests: Record<string, unknown>[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.endsWith("/route/origins")) return new Response(JSON.stringify([candidate]));
        if (url.endsWith("/route")) {
          requests.push(JSON.parse(String(init?.body)));
          return new Response(JSON.stringify({ legs: [], origin: null, error: null }));
        }
        return new Response("{}", { status: 404 });
      }),
    );
    const initial = {
      ...OK,
      plan_state: {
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
      },
    };
    const postPlanMock = vi.fn().mockResolvedValue({
      ...initial,
      snapshot_id: 42,
      reply_message: "帰りの地点を変えました",
      change_note: "帰りの地点を変えました",
      plan_state: {
        ...initial.plan_state,
        destination: { ...candidate, kind: "place", ref: "trail", status: "confirmed", return_trip: true },
      },
      return_leg: { time: "16:00", travel_minutes: 20, label: "祓川登山口" },
    });
    await startPlan({ ...initial, snapshot_id: 41 }, postPlanMock);
    const before = screen.getAllByTestId("chat-message-assistant").length;
    openConditionRow("origin", screen.getByTestId("plan-panel"));
    fireEvent.click(screen.getByRole("switch", { name: "出発地と同じ" }));
    fireEvent.click(await screen.findByRole("button", { name: /祓川登山口/ }));
    expect(postPlanMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "決定" }));
    expect(postPlanMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "この条件で組み直す" }));
    await waitFor(() =>
      expect(postPlanMock).toHaveBeenCalledWith(CONV_ID, {
        kind: "set_conditions",
        items: [{ key: "destination", value: "trail" }],
      }),
    );
    await waitFor(() =>
      expect(requests.some((request) => request.snapshot_id === 42 && request.trigger === "auto")).toBe(true),
    );
    expect(screen.getAllByTestId("chat-message-assistant")).toHaveLength(before);
    expect(screen.queryByText("帰りの地点を変えました")).toBeNull();
    expect(screen.queryByTestId("plan-change-bar")).toBeNull();
    expect(screen.getByTestId("plan-panel")).toHaveTextContent("祓川登山口");
  });

  it.each([true, false])("パソコン=%s でも元に戻すと変化の帯を表示しない", async (desktop) => {
    setDesktop(desktop);
    const postPlanMock = vi.fn();
    await startPlan({ ...OK, can_undo: true, change_note: "人数を2人にしました" }, postPlanMock);
    if (!desktop) fireEvent.click(screen.getByTestId("plan-summary-open"));
    expect(screen.queryByTestId("plan-undo")).toBeNull();
    expect(screen.queryByTestId("plan-change-bar")).toBeNull();
    expect(postPlanMock).not.toHaveBeenCalled();
  });

  it.each([true, false])("パソコン=%s: プランの後に候補も直し方も出さない", async (desktop) => {
    setDesktop(desktop);
    const postPlanMock = vi.fn();
    await startPlan(OK, postPlanMock);
    expect(screen.queryByTestId("plan-suggestions")).toBeNull();
    expect(screen.queryByTestId("plan-chips")).toBeNull();
    expect(screen.queryByText("次に送る言葉の候補")).toBeNull();
    expect(screen.queryByText("直し方")).toBeNull();
    expect(postPlanMock).not.toHaveBeenCalled();
  });

  it("/plan が失敗したら会話を汚さずにエラーを出す", async () => {
    setDesktop(true);
    const postPlanMock = vi.fn().mockRejectedValue(new Error("サーバに接続できませんでした。"));
    await startPlan(OK, postPlanMock);
    rebuildTomorrow();
    expect(await within(screen.getByTestId("plan-panel")).findByRole("alert")).toHaveTextContent(
      "プランを更新できませんでした",
    );
    expect(screen.queryByTestId("chat-plan-anchor")).toBeNull();
  });

  it("日付が無いときは会話内の日付フォームから /plan で日付を決める", async () => {
    setDesktop(true);
    const postPlanMock = vi.fn().mockResolvedValue({
      ...OK,
      change_note: "日付を10月18日（日）にしました",
      reply_message: "鳥海山の自然を楽しむ一日です。",
      reply_highlights: [{ start: 0, end: 15, kind: "plan", text: "鳥海山の自然を楽しむ一日です" }],
    });
    await startPlan(NEED_DATE, postPlanMock);
    expect(screen.queryByTestId("plan-panel")).toBeNull();
    expect(screen.getByTestId("chat-plan-notes")).toHaveTextContent("行く日を教えてください");
    // 聞き返しには会話内にフォームを出す。
    fireEvent.click(screen.getByRole("button", { name: "明日（10/12）" })); // サーバの候補の名前（期間の候補を優先）
    fireEvent.click(screen.getByRole("button", { name: "決定" }));
    expect(postPlanMock).toHaveBeenCalledWith(
      CONV_ID,
      {
        kind: "set_condition",
        key: "visit_date",
        value: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
      },
      "10月12日（月）に行きます",
    );
    expect(screen.getAllByTestId("chat-message-user").slice(-1)[0]).toHaveTextContent("10月12日（月）に行きます");
    const reply = await screen.findByText("鳥海山の自然を楽しむ一日です。", { selector: "mark" }, { timeout: 10000 });
    expect(reply).toBeVisible();
  });

  it("need_time は会話内の時刻フォームから /plan で出発と終了を決める", async () => {
    setDesktop(true);
    const NEED_TIME = {
      ...NEED_DATE,
      status: "need_time",
      date_chips: [],
      time_chips: [
        { id: "time:now", label: "今から", minutes: null },
        { id: "time:780", label: "午後から", minutes: 780 },
        { id: "time:840", label: "14時", minutes: 840 },
        { id: "time:900", label: "15時", minutes: 900 },
      ],
      notes: ["何時ごろ出発しますか？"],
    } as unknown as PlanPayload;
    const postPlanMock = vi.fn().mockResolvedValue({ ...OK, change_note: "出発を14:00にしました" });
    await startPlan(NEED_TIME, postPlanMock);
    expect(screen.queryByTestId("plan-panel")).toBeNull();
    expect(screen.getByTestId("chat-plan-notes")).toHaveTextContent("何時ごろ出発しますか？");
    expect(screen.queryByTestId("condition-summary")).toBeNull();
    expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
    fireEvent.click(within(screen.getByTestId("inline-answer")).getByRole("button", { name: "14:00" }));
    fireEvent.click(screen.getByRole("button", { name: "決定" }));
    expect(postPlanMock).toHaveBeenCalledWith(
      CONV_ID,
      {
        kind: "set_conditions",
        items: [
          { key: "start_time", value: 840 },
          { key: "end_time", value: "sunset" },
        ],
      },
      "14時に出発して、日の入りごろまで",
    );
    expect(screen.getAllByTestId("chat-message-user").slice(-1)[0]).toHaveTextContent(
      "14時に出発して、日の入りごろまで",
    );
    await screen.findByTestId("plan-panel");
  });

  it("聞き返しの文はプランの区画だけに出し、同じ文の吹き出しは出さない（スマホで2回並べない）", async () => {
    setDesktop(false);
    const ask = "何時ごろ出発しますか？";
    const NEED_TIME = {
      ...NEED_DATE,
      status: "need_time",
      date_chips: [],
      time_chips: [{ id: "time:780", label: "午後から", minutes: 780 }],
      notes: [ask],
    } as unknown as PlanPayload;
    const onSend = sendWithPlan(NEED_TIME, `${ask}（午後から）`);
    render(<ChatScreen onSend={onSend} />);
    fireEvent.change(getChatInput(), { target: { value: "明日" } });
    fireEvent.click(getChatSend());
    await screen.findByTestId("chat-plan-block");
    await waitFor(() => expect(getChatInput()).not.toBeDisabled(), { timeout: 3000 });
    expect(screen.queryByTestId("chat-streaming")).toBeNull();
    expect(screen.getByTestId("chat-plan-notes")).toHaveTextContent(ask);
    expect(screen.getAllByText(ask, { exact: false })).toHaveLength(1);
    expect(screen.queryByTestId("chat-message-assistant")).toBeNull();
  });

  it.each(["en", "ja"] as const)("%s の聞き返しとヒントは区画に一度ずつ出す（設計書 §4.6）", async (lang) => {
    setDesktop(false);
    const ask = lang === "en" ? "What time will you set off?" : "何時ごろ出発しますか？";
    const hint =
      lang === "en"
        ? "I couldn't read the date or time in your message. Please tap a chip or write it like 'tomorrow' or 'from 2 pm'."
        : "日付や時刻の語句を読み取れませんでした。チップを押すか『明日』『14時から』のように書いてください";
    const payload = {
      ...NEED_DATE,
      status: "need_time",
      date_chips: [],
      time_chips: [{ id: "time:840", label: "2 pm", minutes: 840 }],
      notes: [ask, hint],
    } as unknown as PlanPayload;
    render(
      <LangProvider initial={lang}>
        <ChatScreen loadLatest={noConversationNow} onSend={sendWithPlan(payload, `${ask}\n${hint}`)} />
      </LangProvider>,
    );
    fireEvent.change(getChatInput(), { target: { value: "2" } });
    fireEvent.click(getChatSend());
    await screen.findByTestId("chat-plan-block");
    await waitFor(() => expect(getChatInput()).not.toBeDisabled(), { timeout: 3000 });
    expect(screen.getByTestId("chat-plan-notes").textContent).toBe(`${ask}${lang === "en" ? " " : "　"}${hint}`);
    expect(screen.getAllByText(ask, { exact: false })).toHaveLength(1);
    expect(screen.getAllByText(hint, { exact: false })).toHaveLength(1);
    expect(screen.queryByTestId("chat-streaming")).toBeNull();
    expect(screen.queryByTestId("chat-message-assistant")).toBeNull();
  });

  it("聞き返しのあとに同じターンの事実の段落があれば、問いは隠して段落だけ出す", async () => {
    setDesktop(false);
    const ask = "何時ごろ出発しますか？";
    const NEED_TIME = {
      ...NEED_DATE,
      status: "need_time",
      date_chips: [],
      time_chips: [{ id: "time:780", label: "午後から", minutes: 780 }],
      notes: [ask],
    } as unknown as PlanPayload;
    const fact = "あぽん西浜の営業時間は6:00〜21:30です。";
    const onSend = sendWithPlan(NEED_TIME, `${ask}（午後から）\n\n${fact}`);
    render(<ChatScreen onSend={onSend} />);
    fireEvent.change(getChatInput(), { target: { value: "明日、あぽん西浜は何時まで？" } });
    fireEvent.click(getChatSend());
    await screen.findByTestId("chat-plan-block");
    await waitFor(() => expect(getChatInput()).not.toBeDisabled(), { timeout: 3000 });
    const bubble = screen.getByTestId("chat-message-assistant");
    expect(bubble).toHaveTextContent(fact);
    expect(bubble).not.toHaveTextContent(ask);
    expect(screen.getAllByText(ask, { exact: false })).toHaveLength(1);
  });

  it("day_over も日付を選び直す形で出す", async () => {
    setDesktop(true);
    await startPlan(DAY_OVER);
    expect(DAY_OVER.status).toBe("day_over");
    expect(screen.queryByTestId("plan-panel")).toBeNull();
    expect(screen.getByTestId("chat-plan-notes")).toHaveTextContent(DAY_OVER.notes[0]!);
    expect(screen.queryByTestId("condition-summary")).toBeNull();
    expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
  });

  it("スマホ: 会話の中に要約カード、押すと下からのシート（行程／地図）", async () => {
    setDesktop(false);
    await startPlan(OK);
    expect(screen.queryByTestId("plan-panel")).toBeNull();
    const summary = screen.getByTestId("plan-summary");
    expect(summary).toHaveTextContent("10月18日（日）");
    expect(summary).not.toHaveTextContent(/[①-⑨]/);
    expect(summary.querySelectorAll("li")).toHaveLength(4);
    OK.slots.forEach((slot) => expect(summary).toHaveTextContent(slot.title));
    expect(summary.querySelector(".slot-time")).toBeNull();
    expect(screen.queryByTestId("plan-summary-cautions")).toBeNull();

    fireEvent.click(screen.getByTestId("plan-summary-open"));
    const overlay = screen.getByRole("dialog", { name: "プラン" });
    expect(overlay).toHaveClass("h-[88dvh]", "rounded-t-[24px]");
    expect(overlay.parentElement).toHaveClass("bg-black/30");
    expect(screen.getByTestId("plan-overlay-back")).toHaveTextContent("会話に戻る");
    expect(screen.getByTestId("plan-overlay-back")).toHaveFocus();
    expect(within(overlay).queryByRole("tab")).toBeNull();
    expect(within(overlay).getAllByTestId("plan-slot-card")).toHaveLength(4);
    expect(await within(overlay).findByTestId("plan-map")).toBeInTheDocument();
    act(() => leaflet.handlers.get(2)!());
    expect(within(overlay).getAllByTestId("plan-slot-card")[1]).toHaveClass("is-active");
    expect(screen.getByRole("dialog", { name: OK.slots[1]!.title })).toBeInTheDocument();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    // 詳細を閉じても行程は開いたまま、カードへフォーカスを戻す。
    const activity = within(within(overlay).getAllByTestId("plan-slot-card")[0]!).getByRole("button");
    activity.focus();
    fireEvent.click(activity);
    fireEvent.click(screen.getByRole("button", { name: "詳しく見る" }));
    const detail = screen.getByRole("dialog", { name: OK.slots[0]!.title });
    fireEvent.keyDown(detail, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: OK.slots[0]!.title })).toBeNull();
    expect(overlay).toBeInTheDocument();
    expect(activity).toHaveFocus();
    fireEvent.click(within(overlay).getByTestId("plan-overlay-back"));
    expect(screen.queryByTestId("plan-overlay")).toBeNull();
    expect(screen.getByTestId("plan-summary-open")).toHaveFocus();
  });
});

describe("要約カード", () => {
  it("注意は詳細シートに残し要約には出さない", () => {
    render(<PlanSummaryCard plan={TOZAN} onOpen={vi.fn()} />);
    expect(screen.queryByTestId("plan-summary-cautions")).toBeNull();
  });
});

describe("会話の復元とプラン", () => {
  it("起動時に読んだ会話のプランを復元し、操作はその会話の id で /plan に送る", async () => {
    setDesktop(true);
    const restored: ConversationDetail = {
      conversation: {
        id: 31,
        title: "今度の日曜",
        started_at: "2026-10-17T01:00:00Z",
        last_at: "2026-10-17T01:05:00Z",
      },
      messages: [
        { id: 1, role: "user", content: "今度の日曜、子どもと", created_at: "2026-10-17T01:00:00Z", meta: {} },
        {
          id: 2,
          role: "assistant",
          content: "10月18日の日曜はどうでしょう。",
          created_at: "2026-10-17T01:00:05Z",
          meta: { plan: true },
        },
      ],
      plan: OK,
      snapshot_id: 1,
    };
    const postPlanMock = vi.fn().mockResolvedValue(REMOVED);
    render(<ChatScreen onSend={vi.fn()} postPlan={postPlanMock} loadLatest={vi.fn().mockResolvedValue(restored)} />);
    // 応答の直後に要約、パソコンでは右のパネルが出る。
    await screen.findByTestId("chat-plan-block");
    const panel = await screen.findByTestId("plan-panel");
    expect(within(panel).getAllByTestId("plan-slot-card")[0]).toHaveTextContent(OK.slots[0]!.title);
    rebuildTomorrow();
    expect(postPlanMock).toHaveBeenCalledWith(31, expect.objectContaining({ kind: "set_conditions" }));
  });
});

describe("プランを見るの開閉と会話のスクロール（実機 2026-10-21）", () => {
  it("閉じたあと、会話のスクロール位置が開く前に戻る", async () => {
    setDesktop(false);
    await startPlan(OK);
    const container = screen.getByTestId("chat-scroll-container");
    Object.defineProperty(container, "scrollHeight", { value: 2000, configurable: true });
    Object.defineProperty(container, "clientHeight", { value: 600, configurable: true });
    container.scrollTop = 300;
    fireEvent.click(screen.getByTestId("plan-summary-open"));
    await screen.findByTestId("plan-overlay");
    container.scrollTop = 0; // 開いているあいだに動いても
    fireEvent.click(screen.getByTestId("plan-overlay-back"));
    await waitFor(() => expect(screen.queryByTestId("plan-overlay")).toBeNull());
    expect(container.scrollTop).toBe(300);
  });

  // preventScroll を守らないブラウザでは、閉じたあとの「プランを見る」へのフォーカスが会話をその行へ寄せる。
  // 位置の復元はそのフォーカスより後でなければならない。
  it("閉じたあとのフォーカス戻しでスクロールが動いても、開く前の位置に戻る", async () => {
    setDesktop(false);
    await startPlan(OK);
    const container = screen.getByTestId("chat-scroll-container");
    Object.defineProperty(container, "scrollHeight", { value: 2000, configurable: true });
    Object.defineProperty(container, "clientHeight", { value: 600, configurable: true });
    const focus = HTMLElement.prototype.focus;
    vi.spyOn(HTMLElement.prototype, "focus").mockImplementation(function (this: HTMLElement, options?: FocusOptions) {
      focus.call(this, options);
      if (this.dataset.testid === "plan-summary-open") container.scrollTop = 1400;
    });
    container.scrollTop = 300;
    fireEvent.click(screen.getByTestId("plan-summary-open"));
    await screen.findByTestId("plan-overlay");
    fireEvent.click(screen.getByTestId("plan-overlay-back"));
    await waitFor(() => expect(screen.queryByTestId("plan-overlay")).toBeNull());
    expect(container.scrollTop).toBe(300);
  });

  it("開いている間に会話が増えたら、閉じても開く前の位置で上書きしない", async () => {
    setDesktop(false);
    const { onSend } = await startPlan(OK);
    const container = screen.getByTestId("chat-scroll-container");
    Object.defineProperty(container, "scrollHeight", { value: 2000, configurable: true });
    Object.defineProperty(container, "clientHeight", { value: 600, configurable: true });
    container.scrollTop = 300;
    fireEvent.click(screen.getByTestId("plan-summary-open"));
    await screen.findByTestId("plan-overlay");
    const count = screen.getAllByTestId(/^chat-message-/).length;
    fireEvent.change(getChatInput(), { target: { value: "もう一つ" } });
    fireEvent.click(getChatSend());
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.getAllByTestId(/^chat-message-/).length).toBeGreaterThan(count));
    container.scrollTop = 900; // 会話が増えて useChatScroll が決めた位置
    await screen.findByTestId("plan-overlay", {}, { timeout: 5000 });
    const decided = container.scrollTop; // 開く前（300）には戻さず、この位置のまま
    fireEvent.click(screen.getByTestId("plan-overlay-back"));
    await waitFor(() => expect(screen.queryByTestId("plan-overlay")).toBeNull());
    expect(decided).not.toBe(300);
    expect(container.scrollTop).toBe(decided);
  });

  it("開いたままシートを閉じる会話の切り替えでは、古い位置を新しい会話へ復元しない", async () => {
    setDesktop(false);
    const newConversation = vi.fn().mockResolvedValue({
      conversation: { id: 9, title: "新しい相談", started_at: "", last_at: "" },
      messages: [],
      plan: null,
      snapshot_id: null,
    });
    render(<ChatScreen onSend={sendWithPlan(OK)} postPlan={vi.fn()} newConversation={newConversation} />);
    fireEvent.change(getChatInput(), { target: { value: "今度の日曜、子どもと" } });
    fireEvent.click(getChatSend());
    await screen.findByTestId("chat-plan-block");
    await screen.findByTestId("chat-message-assistant", {}, { timeout: 3000 });
    const container = screen.getByTestId("chat-scroll-container");
    container.scrollTop = 300;
    fireEvent.click(screen.getByTestId("plan-summary-open"));
    await screen.findByTestId("plan-overlay");
    container.scrollTop = 0;
    fireEvent.click(screen.getByTestId("sidebar-menu"));
    fireEvent.click(await screen.findByTestId("sidebar-new"));
    await waitFor(() => expect(newConversation).toHaveBeenCalled());
    await waitFor(() => expect(screen.queryByTestId("plan-overlay")).toBeNull());
    await new Promise((r) => requestAnimationFrame(() => r(null)));
    expect(container.scrollTop).toBe(0);
  });
});

it("要約は体験を順番に箇条書きにし、枠と開始時刻を出さない", () => {
  render(
    <LangProvider initial="ja">
      <PlanSummaryCard plan={OK} onOpen={vi.fn()} />
    </LangProvider>,
  );
  const summary = screen.getByTestId("plan-summary");
  const rows = summary.querySelectorAll("li");
  expect(rows).toHaveLength(OK.slots.length);
  rows.forEach((row, i) => expect(row).toHaveTextContent(OK.slots[i]!.title));
  expect(summary.querySelector(".slot-time, .summary-group")).toBeNull();
  expect(screen.getByTestId("plan-summary-open")).toHaveClass("self-start");
  expect(screen.getByTestId("plan-summary-open")).not.toHaveClass("w-full");
});

describe("プランシートの閉じ方", () => {
  it("中の操作では閉じず、幕と Esc と戻るで閉じる", async () => {
    setDesktop(false);
    await startPlan(OK);
    const back = vi.spyOn(history, "back").mockImplementation(() => {});
    const open = () => fireEvent.click(screen.getByTestId("plan-summary-open"));
    open();
    expect(document.body.style.overflow).toBe("hidden");
    const buttons = within(screen.getByTestId("plan-overlay")).getAllByRole("button");
    buttons.at(-1)!.focus();
    fireEvent.keyDown(buttons.at(-1)!, { key: "Tab" });
    expect(screen.getByTestId("plan-overlay-back")).toHaveFocus();
    fireEvent.keyDown(screen.getByTestId("plan-overlay-back"), { key: "Tab", shiftKey: true });
    expect(buttons.at(-1)).toHaveFocus();
    fireEvent.click(screen.getByRole("dialog", { name: "プラン" }));
    expect(screen.getByTestId("plan-overlay")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("plan-overlay-backdrop"));
    expect(screen.queryByTestId("plan-overlay")).toBeNull();
    expect(back).toHaveBeenCalledTimes(1);
    open();
    fireEvent.keyDown(screen.getByTestId("plan-overlay-back"), { key: "Escape" });
    expect(screen.queryByTestId("plan-overlay")).toBeNull();
    expect(back).toHaveBeenCalledTimes(2);
    open();
    void act(() => window.dispatchEvent(new PopStateEvent("popstate")));
    expect(screen.queryByTestId("plan-overlay")).toBeNull();
    expect(back).toHaveBeenCalledTimes(2);
    back.mockRestore();
  });

  it("頭を120px引くと閉じ、ゆっくり30pxなら戻り、ボタンは引けない", async () => {
    setDesktop(false);
    await startPlan(OK);
    // jsdom には PointerEvent がないため座標を持つ MouseEvent で代用する。
    const old = window.PointerEvent;
    window.PointerEvent = MouseEvent as typeof PointerEvent;
    try {
      fireEvent.click(screen.getByTestId("plan-summary-open"));
      const header = screen.getByTestId("plan-sheet-header");
      fireEvent.pointerDown(header, { clientY: 0 });
      await new Promise((resolve) => setTimeout(resolve, 100));
      fireEvent.pointerMove(header, { clientY: 30 });
      expect(screen.getByTestId("plan-overlay")).toHaveStyle({ transform: "translateY(30px)" });
      fireEvent.pointerUp(header, { clientY: 30 });
      expect(screen.getByTestId("plan-overlay")).toHaveStyle({ transform: "translateY(0px)" });
      const button = screen.getByTestId("plan-overlay-back");
      fireEvent.pointerDown(button, { clientY: 0 });
      fireEvent.pointerMove(header, { clientY: 120 });
      fireEvent.pointerUp(header, { clientY: 120 });
      expect(screen.getByTestId("plan-overlay")).toBeInTheDocument();
      fireEvent.pointerDown(header, { clientY: 0 });
      fireEvent.pointerMove(header, { clientY: 120 });
      fireEvent.pointerUp(header, { clientY: 120 });
      expect(screen.queryByTestId("plan-overlay")).toBeNull();
    } finally {
      window.PointerEvent = old;
    }
  });
});

it.each([0, 1])("直しの案のボタン%dは /plan に action と answer を送り、会話にも答えを残す", async (index) => {
  setDesktop(false);
  const options: NonNullable<PlanPayload["question"]>["options"] = [
    { label: "延ばす", action: { kind: "edit", value: '{"end_time":1080}' } },
    { label: "このままで", action: { kind: "skip_question", key: "edit" } },
  ];
  const plan: PlanPayload = {
    ...OK,
    first_ok: false,
    question: { kind: "edit", key: "edit", text: "", free_text: false, options },
  };
  const postPlanMock = vi.fn().mockResolvedValue({ ...OK, first_ok: false });
  const { onSend } = await startPlan(plan, postPlanMock);
  const option = options[index]!;
  fireEvent.click(within(screen.getByTestId("chat-question")).getByRole("button", { name: option.label }));
  expect(postPlanMock).toHaveBeenCalledWith(CONV_ID, option.action, option.label);
  expect(screen.getAllByTestId("chat-message-user").at(-1)).toHaveTextContent(option.label);
  expect(onSend).toHaveBeenCalledTimes(1);
  await waitFor(() => expect(screen.queryByTestId("chat-question")).toBeNull());
});

it("/plan の SSE は分割された待機通知と結果を読み取る", async () => {
  const onQueue = vi.fn();
  const encoder = new TextEncoder();
  const wire =
    'event: queue\ndata: {"position":2}\n\nevent: queue\ndata: {"position":null}\n\nevent: result\ndata: ' +
    JSON.stringify({ plan: okFixture }) +
    "\n\n";
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(
      new ReadableStream({
        start(controller) {
          for (let i = 0; i < wire.length; i += 7) controller.enqueue(encoder.encode(wire.slice(i, i + 7)));
          controller.close();
        },
      }),
      { headers: { "content-type": "text/event-stream" } },
    ),
  );
  vi.stubGlobal("fetch", fetchMock);
  const got = await postPlan(1, { kind: "recompute" }, undefined, undefined, onQueue);
  expect(got.status).toBe(okFixture.status);
  expect(onQueue.mock.calls).toEqual([[2], [null]]);
  expect(fetchMock.mock.calls[0]![1].headers.accept).toBe("text/event-stream");
});

it("/plan の待機期限超過は chat_capacity の文を出す", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response('event: error\ndata: {"code":"chat_capacity","message":"chat_capacity"}\n\n', {
        headers: { "content-type": "text/event-stream" },
      }),
    ),
  );
  await expect(postPlan(1, { kind: "recompute" }, undefined, undefined, vi.fn())).rejects.toThrow("混み合っています");
});

describe("スマホのシートは地図・行程を 1 つのスクロール領域に入れる（計画88）", () => {
  it("地図と行程が同じ plan-scroll の中にあり、ヘッダーは外に固定される", async () => {
    setDesktop(false);
    await startPlan(OK);
    fireEvent.click(screen.getByTestId("plan-summary-open"));
    const overlay = await screen.findByTestId("plan-overlay");
    const scroll = within(overlay).getByTestId("plan-scroll");
    expect(scroll.querySelector(".overlay-map")).not.toBeNull();
    expect(scroll.querySelector('[data-testid="plan-slot-card"]')).not.toBeNull();
    expect(within(overlay).getByTestId("plan-sheet-header").contains(scroll)).toBe(false);
  });
});

it("plan の SSE ハンドラ例外でも未読のストリームをキャンセルして解放する", async () => {
  const cancel = vi.fn();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(new TextEncoder().encode('event: queue\ndata: {"position":1}\n\n'));
    },
    cancel,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response(stream, { headers: { "content-type": "text/event-stream" } })),
  );
  const error = new Error("handler");
  await expect(
    postPlan(1, { kind: "recompute" }, undefined, undefined, () => {
      throw error;
    }),
  ).rejects.toBe(error);
  expect(cancel).toHaveBeenCalledOnce();
  expect(stream.locked).toBe(false);
});

it("plan の SSE でも複数の data 行を一つの JSON として読む", async () => {
  const onQueue = vi.fn();
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        new Response(
          'event: queue\r\ndata: {\r\ndata: "position":2}\r\n\r\nevent: result\ndata: ' +
            JSON.stringify({ plan: OK }) +
            "\n\n",
          { headers: { "content-type": "text/event-stream" } },
        ),
      ),
  );
  const result = await postPlan(1, { kind: "recompute" }, undefined, undefined, onQueue);
  expect(onQueue).toHaveBeenCalledWith(2);
  expect(result.status).toBe(OK.status);
});
