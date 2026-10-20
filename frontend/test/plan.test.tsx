// 1日プランの画面（docs/21 §8・D4）のテスト。
// 器: backend の計画エンジンで作った本物の応答（test/fixtures/plan_*.json）。
// Leaflet は jsdom で動かないので、地図は呼び出しを記録するだけの偽物に差し替える。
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
import {
  PlanPanel,
  PlanSummaryCard,
  type PlanControls,
} from "../src/app/components/PlanPanel";
import type { ChatStreamHandlers, DonePayload } from "../src/app/lib/chat-stream";
import { sendChatStream } from "../src/app/lib/chat-stream";
import { AuthError } from "../src/app/lib/auth";
import type { ConversationDetail } from "../src/app/lib/conversations";
import {
  mapCaption,
  groupSlots,
  postPlan,
  type PlanAction,
  type PlanPayload,
} from "../src/app/lib/plan";

// 読み込み中は composer が押せない（計画2 Task 4）。描画の直後に打つテストのため、
// 「会話なし」をその場で（同期で）返す thenable にする。Promise だと解決が次の tick になる。
const noConversationNow = () =>
  ({ then: (ok: (v: null) => unknown) => ok(null) }) as unknown as Promise<null>;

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
    attributionControl: chain({ setPrefix: vi.fn(), addAttribution: vi.fn() }),
    setView: vi.fn(),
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
  const layer = { addTo: () => layer, clearLayers: vi.fn() };
  const api = {
    map: vi.fn(() => map),
    tileLayer: vi.fn((url: string, opts: { attribution: string }) => ({
      url,
      opts,
      addTo: () => undefined,
    })),
    layerGroup: vi.fn(() => layer),
    divIcon: vi.fn((o: { html: string }) => o),
    latLng: vi.fn((lat: number, lon: number) => ({ lat, lng: lon })),
    latLngBounds: vi.fn((x: unknown) => x),
    polyline: vi.fn(() => {
      calls.polylines += 1;
      return { addTo: () => undefined };
    }),
    marker: vi.fn((latlng: [number, number], opts: { title: string }) => {
      calls.markers.push({ latlng, title: opts.title });
      // まとめたピンは「1・3 …」の title。番号ごとに押した時の処理を引けるようにする。
      const nos = opts.title.split(" ")[0].split("・").map(Number);
      const m = {
        on: (_ev: string, fn: () => void) => {
          for (const no of nos) handlers.set(no, fn);
          return m;
        },
        addTo: () => m,
        setIcon: vi.fn(),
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

const OK = okFixture as unknown as PlanPayload;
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
  fireEvent.change(screen.getByTestId("chat-input"), {
    target: { value: "今度の日曜、子どもと" },
  });
  fireEvent.click(screen.getByTestId("chat-send"));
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
    canUndo: false,
    onAction: vi.fn(),
    onUndo: vi.fn(),
    ...over,
  };
}

// ---------------------------------------------------------------------------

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
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        new Response(
          JSON.stringify({ plan: REMOVED, snapshot_id: 2, conversation_id: CONV_ID }),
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
    expect(fetchMock.mock.calls[0][0]).toBe("/plan");
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(init.credentials).toBe("include");
    expect(JSON.parse(String(init.body))).toEqual({ conversation_id: CONV_ID, action });
    expect(got.change_note).toBe(REMOVED.change_note);
  });

  it("/plan の 422 は ApiError の detail を出す", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response(JSON.stringify({ detail: "チップが不正です: x" }), {
            status: 422,
          }),
        ),
    );
    await expect(postPlan(CONV_ID, { kind: "chip", chip_id: "x" })).rejects.toThrow(
      "チップが不正です: x",
    );
  });
});

describe("枠のまとめ方", () => {
  it("同じ枠に2件（order_in_slot）入っても1つの見出しの下に並べる", () => {
    const a = OK.slots[0];
    const slots = [
      { ...a, no: 1, order_in_slot: 1 },
      { ...a, no: 2, order_in_slot: 2, activity_id: "ACT-X", title: "二つ目" },
      { ...OK.slots[1], no: 3 },
      { ...OK.slots[2], no: 4 },
    ];
    const g = groupSlots(slots);
    expect(g.map((x) => [x.heading, x.items.map((i) => i.no)])).toEqual([
      ["午前", [1, 2]],
      ["昼", [3]],
      ["午後", [4]],
    ]);
  });

  it("3枠を使う体験は「午前〜午後」", () => {
    expect(groupSlots(TOZAN.slots)[0].heading).toBe("午前〜午後");
  });
});

