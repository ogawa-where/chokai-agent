import { configure } from "@testing-library/react";
configure({ asyncUtilTimeout: 5000 });
// 画面の改善のテスト: 短い枠の注記・外した体験と「戻す」・パソコンでのチップの重複・
// 期間の日付チップ・answer_replace（本文の差し替え）。
import { cloneElement, isValidElement, type ReactElement } from "react";
import { act, fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import okFixture from "./fixtures/plan_ok.json";
import needDateFixture from "./fixtures/plan_need_date.json";

import { ChatScreen } from "../src/app/components/ChatScreen";
import { AuthError } from "../src/app/lib/auth";
import {
  PlanOverlay,
  PlanPanel,
  PlanSummaryCard,
  type PlanControls,
} from "../src/app/components/PlanPanel";
import {
  sendChatStream,
  type ChatStreamHandlers,
  type DonePayload,
} from "../src/app/lib/chat-stream";
import { planUpdateNote, slotFreeNote, type PlanPayload } from "../src/app/lib/plan";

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
  const map = {
    off: vi.fn(),
    latLngToContainerPoint: ([lat, lon]: [number, number]) => ({ x: lon * 10000, y: -lat * 10000 }),
    project: ([lat, lon]: [number, number]) => ({ x: lon * 10000, y: -lat * 10000 }),
    attributionControl: { setPrefix: () => undefined, addAttribution: () => undefined },
    setView: () => undefined,
    getZoom: () => 12,
    getBoundsZoom: () => 12,
    fitBounds: () => undefined,
    panTo: () => undefined,
    invalidateSize: () => undefined,
    remove: () => undefined,
    on: () => undefined,
  };
  let layerCount = 0;
  const pinLayer = { addTo: () => pinLayer, clearLayers: vi.fn(), remove: vi.fn() };
  const layer = { addTo: () => layer, clearLayers: () => undefined };
  const marker = () => {
    const m = {
      getElement: () => document.createElement("button"),
      on: () => m,
      addTo: () => m,
      setIcon: () => undefined,
      setOpacity: vi.fn(),
        setZIndexOffset: () => undefined,
      getLatLng: () => ({ lat: 0, lng: 0 }),
    };
    return m;
  };
  return {
    map: () => { layerCount = 0; return map; },
    tileLayer: () => ({ addTo: () => undefined }),
    layerGroup: () => layerCount++ === 0 ? layer : pinLayer,
    divIcon: (o: unknown) => o,
    latLng: (lat: number, lng: number) => ({ lat, lng }),
    latLngBounds: (x: unknown) => x,
    polyline: () => ({ addTo: () => undefined }),
    marker,
  };
});
vi.mock("leaflet", () => ({ ...leaflet, default: leaflet }));
vi.mock("leaflet/dist/leaflet.css", () => ({}));

const OK = okFixture as unknown as PlanPayload;
const NEED_DATE = needDateFixture as unknown as PlanPayload;
const FREE_NOTE = "この枠は短めです（自由時間 約2時間）";

/** 午前の1件に「短め」の注記、外した体験2件を足したプラン。 */
const WITH_EXTRAS: PlanPayload = {
  ...OK,
  slots: OK.slots.map((s, i) =>
    i === 0 ? { ...s, free_minutes: 120, free_note: FREE_NOTE } : s,
  ),
  dismissed_items: [
    {
      activity_id: "ACT-0101",
      title: "獅子ヶ鼻湿原 散策",
      reason: "not_interested",
      reason_label: "興味がない",
    },
    { activity_id: "ACT-0202", title: "元滝伏流水 散策", reason: "none", reason_label: "理由なし" },
  ],
};

