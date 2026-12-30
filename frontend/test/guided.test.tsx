import { getChatInput, getChatSend } from "./helpers/chat";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { InlineAnswer } from "../src/app/components/InlineAnswer";
import { QuestionCard } from "../src/app/components/QuestionCard";
import { PlanChips } from "../src/app/components/PlanPanel";
import { PlanItinerary } from "../src/app/components/PlanItinerary";
import { cancelTurn, type PlanPayload, type Question } from "../src/app/lib/plan";
import { setCurrentLang } from "../src/app/lib/i18n";
import {
  createClientTurnId,
  sendChatStream,
  type ChatStreamHandlers,
  type DonePayload,
} from "../src/app/lib/chat-stream";
import fixture from "./fixtures/plan_ok.json";
const OK = fixture as PlanPayload;
const done: DonePayload = { finish_reason: "stop", citations: [], tool_calls: 0, context_chars_used: 0 };
const question: Question = {
  key: "has_car",
  text: "車で行きますか？",
  options: [{ label: "車なし", action: { kind: "set_condition", key: "has_car", value: false } }],
  free_text: true,
};
afterEach(() => vi.unstubAllGlobals());

it.each(["ja", "en"] as const)("%s: inline date/time and question send structured actions", (lang) => {
  setCurrentLang(lang);
  const onAction = vi.fn();
  const { rerender } = render(
    <InlineAnswer plan={{ ...OK, status: "need_date" }} disabled={false} onAction={onAction} />,
  );
  const box = screen.getByTestId("inline-answer");
  fireEvent.click(within(box).getByRole("button", { name: lang === "ja" ? "明日" : "Tomorrow" }));
  fireEvent.click(within(box).getByRole("button", { name: lang === "ja" ? "決定" : "Done" }));
  expect(onAction).toHaveBeenLastCalledWith(
    { kind: "set_condition", key: "visit_date", value: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/) },
    expect.any(String),
  );
  rerender(<InlineAnswer plan={{ ...OK, status: "need_time" }} disabled={false} onAction={onAction} />);
  fireEvent.click(screen.getByRole("button", { name: "13:00" }));
  fireEvent.click(screen.getByRole("button", { name: "16:00" }));
  fireEvent.click(screen.getByRole("button", { name: lang === "ja" ? "決定" : "Done" }));
  expect(onAction).toHaveBeenLastCalledWith(
    {
      kind: "set_conditions",
      items: [
        { key: "start_time", value: 780 },
        { key: "end_time", value: 960 },
      ],
    },
    lang === "ja" ? "13時から16時まで" : "From 13:00 to 16:00",
  );
  rerender(<QuestionCard question={question} disabled={false} onAction={onAction} />);
  fireEvent.click(screen.getByRole("button", { name: "車なし" }));
  expect(onAction).toHaveBeenLastCalledWith(question.options[0]!.action, "車なし");
  expect(screen.getByTestId("chat-question")).toHaveTextContent(lang === "ja" ? "自由に書く" : "Write my own");
});

async function setup(receiveTurn = true, receiveConversation = true) {
  let handlers!: ChatStreamHandlers;
  let resolve!: (d: DonePayload) => void;
  const onSend = vi.fn((_text: string, h: ChatStreamHandlers) => {
    handlers = h;
    return new Promise<DonePayload>((r) => {
      resolve = r;
    });
  });
  render(<ChatScreen onSend={onSend} loadLatest={async () => null} />);
  await waitFor(() => expect(getChatInput()).toBeEnabled());
  fireEvent.change(getChatInput(), { target: { value: "明日、滝へ" } });
  fireEvent.click(getChatSend());
  act(() => {
    if (receiveConversation) handlers.onConversation?.(8);
    if (receiveTurn) handlers.onTurn?.({ user_message_id: 42 });
  });
  return { handlers, resolve };
}