describe("PlanPanel（パソコン）", () => {
  it("見出し・前提・天気・カード・地図の注記を出す", async () => {
    render(<PlanPanel controls={controls(OK)} onClose={vi.fn()} />);
    const panel = screen.getByTestId("plan-panel");
    expect(within(panel).getByRole("heading", { level: 2 })).toHaveTextContent(
      "10月18日（日）",
    );
    expect(within(panel).getByText("遊佐（吹浦・丸池様）")).toBeInTheDocument();
    // 推定の印は inferred の語にだけ付く（人数・車・体力・関心）。
    expect(
      within(screen.getByTestId("plan-assumptions")).getAllByText("推定"),
    ).toHaveLength(4);
    expect(screen.getByTestId("plan-weather")).toHaveTextContent(
      "晴れ・降水確率10%・最高20℃",
    );
    expect(screen.getByTestId("plan-weather")).toHaveTextContent(
      "気象庁・10/11 10:00 取得",
    );
    const cards = screen.getAllByTestId("plan-slot-card");
    expect(cards.map((c) => c.getAttribute("data-no"))).toEqual(["1", "2", "3", "4"]);
    expect(
      within(cards[0]).getByText("サケの遡上・採捕見学（月光川水系）"),
    ).toBeInTheDocument();
    expect(within(cards[0]).getByText("成立")).toBeInTheDocument();
    expect(
      within(cards[0]).getByText("今が見ごろなので（サケの遡上）"),
    ).toBeInTheDocument();
    expect(
      within(cards[0])
        .getByText(/Google マップで開く/)
        .closest("a"),
    ).toHaveAttribute("href", OK.slots[0].maps_url!);
    // 見出しは 午前／昼／午後。午後は2件（order_in_slot 1・2）を同じ見出しの下に並べる。
    expect(
      screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent),
    ).toEqual(["午前", "昼", "午後"]);
    const afternoon = screen.getAllByRole("heading", { level: 3 })[2].parentElement!;
    expect(
      within(afternoon)
        .getAllByTestId("plan-slot-card")
        .map((c) => c.getAttribute("data-no")),
    ).toEqual(["3", "4"]);
    expect(screen.getByTestId("plan-map-caption")).toHaveTextContent(mapCaption());
    // 地図と重なる注記は notes に重ねて出さない
    expect(screen.queryByTestId("plan-notes")).toBeNull();
    // 折りたたみ
    expect(screen.getByTestId("plan-day-checks")).not.toHaveAttribute("open");
    expect(
      screen.getByText(`入れなかった体験（${OK.excluded.length}件）`),
    ).toBeInTheDocument();
    expect(
      screen.getByText(`当日に確かめること（${OK.day_checks.length}件）`),
    ).toBeInTheDocument();
    // 直し方のチップ
    expect(
      within(screen.getByTestId("plan-chips"))
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(OK.chips.map((c) => c.label));

    // 地図（遅延読み込み）: 番号ピン・直線・範囲合わせ・地理院と OSM の出典。
    // ①（サケの採捕場）と③（丸池様）は約60m なので1つのピン「1・3」にまとめる。
    await screen.findByTestId("plan-map");
    expect(leaflet.calls.markers.map((m) => m.title.split(" ")[0])).toEqual([
      "1・3",
      "2",
      "4",
    ]);
    expect(leaflet.calls.polylines).toBe(1);
    expect(leaflet.calls.fitBounds).toBe(1);
    const tile = leaflet.api.tileLayer.mock.calls[0];
    expect(tile[0]).toBe("https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png");
    expect(tile[1].attribution).toContain("地理院タイル");
    expect(tile[1].attribution).toContain(
      "https://maps.gsi.go.jp/development/ichiran.html",
    );
    expect(leaflet.map.attributionControl.addAttribution).toHaveBeenCalledWith(
      expect.stringContaining("OpenStreetMap"),
    );
  });

  it("注意は3段階の色分けで、理由は開いて読む。たたまれた確認は件数で出す", () => {
    render(<PlanPanel controls={controls(TOZAN)} onClose={vi.fn()} />);
    const card = screen.getByTestId("plan-slot-card");
    const caution = within(card)
      .getAllByTestId("plan-notice")
      .find((n) => n.getAttribute("data-level") === "caution")!;
    expect(caution).toHaveClass("notice-caution");
    expect(within(caution).getByText("注意")).toBeInTheDocument();
    expect(within(caution).getByText("理由").tagName).toBe("SUMMARY");
    expect(within(card).getByText("ほかの確認（7件）")).toBeInTheDocument();
    expect(within(card).getByText("要確認")).toBeInTheDocument();
    // 登山届
    expect(
      within(screen.getByTestId("plan-tozan")).getByText("登山届が必要です"),
    ).toBeInTheDocument();
    expect(within(screen.getByTestId("plan-tozan")).getAllByRole("link")).toHaveLength(4);
  });

  it("前提の語を押すと選択肢が開き、選ぶと set_condition を送る", () => {
    const onAction = vi.fn();
    render(<PlanPanel controls={controls(OK, { onAction })} onClose={vi.fn()} />);
    fireEvent.click(screen.getByTestId("assumption-effort"));
    const menu = screen.getByRole("menu", { name: "体力を選ぶ" });
    expect(within(menu).getByRole("menuitemradio", { name: /ふつう/ })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    fireEvent.click(within(menu).getByRole("menuitemradio", { name: /らく/ }));
    expect(onAction).toHaveBeenCalledWith({
      kind: "set_condition",
      key: "effort",
      value: "easy",
    });
    expect(screen.queryByRole("menu")).toBeNull();
    // 天気は語のボタンにせず、気象庁・取得時刻つきの天気の行で出す
    expect(screen.queryByTestId("assumption-weather")).toBeNull();
  });

  it("固定は pin（枠と体験）、固定中なら unpin", () => {
    const onAction = vi.fn();
    const pinned = {
      ...OK,
      slots: OK.slots.map((s, i) => (i === 2 ? { ...s, pinned: true } : s)),
    };
    render(<PlanPanel controls={controls(pinned, { onAction })} onClose={vi.fn()} />);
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
    fireEvent.click(within(cards[0]).getByRole("button", { name: "地図で1番を表示" }));
    expect(leaflet.map.panTo).toHaveBeenCalled();
    scroll.mockRestore();
  });
});

describe("会話の画面とプラン", () => {
  it("パソコン: plan が届くと右にパネルを開き、閉じて開き直せる", async () => {
    setDesktop(true);
    await startPlan(OK);
    expect(screen.getByTestId("plan-panel")).toBeInTheDocument();
    // パネルが開いている間、直し方のチップはパネルだけ（会話の下に重ねて出さない）
    expect(screen.getAllByTestId("plan-chips")).toHaveLength(1);
    expect(
      within(screen.getByTestId("plan-panel")).getByTestId("plan-chips"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("plan-close"));
    expect(screen.queryByTestId("plan-panel")).toBeNull();
    // 閉じたら会話の下に出す
    expect(
      within(screen.getByTestId("chat-plan-block")).getByTestId("plan-chips"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("plan-reopen"));
    expect(screen.getByTestId("plan-panel")).toBeInTheDocument();
    expect(screen.getAllByTestId("plan-chips")).toHaveLength(1);
  });

  it("次の /chat には今回の発話だけを送る（plan_state は添えない）", async () => {
    setDesktop(true);
    const { onSend } = await startPlan(OK);
    fireEvent.change(screen.getByTestId("chat-input"), {
      target: { value: "もっと静かなところ" },
    });
    fireEvent.click(screen.getByTestId("chat-send"));
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(2));
    // プランの状態は送らない（サーバが会話の最新のスナップショットから組み立てる）。
    expect(onSend.mock.calls[1]).toEqual(["もっと静かなところ", expect.any(Object)]);
  });

  it("外す→理由のチップ4つ→選ぶと /plan に remove を送り、変化の1行を会話に残す", async () => {
    setDesktop(true);
    const postPlanMock = vi.fn().mockResolvedValue(REMOVED);
    const { onSend } = await startPlan(OK, postPlanMock);
    const panel = screen.getByTestId("plan-panel");
    fireEvent.click(
      within(panel).getByRole("button", {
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
    await screen.findByTestId("chat-plan-note");
    expect(screen.getByTestId("chat-plan-note")).toHaveTextContent(
      `プランを更新しました：${REMOVED.change_note}`,
    );
    expect(screen.getByTestId("plan-change-note")).toHaveTextContent(
      REMOVED.change_note!,
    );
    expect(
      within(screen.getByTestId("plan-panel")).getAllByTestId("plan-slot-card")[0],
    ).toHaveTextContent(REMOVED.slots[0].title);

    // 会話の1行はサーバが保存する。次の /chat には今回の発話だけを送る。
    fireEvent.change(screen.getByTestId("chat-input"), {
      target: { value: "ありがとう" },
    });
    fireEvent.click(screen.getByTestId("chat-send"));
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(2));
    expect(onSend.mock.calls[1]).toEqual(["ありがとう", expect.any(Object)]);
  });

  it("元に戻すは plan.can_undo のときだけ出し、/plan に undo を送る（計画3 Task 1）", async () => {
    setDesktop(true);
    const postPlanMock = vi
      .fn()
      .mockResolvedValueOnce({ ...REMOVED, can_undo: true })
      .mockResolvedValueOnce({ ...OK, can_undo: false, change_note: "1つ前のプランに戻しました" });
    await startPlan(OK, postPlanMock);
    // 最初のプラン（can_undo が無い・false）は戻せない。
    expect(screen.queryByTestId("plan-undo")).toBeNull();
    fireEvent.click(
      within(screen.getByTestId("plan-panel")).getAllByRole("button", {
        name: /を外す$/,
      })[0],
    );
    fireEvent.click(screen.getByRole("button", { name: "行ったことがある" }));
    fireEvent.click(await screen.findByTestId("plan-undo"));
    expect(postPlanMock).toHaveBeenLastCalledWith(CONV_ID, { kind: "undo" });
    await waitFor(() =>
      expect(
        screen.getAllByTestId("chat-plan-note").map((n) => n.textContent),
      ).toContainEqual(expect.stringContaining("プランを更新しました：1つ前のプランに戻しました")),
    );
    // 戻した先が最初のプランなら、もう戻せない。
    expect(screen.queryByTestId("plan-undo")).toBeNull();
  });

  it("元に戻すが 401（AuthError）なら onAuthError を呼び、失敗の1行は出さない", async () => {
    setDesktop(true);
    const postPlanMock = vi
      .fn()
      .mockResolvedValueOnce({ ...REMOVED, can_undo: true })
      .mockRejectedValueOnce(new AuthError());
    const onAuthError = vi.fn();
    render(
      <ChatScreen onSend={sendWithPlan(OK)} postPlan={postPlanMock} onAuthError={onAuthError} />,
    );
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "今度の日曜、子どもと" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await screen.findByTestId("chat-message-assistant", {}, { timeout: 3000 });
    fireEvent.click(
      within(screen.getByTestId("plan-panel")).getAllByRole("button", { name: /を外す$/ })[0],
    );
    fireEvent.click(screen.getByRole("button", { name: "行ったことがある" }));
    fireEvent.click(await screen.findByTestId("plan-undo"));
    await waitFor(() => expect(onAuthError).toHaveBeenCalledTimes(1));
    expect(postPlanMock).toHaveBeenLastCalledWith(CONV_ID, { kind: "undo" });
    expect(screen.queryByText(/プランを更新できませんでした/)).not.toBeInTheDocument();
  });

  it("チップは /plan の chip を送る（/chat ではない）", async () => {
    setDesktop(true);
    const postPlanMock = vi
      .fn()
      .mockResolvedValue({ ...OK, change_note: "体力の目安を「らく」にしました" });
    const { onSend } = await startPlan(OK, postPlanMock);
    const panelChips = within(screen.getByTestId("plan-panel")).getByTestId(
      "plan-chips",
    );
    fireEvent.click(within(panelChips).getByRole("button", { name: "もっと楽に" }));
    expect(postPlanMock).toHaveBeenCalledWith(CONV_ID, {
      kind: "chip",
      chip_id: "easier",
    });
    expect(onSend).toHaveBeenCalledTimes(1);
    await screen.findByText("プランを更新しました：体力の目安を「らく」にしました");
  });

  it("/plan が失敗したら会話を汚さずにエラーを出す", async () => {
    setDesktop(true);
    const postPlanMock = vi
      .fn()
      .mockRejectedValue(new Error("サーバに接続できませんでした。"));
    await startPlan(OK, postPlanMock);
    fireEvent.click(
      within(screen.getByTestId("plan-panel")).getByRole("button", {
        name: "ほかの地域で",
      }),
    );
    expect(
      await within(screen.getByTestId("plan-panel")).findByRole("alert"),
    ).toHaveTextContent("プランを更新できませんでした");
    expect(screen.queryByTestId("chat-plan-note")).toBeNull();
  });

  it("日付が無いときは日付のチップを出し、押すと /plan で日付を決める", async () => {
    setDesktop(true);
    const postPlanMock = vi
      .fn()
      .mockResolvedValue({ ...OK, change_note: "日付を10月18日（日）にしました" });
    await startPlan(NEED_DATE, postPlanMock);
    expect(screen.queryByTestId("plan-panel")).toBeNull();
    expect(screen.getByTestId("chat-plan-notes")).toHaveTextContent(
      "行く日を教えてください",
    );
    // 設計書 2026-10-20 計画11：日付の近道はシートへ移す。
    fireEvent.click(screen.getByRole("button", { name: /📅/ }));
    fireEvent.click(screen.getByRole("button", { name: "明日" }));
    fireEvent.click(screen.getByRole("button", { name: "これで組み直す" }));
    expect(postPlanMock).toHaveBeenCalledWith(CONV_ID, {
      kind: "set_condition", key: "visit_date", value: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
    });
    await screen.findByTestId("plan-panel");
  });

  it("need_time は出発時刻のチップを出し、押すと /plan で出発を決める", async () => {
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
    const postPlanMock = vi
      .fn()
      .mockResolvedValue({ ...OK, change_note: "出発を14:00にしました" });
    await startPlan(NEED_TIME, postPlanMock);
    expect(screen.queryByTestId("plan-panel")).toBeNull();
    expect(screen.getByTestId("chat-plan-notes")).toHaveTextContent("何時ごろ出発しますか？");
    // 設計書 2026-10-20 計画11：時刻はシートで選び一度に送る。
    const group = screen.getByRole("group", { name: "条件を選ぶ" });
    expect(within(group).getAllByRole("button")[0]).toHaveTextContent("🕙");
    fireEvent.click(within(group).getByRole("button", { name: /🕙/ }));
    fireEvent.click(screen.getByRole("button", { name: "14:00" }));
    fireEvent.click(screen.getByRole("button", { name: "これで組み直す" }));
    expect(postPlanMock).toHaveBeenCalledWith(CONV_ID, {
      kind: "set_conditions", items: [{ key: "start_time", value: 840 }, { key: "end_time", value: "sunset" }],
    });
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
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "明日" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await screen.findByTestId("chat-plan-block");
    await waitFor(() => expect(screen.getByTestId("chat-input")).not.toBeDisabled(), { timeout: 3000 });
    expect(screen.queryByTestId("chat-streaming")).toBeNull();
    expect(screen.getByTestId("chat-plan-notes")).toHaveTextContent(ask);
    expect(screen.getAllByText(ask, { exact: false })).toHaveLength(1);
    expect(screen.queryByTestId("chat-message-assistant")).toBeNull();
  });

  it.each(["en", "ja"] as const)("%s の聞き返しとヒントは区画に一度ずつ出す（設計書 §4.6）", async (lang) => {
    setDesktop(false);
    const ask = lang === "en" ? "What time will you set off?" : "何時ごろ出発しますか？";
    const hint = lang === "en"
      ? "I couldn't read the date or time in your message. Please tap a chip or write it like 'tomorrow' or 'from 2 pm'."
      : "日付や時刻の語句を読み取れませんでした。チップを押すか『明日』『14時から』のように書いてください";
    const payload = {
      ...NEED_DATE, status: "need_time", date_chips: [],
      time_chips: [{ id: "time:840", label: "2 pm", minutes: 840 }],
      notes: [ask, hint],
    } as unknown as PlanPayload;
    render(<LangProvider initial={lang}><ChatScreen loadLatest={noConversationNow}
      onSend={sendWithPlan(payload, `${ask}\n${hint}`)} /></LangProvider>);
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "2" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await screen.findByTestId("chat-plan-block");
    await waitFor(() => expect(screen.getByTestId("chat-input")).not.toBeDisabled(), { timeout: 3000 });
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
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "明日、あぽん西浜は何時まで？" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await screen.findByTestId("chat-plan-block");
    await waitFor(() => expect(screen.getByTestId("chat-input")).not.toBeDisabled(), { timeout: 3000 });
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
    expect(screen.getByTestId("chat-plan-notes")).toHaveTextContent(DAY_OVER.notes[0]);
    const group = screen.getByRole("group", { name: "条件を選ぶ" });
    expect(within(group).getAllByRole("button")[0]).toHaveTextContent("📅");
    fireEvent.click(within(group).getByRole("button", { name: /📅/ }));
    expect(screen.getByRole("dialog", { name: "いつ行きますか？" })).toBeInTheDocument();
  });

  it("スマホ: 会話の中に要約カード、押すと全画面（行程／地図）", async () => {
    setDesktop(false);
    await startPlan(OK);
    expect(screen.queryByTestId("plan-panel")).toBeNull();
    const summary = screen.getByTestId("plan-summary");
    expect(summary).toHaveTextContent("10月18日（日）");
    expect(summary).toHaveTextContent("午前① サケの遡上・採捕見学（月光川水系）");
    expect(summary).toHaveTextContent("昼② 旧青山本邸の見学");
    expect(summary).toHaveTextContent(
      "午後③ 丸池様・牛渡川 周辺散策④ 遊佐町の無料レンタサイクル",
    );
    expect(screen.getByTestId("plan-summary-cautions")).toHaveTextContent(
      `当日の確認 ${OK.day_checks.length}件`,
    );

    fireEvent.click(screen.getByTestId("plan-summary-open"));
    const overlay = screen.getByRole("dialog", { name: "プラン" });
    const tabs = within(overlay).getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["行程", "地図"]);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(within(overlay).getAllByTestId("plan-slot-card")).toHaveLength(4);
    fireEvent.click(tabs[1]);
    expect(await within(overlay).findByTestId("plan-map")).toBeInTheDocument();
    expect(within(overlay).getByTestId("plan-map-caption")).toHaveTextContent(
      mapCaption(),
    );
    // ピンを押すと行程タブのカードへ
    act(() => leaflet.handlers.get(2)!());
    expect(within(overlay).getAllByRole("tab")[0]).toHaveAttribute(
      "aria-selected",
      "true",
    );
    fireEvent.click(within(overlay).getByTestId("plan-overlay-back"));
    expect(screen.queryByTestId("plan-overlay")).toBeNull();
  });
});

describe("要約カード", () => {
  it("注意（stop・caution）の件数を数える", () => {
    render(<PlanSummaryCard plan={TOZAN} onOpen={vi.fn()} />);
    expect(screen.getByTestId("plan-summary-cautions")).toHaveTextContent("注意 1件");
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
        { id: 2, role: "assistant", content: "10月18日の日曜はどうでしょう。", created_at: "2026-10-17T01:00:05Z", meta: { plan: true } },
      ],
      plan: OK,
      snapshot_id: 1,
    };
    const postPlanMock = vi.fn().mockResolvedValue(REMOVED);
    render(
      <ChatScreen
        onSend={vi.fn()}
        postPlan={postPlanMock}
        loadLatest={vi.fn().mockResolvedValue(restored)}
      />,
    );
    // 応答の直後に要約、パソコンでは右のパネルが出る。
    await screen.findByTestId("chat-plan-block");
    const panel = await screen.findByTestId("plan-panel");
    expect(within(panel).getAllByTestId("plan-slot-card")[0]).toHaveTextContent(
      OK.slots[0].title,
    );
    fireEvent.click(within(panel).getByRole("button", { name: "もっと楽に" }));
    expect(postPlanMock).toHaveBeenCalledWith(31, { kind: "chip", chip_id: "easier" });
  });
});