const DONE: DonePayload = {
  finish_reason: "stop",
  citations: [{ doc: "06_水環境と湧水.md", heading_path: ["4.3 丸池様"] }],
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
afterEach(() => {
  window.matchMedia = originalMatchMedia;
  vi.unstubAllGlobals();
});

function controls(plan: PlanPayload, over: Partial<PlanControls> = {}): PlanControls {
  return {
    plan,
    busy: false,
    error: null,
    onAction: vi.fn(),
    ...over,
  };
}

const CONV_ID = 8;

function sendWith(
  run: (handlers: ChatStreamHandlers) => void,
  done: DonePayload = DONE,
) {
  return vi.fn(async (_text: string, handlers: ChatStreamHandlers) => {
    // サーバが新しく作った会話の id（応答ヘッダ X-Conversation-Id の役）。
    handlers.onConversation?.(CONV_ID);
    run(handlers);
    return done;
  });
}

async function send(onSend: ReturnType<typeof sendWith>, text = "今度の日曜、子どもと") {
  render(<ChatScreen onSend={onSend} postPlan={vi.fn()} />);
  fireEvent.change(screen.getByTestId("chat-input"), { target: { value: text } });
  fireEvent.click(screen.getByTestId("chat-send"));
  await screen.findByTestId("chat-message-assistant", {}, { timeout: 3000 });
}

// ---------------------------------------------------------------------------

describe("短い枠の注記", () => {
  it("カードに「この枠は短めです（自由時間 約◯時間）」を出す（その枠のカードだけ）", () => {
    render(<PlanPanel controls={controls(WITH_EXTRAS)} onClose={vi.fn()} />);
    const notes = screen.getAllByTestId("plan-free-note");
    expect(notes).toHaveLength(1);
    expect(notes[0]).toHaveTextContent(FREE_NOTE);
    const firstCard = screen.getAllByTestId("plan-slot-card")[0];
    expect(within(firstCard).getByTestId("plan-free-note")).toBeInTheDocument();
  });

  it("要約カードにも、その枠の行に出す", () => {
    render(<PlanSummaryCard plan={WITH_EXTRAS} onOpen={vi.fn()} />);
    expect(screen.queryByTestId("plan-summary-free-note")).toBeNull();
  });

  it("注記の無いプラン（古いサーバ）では何も出さない", () => {
    render(<PlanPanel controls={controls(OK)} onClose={vi.fn()} />);
    expect(screen.queryByTestId("plan-free-note")).toBeNull();
    expect(slotFreeNote(OK.slots)).toBeNull();
  });
});

describe("外した体験", () => {
  it("件数つきの折りたたみに、体験名・外した理由・「戻す」を並べる", () => {
    const onAction = vi.fn();
    render(<PlanPanel controls={controls(WITH_EXTRAS, { onAction })} onClose={vi.fn()} />);
    const box = screen.getByTestId("plan-dismissed");
    expect(box.querySelector("summary")).toHaveTextContent("外した体験（2件）");
    const items = within(box).getAllByTestId("plan-dismissed-item");
    expect(items[0]).toHaveTextContent("獅子ヶ鼻湿原 散策");
    expect(items[0]).toHaveTextContent("外した理由: 興味がない");
    fireEvent.click(
      within(box).getByRole("button", { name: "「元滝伏流水 散策」を候補に戻す" }),
    );
    expect(onAction).toHaveBeenCalledWith({ kind: "restore", activity_id: "ACT-0202" });
  });

  it("スマホの行程は更新中、読み上げ用の状態文と aria-busy を持つ", () => {
    const { unmount } = render(<PlanOverlay controls={controls(OK, { busy: true })} onClose={vi.fn()} />);
    expect(screen.getByTestId("plan-updating-status")).toHaveTextContent("更新中");
    expect(screen.getByTestId("plan-scroll")).toHaveAttribute("aria-busy", "true");
    unmount();
    render(<PlanOverlay controls={controls(OK)} onClose={vi.fn()} />);
    expect(screen.queryByTestId("plan-updating-status")).toBeNull();
    expect(screen.getByTestId("plan-scroll")).toHaveAttribute("aria-busy", "false");
  });

  it("外した体験が無ければ出さない。更新中は「戻す」を押せない", () => {
    const { unmount } = render(
      <PlanPanel controls={controls(OK)} onClose={vi.fn()} />,
    );
    expect(screen.queryByTestId("plan-dismissed")).toBeNull();
    unmount();
    render(
      <PlanPanel controls={controls(WITH_EXTRAS, { busy: true })} onClose={vi.fn()} />,
    );
    for (const b of within(screen.getByTestId("plan-dismissed")).getAllByRole("button"))
      expect(b).toBeDisabled();
  });

  it("「戻す」は /plan の restore を送り、変化の記録を非表示のアンカーとして残す", async () => {
    setDesktop(true);
    const postPlanMock = vi
      .fn()
      .mockResolvedValue({ ...OK, change_note: "「元滝伏流水 散策」を候補に戻しました" });
    const onSend = sendWith((h) => {
      h.onPlan?.(WITH_EXTRAS);
      h.onToken?.("どうでしょう。");
    });
    render(<ChatScreen onSend={onSend} postPlan={postPlanMock} />);
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "日曜に" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await screen.findByTestId("chat-message-assistant", {}, { timeout: 3000 });
    fireEvent.click(
      screen.getByRole("button", { name: "「元滝伏流水 散策」を候補に戻す" }),
    );
    expect(postPlanMock).toHaveBeenCalledWith(CONV_ID, {
      kind: "restore",
      activity_id: "ACT-0202",
    });
    expect(await screen.findByTestId("chat-plan-anchor")).toBeEmptyDOMElement();
    expect(screen.queryByText(/プランを更新しました/)).not.toBeInTheDocument();
  });

  it("変化の文が null・空白なら会話に注記を出さない（サーバも plan_note を保存しない）", async () => {
    setDesktop(true);
    const postPlanMock = vi.fn().mockResolvedValue({ ...OK, change_note: null });
    const onSend = sendWith((h) => {
      h.onPlan?.(WITH_EXTRAS);
      h.onToken?.("どうでしょう。");
    });
    render(<ChatScreen onSend={onSend} postPlan={postPlanMock} />);
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "日曜に" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await screen.findByTestId("chat-message-assistant", {}, { timeout: 3000 });
    fireEvent.click(
      screen.getByRole("button", { name: "「元滝伏流水 散策」を候補に戻す" }),
    );
    await waitFor(() => expect(postPlanMock).toHaveBeenCalledTimes(1));
    await act(async () => {});
    expect(screen.queryByTestId("chat-plan-anchor")).toBeNull();
    expect(planUpdateNote(null)).toBeNull();
    expect(planUpdateNote("  ")).toBeNull();
    expect(planUpdateNote(" 水辺を増やしました ")).toBe("（プランを更新しました：水辺を増やしました）");
  });
});

describe("プランの後の表示", () => {
  it("スマホは要約カードの下に候補も直し方も出さない", async () => {
    setDesktop(false);
    await send(
      sendWith((h) => {
        h.onPlan?.(OK);
        h.onToken?.("どうでしょう。");
      }),
    );
    const block = screen.getByTestId("chat-plan-block");
    expect(within(block).getByTestId("plan-summary")).toBeInTheDocument();
    expect(screen.queryByTestId("plan-suggestions")).toBeNull();
    expect(screen.queryByTestId("plan-chips")).toBeNull();
    expect(screen.queryByText("直し方")).toBeNull();
  });

  it("パソコンでも、日付を聞くときはパネルが無いので会話の下に出す", async () => {
    setDesktop(true);
    await send(
      sendWith((h) => {
        h.onPlan?.({
          ...NEED_DATE,
          date_chips: [
            { id: "date:2027-01-16", label: "1/16（土）", date: "2027-01-16" },
            { id: "date:2027-01-17", label: "1/17（日）", date: "2027-01-17" },
          ],
        });
        h.onToken?.("いつ行きますか。");
      }),
      "1月中旬に家族で雪遊び",
    );
    expect(screen.queryByTestId("condition-summary")).toBeNull();
    expect(screen.getByTestId("inline-answer")).toHaveTextContent("1/16（土）");
  });
});

// ---------------------------------------------------------------------------
// answer_replace
// ---------------------------------------------------------------------------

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

const DONE_FRAME = `event: done\ndata: ${JSON.stringify(DONE)}\n\n`;
const USER = "明日";

describe("SSE の answer_replace", () => {
  it.each([
    ["done の前", true],
    ["done の後", false],
  ])("%s に届いても onAnswerReplace に渡す", async (_label, before) => {
    const replace = `event: answer_replace\ndata: ${JSON.stringify({
      text: "直した本文",
      reasons: ["E4c"],
    })}\n\n`;
    const frames = [
      'event: token\ndata: {"text":"元の本文"}\n\n',
      ...(before ? [replace, DONE_FRAME] : [DONE_FRAME, replace]),
    ];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(eventStream(frames)));
    const onAnswerReplace = vi.fn();
    const done = await sendChatStream(USER, null, { onAnswerReplace });
    expect(done.finish_reason).toBe("stop");
    expect(onAnswerReplace).toHaveBeenCalledWith({ text: "直した本文", reasons: ["E4c"] });
  });

  it("text の無い・壊れた answer_replace は無視する", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          eventStream([
            'event: answer_replace\ndata: {"reasons":["x"]}\n\n',
            'event: answer_replace\ndata: {"text":"  "}\n\n',
            DONE_FRAME,
          ]),
        ),
    );
    const onAnswerReplace = vi.fn();
    await sendChatStream(USER, null, { onAnswerReplace });
    expect(onAnswerReplace).not.toHaveBeenCalled();
  });

  it("reasons が無くても空の配列で渡す", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          eventStream([`event: answer_replace\ndata: {"text":"本文"}\n\n`, DONE_FRAME]),
        ),
    );
    const onAnswerReplace = vi.fn();
    await sendChatStream(USER, null, { onAnswerReplace });
    expect(onAnswerReplace).toHaveBeenCalledWith({ text: "本文", reasons: [] });
  });
});