it.each([false, true])("stop keeps plan iff received (%s), ignores late events and completion", async (received) => {
  const fetchMock = vi.fn().mockResolvedValue(new Response('{"deleted":true}'));
  vi.stubGlobal("fetch", fetchMock);
  const { handlers, resolve } = await setup();
  act(() => {
    handlers.onToolStart?.({ id: "search", tool: "search_knowledge", label: "検索" });
    handlers.onToken?.("途中の本文");
    if (received) handlers.onPlan?.(OK);
  });
  await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
  expect(handlers.signal?.aborted).toBe(true);
  expect(screen.queryByTestId("chat-streaming")).toBeNull();
  expect(screen.getByTestId("chat-thought")).toBeInTheDocument();
  expect(getChatInput()).toHaveValue("");
  expect(screen.getByTestId("chat-message-user")).toBeInTheDocument();
  expect(Boolean(screen.queryByTestId("chat-plan-block"))).toBe(received);
  // Optional image-manifest GET is independent of cancelling a conversation.
  const cancellations = fetchMock.mock.calls.filter(([url]) => String(url).includes("/conversations/cancel"));
  expect(cancellations).toHaveLength(1);
  if (!received)
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/conversations/cancel"),
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        body: JSON.stringify({ client_turn_id: handlers.clientTurnId }),
      }),
    );
  await act(async () => {
    handlers.onToken?.("遅延");
    handlers.onPlan?.(OK);
    resolve(done);
  });
  expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent("途中の本文");
  expect(screen.queryByTestId("chat-streaming")).toBeNull();
});

it("keeps inline answers after the latest text-only reply during intake", async () => {
  let turn = 0;
  const postPlan = vi.fn().mockResolvedValue({ ...OK, question, change_note: "更新" });
  const onSend = vi.fn(async (_text: string, h: ChatStreamHandlers) => {
    h.onConversation?.(8);
    if (turn++ === 0) h.onPlan?.({ ...OK, status: "need_date", notes: ["日付を教えてください"] });
    h.onToken?.("返答");
    return done;
  });
  render(<ChatScreen onSend={onSend} postPlan={postPlan} loadLatest={async () => null} />);
  await waitFor(() => expect(getChatInput()).toBeEnabled());
  const send = () => {
    fireEvent.change(getChatInput(), { target: { value: "相談" } });
    fireEvent.click(getChatSend());
  };
  send();
  await screen.findByTestId("inline-answer");
  await waitFor(() => expect(getChatInput()).toBeEnabled());
  send();
  await waitFor(() => expect(screen.getAllByTestId("chat-message-assistant")).toHaveLength(2));
  const cards = screen.getAllByTestId("inline-answer");
  expect(cards).toHaveLength(1);
  expect(
    screen.getAllByTestId("chat-message-assistant")[1]!.compareDocumentPosition(cards[0]!) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

it.each(["ja", "en"] as const)("%s: forecast heading and no weather switch chips", (lang) => {
  setCurrentLang(lang);
  const plan = {
    ...OK,
    mode: "rain" as const,
    weather: { ...OK.weather, text: "雨", pop: 50 },
    chips: [
      { id: "rain_mode", label: "Rain" },
      { id: "fair_mode", label: "Fair" },
    ],
  };
  render(
    <>
      <PlanChips plan={plan} disabled={false} onAction={vi.fn()} />
      <PlanItinerary plan={plan} onAction={vi.fn()} />
    </>,
  );
  expect(screen.queryByTestId("plan-chips")).toBeNull();
  expect(screen.getByTestId("plan-weather")).toHaveAttribute(
    "aria-label",
    lang === "ja" ? "雨・降水確率50%" : "Rain · 50%",
  );
  expect(screen.getByTestId("plan-weather")).toHaveTextContent("50%");
});

it("cancel helper returns deleted and surfaces HTTP failures", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(new Response('{"deleted":false}'))
      .mockResolvedValueOnce(new Response('{"detail":"failed"}', { status: 500 })),
  );
  await expect(cancelTurn({ clientTurnId: "client-42" })).resolves.toEqual({ deleted: false });
  await expect(cancelTurn({ clientTurnId: "client-42" })).rejects.toThrow("failed");
});

it("question selections post the exact supplied action and show the next question", async () => {
  const next = {
    ...question,
    key: "effort",
    text: "山歩きは？",
    options: [{ label: "らく", action: { kind: "set_condition" as const, key: "effort", value: "easy" } }],
  };
  const postPlan = vi.fn().mockResolvedValue({ ...OK, question: next, change_note: "車なしにしました" });
  const onSend = async (_text: string, h: ChatStreamHandlers) => {
    h.onConversation?.(8);
    h.onPlan?.({ ...OK, question });
    h.onToken?.("プランです");
    return done;
  };
  render(<ChatScreen onSend={onSend} postPlan={postPlan} loadLatest={async () => null} />);
  await waitFor(() => expect(getChatInput()).toBeEnabled());
  fireEvent.change(getChatInput(), { target: { value: "明日" } });
  fireEvent.click(getChatSend());
  await waitFor(() =>
    expect(within(screen.getByTestId("chat-question")).getByRole("button", { name: "車なし" })).toBeEnabled(),
  );
  fireEvent.click(within(screen.getByTestId("chat-question")).getByRole("button", { name: "車なし" }));
  await screen.findByText("山歩きは？");
  expect(postPlan).toHaveBeenCalledWith(8, question.options[0]!.action, "車なし");
  expect(screen.getAllByTestId("chat-question")).toHaveLength(1);
  expect(screen.getAllByTestId("chat-message-user").slice(-1)[0]).toHaveTextContent("車なし");
  expect(screen.queryByTestId("chat-plan-anchor")).toBeNull();
  expect(screen.queryByText(/プランを更新しました/)).not.toBeInTheDocument();
});

it.each([false, true])(
  "reconciles server history after unsuccessful cancellation (transport failure=%s)",
  async (fails) => {
    const detail = {
      conversation: { id: 8, title: "相談", started_at: "", last_at: "" },
      messages: [
        { id: 42, role: "user", content: "明日、滝へ", created_at: "", meta: {} },
        { id: 43, role: "assistant", content: "サーバに保存された回答", created_at: "", meta: { plan: true } },
      ],
      plan: OK,
      snapshot_id: 1,
    };
    let reload!: () => void;
    const fetchMock = vi.fn((url: string) => {
      if (String(url).endsWith("/cancel"))
        return fails ? Promise.reject(new Error("offline")) : Promise.resolve(new Response('{"deleted":false}'));
      if (String(url).endsWith("/conversations/8"))
        return new Promise<Response>((resolve) => {
          reload = () => resolve(new Response(JSON.stringify(detail)));
        });
      return Promise.resolve(new Response("{}"));
    });
    vi.stubGlobal("fetch", fetchMock);
    const { handlers, resolve } = await setup();
    await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
    expect(getChatInput()).toBeDisabled();
    await act(async () => reload());
    expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent("サーバに保存された回答");
    expect(screen.getByTestId("chat-message-user")).toHaveTextContent("明日、滝へ");
    expect(screen.getByTestId("chat-plan-block")).toBeInTheDocument();
    expect(getChatInput()).toHaveValue("");
    expect(getChatInput()).toBeEnabled();
    expect(screen.getByRole("status")).toHaveTextContent("送信を取り消せませんでした。この発話は履歴に残ります");
    await act(async () => {
      handlers.onToken?.("古い本文");
      resolve(done);
    });
    expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent("サーバに保存された回答");
  },
);

it("reloads latest without a conversation id and restores text only when absent", async () => {
  const fetchMock = vi.fn((url: string) =>
    Promise.resolve(
      String(url).endsWith("/cancel")
        ? new Response('{"deleted":false}')
        : new Response(
            JSON.stringify({
              conversation: { id: 9, title: "相談", started_at: "", last_at: "" },
              messages: [{ id: 2, role: "assistant", content: "以前の回答", created_at: "", meta: {} }],
              plan: null,
              snapshot_id: null,
            }),
          ),
    ),
  );
  vi.stubGlobal("fetch", fetchMock);
  await setup(false, false);
  await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
  expect(fetchMock).toHaveBeenCalledWith(
    expect.stringContaining("/conversations/latest"),
    expect.objectContaining({ method: "GET", credentials: "include" }),
  );
  expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent("以前の回答");
  expect(getChatInput()).toHaveValue("明日、滝へ");
  expect(getChatInput()).toBeEnabled();
  expect(screen.queryByRole("status")).toBeNull();
});

it("keeps send locked if reconciliation fails, then retries the server restore", async () => {
  let attempts = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      if (String(url).endsWith("/cancel")) return Promise.reject(new Error("offline"));
      if (attempts++ === 0) return Promise.reject(new Error("offline"));
      return Promise.resolve(
        new Response(
          JSON.stringify({
            conversation: { id: 8, title: "相談", started_at: "", last_at: "" },
            messages: [{ id: 42, role: "user", content: "明日、滝へ", created_at: "", meta: {} }],
            plan: null,
            snapshot_id: null,
          }),
        ),
      );
    }),
  );
  await setup();
  await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
  expect(getChatInput()).toBeDisabled();
  expect(getChatInput()).toHaveValue("");
  expect(getChatSend()).toBeDisabled();
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "再読み込み" })));
  expect(getChatInput()).toBeEnabled();
  expect(getChatInput()).toHaveValue("");
  expect(screen.getByTestId("chat-message-user")).toHaveTextContent("明日、滝へ");
  expect(screen.getByRole("status")).toHaveTextContent("送信を取り消せませんでした。");
});