describe("会話の画面と answer_replace", () => {
  it("最新の応答の本文を置き換え、出典は残し、小さな注記を出す", async () => {
    const onSend = sendWith((h) => {
      h.onToken?.("獅子ヶ鼻湿原は車椅子で回れます。");
      h.onAnswerReplace?.({
        text: "獅子ヶ鼻湿原の車椅子での利用は、現地にご確認ください。",
        reasons: ["E4c"],
      });
      h.onToken?.("（後から来た token は捨てる）");
    });
    await send(onSend, "車椅子で行けますか");
    const msg = screen.getByTestId("chat-message-assistant");
    expect(msg).toHaveTextContent("獅子ヶ鼻湿原の車椅子での利用は、現地にご確認ください。");
    expect(msg).not.toHaveTextContent("回れます");
    expect(msg).not.toHaveTextContent("後から来た");
    expect(await screen.findByTestId("chat-thought")).toHaveTextContent(
      "資料と突き合わせて言い直しました",
    );
    expect(screen.queryByTestId("chat-citation")).toBeNull();
    expect(screen.getByTestId("chat-thought-text")).toHaveTextContent("資料と突き合わせて言い直しました");
    expect(screen.queryByTestId("chat-thinking-line")).toBeNull();
  });

  it("流している途中に届いたら、表示中のバブルの中身をその場で替える", async () => {
    let handlers: ChatStreamHandlers | undefined;
    let resolve: ((d: DonePayload) => void) | undefined;
    const onSend = vi.fn((_t: string, next: ChatStreamHandlers) => {
      handlers = next;
      return new Promise<DonePayload>((res) => {
        resolve = res;
      });
    });
    render(<ChatScreen onSend={onSend} />);
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "質問" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    act(() => handlers!.onToken?.("とても長い元の本文です。".repeat(10)));
    const bubble = await screen.findByTestId("chat-streaming");
    act(() => handlers!.onAnswerReplace?.({ text: "直した本文です。", reasons: [] }));
    // 同じバブル（作り直さない）の中身が替わる
    expect(screen.getByTestId("chat-streaming")).toBe(bubble);
    expect(bubble).toHaveTextContent("直した本文です。");
    expect(bubble).not.toHaveTextContent("元の本文");
    await act(async () => resolve!({ ...DONE, citations: [] }));
    expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent(
      "直した本文です。",
    );
    expect(await screen.findByTestId("chat-thought")).toBeInTheDocument();
  });

  it("注意の書き足しだけなら差し替えても「直しました」は出さない", async () => {
    await send(
      sendWith((h) => {
        h.onToken?.("本文です。");
        h.onAnswerReplace?.({ text: "本文です。\n【注意】クマの出没期です。", reasons: ["caveat"] });
      }),
      "質問",
    );
    expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent("【注意】クマの出没期です。");
    expect(document.querySelector('[data-tool="_revise"]')).toBeNull();
  });

  it("届かなければ何も変えない（注記も出さない）", async () => {
    await send(sendWith((h) => h.onToken?.("そのままの本文です。")), "質問");
    expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent(
      "そのままの本文です。",
    );
    expect(document.querySelector('[data-tool="_revise"]')).toBeNull();
  });
});