it("stop during typewriter drain immediately finalizes the completed exchange", async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response('{"deleted":false}'));
  vi.stubGlobal("fetch", fetchMock);
  const { handlers, resolve } = await setup();
  act(() => handlers.onToken?.("長い返答です。".repeat(100)));
  await act(async () => resolve(done));
  expect(screen.getByTestId("chat-stop")).toBeEnabled();
  fireEvent.click(screen.getByTestId("chat-stop"));
  await act(async () => {});
  expect(screen.queryByTestId("chat-streaming")).toBeNull();
  expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent("長い返答です。".repeat(100));
  expect(screen.getByTestId("chat-message-user")).toHaveTextContent("明日、滝へ");
  expect(getChatInput()).toHaveValue("");
  expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/cancel"))).toHaveLength(0);
});

it("awaits successful cancellation before allowing resend", async () => {
  let settle!: () => void;
  const fetchMock = vi.fn((url: string) =>
    String(url).includes("/cancel")
      ? new Promise<Response>((resolve) => {
          settle = () => resolve(new Response('{"deleted":true}'));
        })
      : Promise.resolve(new Response("{}")),
  );
  vi.stubGlobal("fetch", fetchMock);
  const { resolve } = await setup();
  fireEvent.click(screen.getByTestId("chat-stop"));
  await act(async () => resolve(done)); // Aborted stream settling must not unlock input.
  expect(getChatInput()).toBeDisabled();
  expect(screen.queryByTestId("chat-send")).toBeNull();
  await act(async () => settle());
  expect(getChatInput()).toBeEnabled();
  expect(getChatInput()).toHaveValue("明日、滝へ");
});

it("cancels by client id before turn identity or conversation header arrives", async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response('{"deleted":true}'));
  vi.stubGlobal("fetch", fetchMock);
  const { handlers, resolve } = await setup(false, false);
  await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
  expect(fetchMock).toHaveBeenCalledWith(
    expect.stringContaining("/conversations/cancel"),
    expect.objectContaining({ body: JSON.stringify({ client_turn_id: handlers.clientTurnId }) }),
  );
  expect(handlers.clientTurnId).toEqual(expect.any(String));
  act(() => handlers.onTurn?.({ user_message_id: 99 }));
  await act(async () => resolve(done));
  expect(getChatInput()).toBeEnabled();
  expect(getChatInput()).toHaveValue("明日、滝へ");
  expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/cancel"))).toHaveLength(1);
});

it("restores a cancelled assistant explanation as a normal reply with its plan anchor", async () => {
  render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () => ({
        conversation: { id: 8, title: "相談", started_at: "", last_at: "" },
        messages: [
          { id: 42, role: "user", content: "明日、滝へ", created_at: "", meta: {} },
          {
            id: 43,
            role: "assistant",
            content: "プランを作成しました",
            created_at: "",
            meta: { plan: true, cancelled: true },
          },
        ],
        plan: { ...OK, question },
        snapshot_id: 1,
      })}
    />,
  );
  expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent("プランを作成しました");
  expect(screen.getByTestId("chat-message-user")).toHaveTextContent("明日、滝へ");
  expect(screen.getByTestId("chat-plan-block")).toBeInTheDocument();
  expect(screen.getByTestId("chat-question")).toHaveTextContent(question.text);
});

it("dispatches turn identity and server done before the SSE transport closes", async () => {
  let stream!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      stream = controller;
    },
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response(body, { headers: { "Content-Type": "text/event-stream" } })),
  );
  const onTurn = vi.fn();
  const onDone = vi.fn();
  const result = sendChatStream("相談", 8, { onTurn, onDone });
  stream.enqueue(
    new TextEncoder().encode(
      `event: turn\ndata: {"user_message_id":42}\n\nevent: done\ndata: ${JSON.stringify(done)}\n\n`,
    ),
  );
  await waitFor(() => expect(onDone).toHaveBeenCalledWith(done));
  expect(onTurn).toHaveBeenCalledWith({ user_message_id: 42 });
  stream.close();
  await expect(result).resolves.toEqual(done);
  expect(JSON.parse(String(vi.mocked(fetch).mock.calls[0]![1]?.body))).toEqual({
    conversation_id: 8,
    message: "相談",
    client_turn_id: expect.any(String),
  });
});

it("stop after the done event but before transport close keeps the answered turn", async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response('{"deleted":false}'));
  vi.stubGlobal("fetch", fetchMock);
  const { handlers, resolve } = await setup();
  act(() => {
    handlers.onToken?.("確定した返答");
    handlers.onDone?.(done);
  });
  fireEvent.click(screen.getByTestId("chat-stop"));
  expect(handlers.signal?.aborted).toBe(false);
  await act(async () => resolve(done));
  expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent("確定した返答");
  expect(screen.getByTestId("chat-message-user")).toHaveTextContent("明日、滝へ");
  expect(getChatInput()).toHaveValue("");
  expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/cancel"))).toHaveLength(0);
});

it("hides the scroll button after stopping the first message, including later empty-screen scrolls", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"deleted":true}')));
  const { resolve } = await setup(false);
  const container = screen.getByTestId("chat-scroll-container");
  Object.defineProperties(container, {
    scrollHeight: { configurable: true, value: 1000 },
    clientHeight: { configurable: true, value: 500 },
    // 画面側が後から位置を書き込むので、書き込める値にしておく
    scrollTop: { configurable: true, writable: true, value: 0 },
  });
  fireEvent.scroll(container);
  expect(screen.getByTestId("chat-scroll-bottom")).toBeInTheDocument();
  expect(screen.getByTestId("chat-scroll-fade")).toBeInTheDocument(); // 矢印の下地の帯は矢印と一緒に出る
  await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
  expect(screen.queryByTestId("chat-message-user")).toBeNull();
  expect(screen.queryByTestId("chat-scroll-bottom")).toBeNull();
  expect(screen.queryByTestId("chat-scroll-fade")).toBeNull();
  fireEvent.scroll(screen.getByTestId("chat-scroll-container"));
  expect(screen.queryByTestId("chat-scroll-bottom")).toBeNull();
  await act(async () => resolve(done));
});

it.each([false, true])("uses a UUID v4 fallback without randomUUID (getRandomValues=%s)", (useCrypto) => {
  vi.stubGlobal("crypto", useCrypto ? { getRandomValues: crypto.getRandomValues.bind(crypto) } : {});
  const first = createClientTurnId();
  expect(first).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i);
  expect(first).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  expect(createClientTurnId()).not.toBe(first);
});

it("sends the same client turn id supplied by the composer", async () => {
  const fetchMock = vi.fn().mockImplementation(() =>
    Promise.resolve(
      new Response(`event: done\ndata: ${JSON.stringify(done)}\n\n`, {
        headers: { "Content-Type": "text/event-stream" },
      }),
    ),
  );
  vi.stubGlobal("fetch", fetchMock);
  await sendChatStream("相談", null, { clientTurnId: "client-known-turn" });
  expect(JSON.parse(String(fetchMock.mock.calls[0]![1].body))).toEqual({
    conversation_id: null,
    message: "相談",
    client_turn_id: "client-known-turn",
  });
});