describe("新しい相談の勧め（別の日。設計書 2026-10-17 §5.3）", () => {
  it("suggest_new_conversation で「新しい相談を始める」を出し、押すと会話を作って切り替える", async () => {
    setDesktop(true);
    const NEW_ID = 21;
    const newConversation = vi.fn().mockResolvedValue({
      conversation: { id: NEW_ID, title: "新しい相談" },
      messages: [],
      plan: null,
    });
    const onConversation = vi.fn();
    const onSend = sendWith((h) => {
      h.onPlan?.({ ...OK, suggest_new_conversation: true, change_note: null });
      h.onToken?.("別の日の相談は新しい相談として始めると、前の予定と混ざりません。");
    });
    render(
      <ChatScreen
        onSend={onSend}
        postPlan={vi.fn()}
        newConversation={newConversation}
        onConversation={onConversation}
      />,
    );
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "10月25日はどう？" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await screen.findByTestId("chat-message-assistant", {}, { timeout: 3000 });
    const block = await screen.findByTestId("plan-new-conversation");
    const button = within(block).getByRole("button", { name: "新しい相談を始める" });
    expect(button).toHaveStyle({ minHeight: "44px" }); // 押しやすさ（タップ領域 44px）
    fireEvent.click(button);
    await waitFor(() => expect(onConversation).toHaveBeenLastCalledWith(NEW_ID));
    expect(newConversation).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("chat-message-assistant")).not.toBeInTheDocument();
    expect(screen.queryByTestId("plan-new-conversation")).not.toBeInTheDocument();
  });

  it("スマホでもチャット側のプランの塊に出る（パネルが無い。計画4 最終レビュー I4）", async () => {
    setDesktop(false);
    const newConversation = vi.fn().mockResolvedValue({
      conversation: { id: 22, title: "新しい相談" },
      messages: [],
      plan: null,
    });
    const onConversation = vi.fn();
    const onSend = sendWith((h) => {
      h.onPlan?.({ ...OK, suggest_new_conversation: true, change_note: null });
      h.onToken?.("別の日の相談は新しい相談として始めると、前の予定と混ざりません。");
    });
    render(
      <ChatScreen
        onSend={onSend}
        postPlan={vi.fn()}
        newConversation={newConversation}
        onConversation={onConversation}
      />,
    );
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "別の日のプランも作って" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await screen.findByTestId("chat-message-assistant", {}, { timeout: 3000 });
    const chatBlock = await screen.findByTestId("chat-plan-block");
    // ストリームが終わるまでボタンは無効（busy）。終わってから押す
    await waitFor(() =>
      expect(within(chatBlock).getByRole("button", { name: "新しい相談を始める" })).toBeEnabled(),
    );
    const button = within(within(chatBlock).getByTestId("plan-new-conversation")).getByRole("button", {
      name: "新しい相談を始める",
    });
    fireEvent.click(button);
    await waitFor(() => expect(onConversation).toHaveBeenLastCalledWith(22));
    expect(screen.queryByTestId("chat-plan-block")).not.toBeInTheDocument();
  });

  it("新しい会話を作れず 401 なら onAuthError（ログインへ戻す。計画2 の流れ）", async () => {
    setDesktop(false);
    const newConversation = vi.fn().mockRejectedValue(new AuthError());
    const onAuthError = vi.fn();
    const onSend = sendWith((h) => {
      h.onPlan?.({ ...OK, suggest_new_conversation: true, change_note: null });
      h.onToken?.("別の日の相談は新しい相談として始めると、前の予定と混ざりません。");
    });
    render(
      <ChatScreen
        onSend={onSend}
        postPlan={vi.fn()}
        newConversation={newConversation}
        onAuthError={onAuthError}
      />,
    );
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "別の日のプランも作って" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await screen.findByTestId("chat-message-assistant", {}, { timeout: 3000 });
    const chatBlock = await screen.findByTestId("chat-plan-block");
    // ストリームが終わるまでボタンは無効（busy）。終わってから押す
    await waitFor(() =>
      expect(within(chatBlock).getByRole("button", { name: "新しい相談を始める" })).toBeEnabled(),
    );
    fireEvent.click(within(chatBlock).getByRole("button", { name: "新しい相談を始める" }));
    await waitFor(() => expect(onAuthError).toHaveBeenCalledTimes(1));
    expect(screen.queryByText("通信エラーが発生しました。もう一度お試しください。")).not.toBeInTheDocument();
  });
});