it.each(["sse", "http", "done"])(
  "pending cancellation restores input without reload and ignores late %s",
  async (outcome) => {
    vi.stubGlobal("crypto", {});
    let respond!: (response: Response) => void;
    const fetchMock = vi.fn((url: string, _init?: RequestInit) => {
      void _init;
      if (String(url).endsWith("/chat"))
        return new Promise<Response>((resolve) => {
          respond = resolve;
        });
      return Promise.resolve(new Response(String(url).endsWith("/cancel") ? '{"deleted":false,"pending":true}' : "{}"));
    });
    vi.stubGlobal("fetch", fetchMock);
    render(
      <ChatScreen onSend={(text, handlers) => sendChatStream(text, null, handlers)} loadLatest={async () => null} />,
    );
    await waitFor(() => expect(getChatInput()).toBeEnabled());
    fireEvent.change(getChatInput(), { target: { value: "明日、滝へ" } });
    fireEvent.click(getChatSend());
    await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
    const chatCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/chat"))!;
    const cancelCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/cancel"))!;
    const sent = JSON.parse(String((chatCall as unknown as [string, RequestInit])[1].body));
    const cancelled = JSON.parse(String((cancelCall as unknown as [string, RequestInit])[1].body));
    expect(sent.client_turn_id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i);
    expect(cancelled.client_turn_id).toBe(sent.client_turn_id);
    await act(async () =>
      respond(
        outcome === "http"
          ? new Response('{"detail":"cancelled","code":"cancelled"}', {
              status: 409,
              headers: { "X-Error-Code": "cancelled" },
            })
          : new Response(
              outcome === "sse"
                ? 'event: error\ndata: {"message":"cancelled","code":"cancelled","recoverable":false}\n\n'
                : `event: done\ndata: ${JSON.stringify(done)}\n\n`,
              { headers: { "Content-Type": "text/event-stream" } },
            ),
      ),
    );
    expect(screen.queryByTestId("chat-message-user")).toBeNull();
    expect(screen.queryByTestId("chat-message-assistant")).toBeNull();
    expect(getChatInput()).toHaveValue("明日、滝へ");
    expect(getChatInput()).toBeEnabled();
    expect(screen.queryByRole("status")).toBeNull();
    expect(fetchMock.mock.calls.some(([url]) => /\/conversations(?:\/latest|\/\d+)$/.test(String(url)))).toBe(false);
  },
);

it("need_date の候補（期間の日）があれば、会話の中の選ぶ画面の近道はそれになり、カレンダーはその月を開く", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2026, 9, 21, 10));
  const { InlineAnswer } = await import("../src/app/components/InlineAnswer");
  const { LangProvider } = await import("../src/app/lib/i18n");
  const fixture = (await import("./fixtures/plan_ok.json")).default as unknown as PlanPayload;
  const plan: PlanPayload = {
    ...structuredClone(fixture),
    status: "need_date",
    date: null,
    date_chips: [
      { id: "date:2026-10-31", label: "10/31（土）", date: "2026-10-31" },
      { id: "date:2026-11-01", label: "11/1（日）", date: "2026-11-01" },
    ],
  };
  plan.plan_state.conditions.visit_date = { value: null, status: "unknown" };
  const onAction = vi.fn();
  render(
    <LangProvider initial="ja">
      <InlineAnswer plan={plan} disabled={false} onAction={onAction} />
    </LangProvider>,
  );
  expect(screen.getByRole("button", { name: "10/31（土）" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "今度の土曜" })).toBeNull();
  expect(screen.getByTestId("inline-answer")).toHaveTextContent("2026年10月");
  fireEvent.click(screen.getByRole("button", { name: "11/1（日）" }));
  expect(screen.getByTestId("inline-answer")).toHaveTextContent("2026年11月");
  vi.useRealTimers();
});

it.each([true, false, undefined])("first_ok=%s: 直し方の見出しと件数を切り替え、質問だけは残す", (first_ok) => {
  setCurrentLang("ja");
  const chips = ["other_area", "easier", "focus", "pets_off", "avoid_steep"].map((id) => ({ id, label: id }));
  render(
    <PlanChips
      plan={{ ...OK, first_ok, chips }}
      disabled={false}
      onAction={vi.fn()}
      extra={<button>質問だけ</button>}
    />,
  );
  const group = screen.getByTestId("plan-chips");
  expect(group.querySelector(".plan-section-label")?.textContent ?? null).toBe(first_ok ? "直し方" : null);
  expect(group.querySelectorAll(".plan-correction-link")).toHaveLength(first_ok ? 4 : 2);
  expect(within(group).getByRole("button", { name: "other_area" })).toBeVisible();
  expect(within(group).getByRole("button", { name: "focus" })).toBeVisible();
  expect(within(group).getByRole("button", { name: "質問だけ" })).toBeVisible();
});

it("直しの案は空の吹き出しと自由入力の案内を出さず、action と表示名を送る", () => {
  const onAction = vi.fn();
  const edit: Question = {
    kind: "edit",
    key: "edit",
    text: "",
    free_text: true,
    options: [
      { label: "延ばす", action: { kind: "edit", value: '{"end_time":1080}' } },
      { label: "このままで", action: { kind: "skip_question", key: "edit" } },
    ],
  };
  render(
    <>
      <QuestionCard question={edit} disabled={false} onAction={onAction} />
      <PlanChips
        plan={{ ...OK, question: edit }}
        disabled={false}
        onAction={onAction}
        extra={<button>質問だけ</button>}
      />
    </>,
  );
  const card = screen.getByTestId("chat-question");
  expect(card.querySelector("p")).toBeNull();
  expect(within(card).getAllByRole("button")).toHaveLength(2);
  fireEvent.click(within(card).getByRole("button", { name: "延ばす" }));
  expect(onAction).toHaveBeenLastCalledWith(edit.options[0]!.action, "延ばす");
  fireEvent.click(within(card).getByRole("button", { name: "このままで" }));
  expect(onAction).toHaveBeenLastCalledWith(edit.options[1]!.action, "このままで");
  expect(screen.getByTestId("plan-chips").querySelectorAll(".plan-correction-link")).toHaveLength(0);
  expect(screen.getByRole("button", { name: "質問だけ" })).toBeVisible();
});

// Model discovery has independent coverage; preserve chat fetch response sequences.
vi.mock("../src/app/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/app/lib/api")>()),
  getModel: vi.fn().mockResolvedValue({ active: "detailed", switching: false, models: [] }),
}));

it("チップ回答の最新の利用者要素を一度アンカーする", async () => {
  setCurrentLang("ja");
  // 滑らかな動きは rAF で自前に行うため、回数の確認は「視差を減らす」設定（scrollIntoView の即時）で行う。
  vi.stubGlobal(
    "matchMedia",
    (query: string) =>
      ({
        matches: query === "(prefers-reduced-motion: reduce)",
        media: query,
        addEventListener() {},
        removeEventListener() {},
        addListener() {},
        removeListener() {},
      }) as unknown as MediaQueryList,
  );
  const scroll = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {});
  const initial = { ...OK, status: "need_question", question } as PlanPayload;
  const next = { ...initial, question: { ...question, text: "次の質問", options: [] } };
  const postPlan = vi.fn().mockResolvedValue(next);
  render(
    <ChatScreen
      onSend={vi.fn()}
      postPlan={postPlan}
      loadLatest={async () => ({
        conversation: { id: 8, title: "相談", started_at: "", last_at: "" },
        messages: [{ id: 1, role: "assistant", content: question.text, created_at: "", meta: { plan: true } }],
        plan: initial,
        snapshot_id: 1,
      })}
    />,
  );
  await screen.findByTestId("chat-question");
  fireEvent.click(screen.getByRole("button", { name: "車なし" }));
  await waitFor(() => expect(postPlan).toHaveBeenCalled());
  await waitFor(() => expect(screen.getByTestId("chat-question")).toHaveTextContent("次の質問"));
  expect(scroll).toHaveBeenCalledTimes(1);
  expect(scroll.mock.instances[0]).toBe(screen.getByTestId("chat-message-user"));
  expect(scroll).toHaveBeenCalledWith({ block: "start", behavior: "auto" });
  scroll.mockRestore();
});
