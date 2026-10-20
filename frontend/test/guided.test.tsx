import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { InlineAnswer } from "../src/app/components/InlineAnswer";
import { QuestionCard } from "../src/app/components/QuestionCard";
import { PlanChips } from "../src/app/components/PlanPanel";
import { PlanItinerary } from "../src/app/components/PlanItinerary";
import { cancelTurn, type PlanPayload, type Question } from "../src/app/lib/plan";
import { setCurrentLang } from "../src/app/lib/i18n";
import { sendChatStream, type ChatStreamHandlers, type DonePayload } from "../src/app/lib/chat-stream";
import fixture from "./fixtures/plan_ok.json";
const OK = fixture as PlanPayload;
const done: DonePayload = { finish_reason: "stop", citations: [], tool_calls: 0, context_chars_used: 0 };
const question: Question = { key: "has_car", text: "車で行きますか？", options: [{ label: "車なし", action: { kind: "set_condition", key: "has_car", value: false } }], free_text: true };
afterEach(() => vi.unstubAllGlobals());

it.each(["ja", "en"] as const)("%s: inline date/time and question send structured actions", (lang) => {
  setCurrentLang(lang);
  const onAction = vi.fn();
  const { rerender } = render(<InlineAnswer plan={{ ...OK, status: "need_date" }} disabled={false} onAction={onAction} />);
  const box = screen.getByTestId("inline-answer");
  fireEvent.click(within(box).getByRole("button", { name: lang === "ja" ? "明日" : "Tomorrow" }));
  fireEvent.click(within(box).getByRole("button", { name: lang === "ja" ? "これで組み直す" : "Rebuild with these conditions" }));
  expect(onAction).toHaveBeenLastCalledWith({ kind: "set_condition", key: "visit_date", value: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/) });
  rerender(<InlineAnswer plan={{ ...OK, status: "need_time" }} disabled={false} onAction={onAction} />);
  fireEvent.click(screen.getByRole("button", { name: "13:00" }));
  fireEvent.click(screen.getByRole("button", { name: "16:00" }));
  fireEvent.click(screen.getByRole("button", { name: lang === "ja" ? "これで組み直す" : "Rebuild with these conditions" }));
  expect(onAction).toHaveBeenLastCalledWith({ kind: "set_conditions", items: [{ key: "start_time", value: 780 }, { key: "end_time", value: 960 }] });
  rerender(<QuestionCard question={question} disabled={false} onAction={onAction} />);
  fireEvent.click(screen.getByRole("button", { name: "車なし" }));
  expect(onAction).toHaveBeenLastCalledWith(question.options[0].action);
  expect(screen.getByTestId("chat-question")).toHaveTextContent(lang === "ja" ? "文章で答えていただいてもかまいません" : "You can also just type your answer");
});

async function setup(receiveTurn = true) {
  let handlers!: ChatStreamHandlers;
  let resolve!: (d: DonePayload) => void;
  const onSend = vi.fn((_text: string, h: ChatStreamHandlers) => { handlers = h; return new Promise<DonePayload>((r) => { resolve = r; }); });
  render(<ChatScreen onSend={onSend} loadLatest={async () => null} />);
  await waitFor(() => expect(screen.getByTestId("chat-input")).toBeEnabled());
  fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "明日、滝へ" } });
  fireEvent.click(screen.getByTestId("chat-send"));
  act(() => { handlers.onConversation?.(8); if (receiveTurn) handlers.onTurn?.({ user_message_id: 42 }); });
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
  expect(screen.queryByTestId("chat-tool-trace")).toBeNull();
  expect(screen.getByTestId("chat-input")).toHaveValue(received ? "" : "明日、滝へ");
  expect(Boolean(screen.queryByTestId("chat-message-user"))).toBe(received);
  expect(Boolean(screen.queryByTestId("chat-plan-block"))).toBe(received);
  // Optional image-manifest GET is independent of cancelling a conversation.
  const cancellations = fetchMock.mock.calls.filter(([url]) => String(url).includes("/conversations/8/cancel"));
  expect(cancellations).toHaveLength(received ? 0 : 1);
  if (!received) expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("/conversations/8/cancel"), expect.objectContaining({ method: "POST", credentials: "include", body: JSON.stringify({ message_id: 42 }) }));
  await act(async () => { handlers.onToken?.("遅延"); handlers.onPlan?.(OK); resolve(done); });
  expect(screen.queryByTestId("chat-message-assistant")).toBeNull();
  expect(screen.queryByTestId("chat-streaming")).toBeNull();
});

it("question action updates plan and inline answers only appear at the latest reply", async () => {
  let turn = 0;
  const postPlan = vi.fn().mockResolvedValue({ ...OK, question, change_note: "更新" });
  const onSend = vi.fn(async (_text: string, h: ChatStreamHandlers) => {
    h.onConversation?.(8);
    if (turn++ === 0) h.onPlan?.({ ...OK, status: "need_date", notes: ["日付を教えてください"] });
    h.onToken?.("返答");
    return done;
  });
  render(<ChatScreen onSend={onSend} postPlan={postPlan} loadLatest={async () => null} />);
  await waitFor(() => expect(screen.getByTestId("chat-input")).toBeEnabled());
  const send = () => { fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "相談" } }); fireEvent.click(screen.getByTestId("chat-send")); };
  send();
  await screen.findByTestId("inline-answer");
  await waitFor(() => expect(screen.getByTestId("chat-input")).toBeEnabled());
  send();
  await waitFor(() => expect(screen.getAllByTestId("chat-message-assistant")).toHaveLength(2));
  expect(screen.queryByTestId("inline-answer")).toBeNull();
});

it.each(["ja", "en"] as const)("%s: forecast heading and no weather switch chips", (lang) => {
  setCurrentLang(lang);
  const plan = { ...OK, mode: "rain" as const, weather: { ...OK.weather, pop: 50 }, chips: [{ id: "rain_mode", label: "Rain" }, { id: "fair_mode", label: "Fair" }] };
  render(<><PlanChips plan={plan} disabled={false} onAction={vi.fn()} /><PlanItinerary plan={plan} onAction={vi.fn()} /></>);
  expect(screen.queryByTestId("plan-chips")).toBeNull();
  expect(screen.getByTestId("plan-weather")).toHaveTextContent(lang === "ja" ? "☂ 雨の予報・降水確率50%" : "☂ Rain forecast · 50%");
});

it("cancel helper returns deleted and surfaces HTTP failures", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response('{"deleted":false}')).mockResolvedValueOnce(new Response('{"detail":"failed"}', { status: 500 })));
  await expect(cancelTurn(8, 42)).resolves.toEqual({ deleted: false });
  await expect(cancelTurn(8, 42)).rejects.toThrow("failed");
});

it("question selections post the exact supplied action and show the next question", async () => {
  const next = { ...question, key: "effort", text: "山歩きは？", options: [{ label: "らく", action: { kind: "set_condition" as const, key: "effort", value: "easy" } }] };
  const postPlan = vi.fn().mockResolvedValue({ ...OK, question: next, change_note: "車なしにしました" });
  const onSend = async (_text: string, h: ChatStreamHandlers) => { h.onConversation?.(8); h.onPlan?.({ ...OK, question }); h.onToken?.("プランです"); return done; };
  render(<ChatScreen onSend={onSend} postPlan={postPlan} loadLatest={async () => null} />);
  await waitFor(() => expect(screen.getByTestId("chat-input")).toBeEnabled());
  fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "明日" } });
  fireEvent.click(screen.getByTestId("chat-send"));
  await waitFor(() => expect(within(screen.getByTestId("chat-question")).getByRole("button", { name: "車なし" })).toBeEnabled());
  fireEvent.click(within(screen.getByTestId("chat-question")).getByRole("button", { name: "車なし" }));
  await screen.findByText("山歩きは？");
  expect(postPlan).toHaveBeenCalledWith(8, question.options[0].action);
  expect(screen.getAllByTestId("chat-question")).toHaveLength(1);
  expect(screen.getByTestId("chat-plan-note")).toHaveTextContent("車なしにしました");
});

it("failed cancellation is ignored and old completion cannot reset a resent turn", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  const { handlers, resolve } = await setup();
  await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
  fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "明後日、滝へ" } });
  fireEvent.click(screen.getByTestId("chat-send"));
  await act(async () => { resolve(done); });
  expect(screen.getByTestId("chat-stop")).toBeEnabled();
  expect(screen.getAllByTestId("chat-message-user")).toHaveLength(1);
  expect(screen.getByTestId("chat-message-user")).toHaveTextContent("明後日、滝へ");
  act(() => handlers.onToken?.("古い本文"));
  expect(screen.queryByTestId("chat-streaming")).toBeNull();
  await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
  expect(screen.getByTestId("chat-input")).toHaveValue("明後日、滝へ");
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
  expect(screen.getByTestId("chat-input")).toHaveValue("");
  expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/cancel"))).toHaveLength(0);
});


it.each([false, true])("awaits cancellation before allowing resend (failure=%s)", async (fails) => {
  let settle!: () => void;
  const fetchMock = vi.fn((url: string) => String(url).includes("/cancel")
    ? new Promise<Response>((resolve, reject) => { settle = () => fails ? reject(new Error("offline")) : resolve(new Response('{"deleted":true}')); })
    : Promise.resolve(new Response('{}')));
  vi.stubGlobal("fetch", fetchMock);
  const { resolve } = await setup();
  fireEvent.click(screen.getByTestId("chat-stop"));
  await act(async () => resolve(done)); // Aborted stream settling must not unlock input.
  expect(screen.getByTestId("chat-input")).toBeDisabled();
  expect(screen.queryByTestId("chat-send")).toBeNull();
  await act(async () => settle());
  expect(screen.getByTestId("chat-input")).toBeEnabled();
  expect(screen.getByTestId("chat-input")).toHaveValue("明日、滝へ");
});

it("restores input without cancelling when stopped before turn identity arrives", async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response('{}'));
  vi.stubGlobal("fetch", fetchMock);
  const { handlers, resolve } = await setup(false);
  await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
  act(() => handlers.onTurn?.({ user_message_id: 99 }));
  await act(async () => resolve(done));
  expect(screen.getByTestId("chat-input")).toBeEnabled();
  expect(screen.getByTestId("chat-input")).toHaveValue("明日、滝へ");
  expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/cancel"))).toHaveLength(0);
});

it("restores a cancelled assistant explanation as a normal reply with its plan anchor", async () => {
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => ({
    conversation: { id: 8, title: "相談", started_at: "", last_at: "" },
    messages: [
      { id: 42, role: "user", content: "明日、滝へ", created_at: "", meta: {} },
      { id: 43, role: "assistant", content: "プランを作成しました", created_at: "", meta: { plan: true, cancelled: true } },
    ],
    plan: { ...OK, question }, snapshot_id: 1,
  })} />);
  expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent("プランを作成しました");
  expect(screen.getByTestId("chat-message-user")).toHaveTextContent("明日、滝へ");
  expect(screen.getByTestId("chat-plan-block")).toBeInTheDocument();
  expect(screen.getByTestId("chat-question")).toHaveTextContent(question.text);
});


it("dispatches turn identity and server done before the SSE transport closes", async () => {
  let stream!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start(controller) { stream = controller; } });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(body, { headers: { "Content-Type": "text/event-stream" } })));
  const onTurn = vi.fn();
  const onDone = vi.fn();
  const result = sendChatStream("相談", 8, { onTurn, onDone });
  stream.enqueue(new TextEncoder().encode(`event: turn\ndata: {"user_message_id":42}\n\nevent: done\ndata: ${JSON.stringify(done)}\n\n`));
  await waitFor(() => expect(onDone).toHaveBeenCalledWith(done));
  expect(onTurn).toHaveBeenCalledWith({ user_message_id: 42 });
  stream.close();
  await expect(result).resolves.toEqual(done);
});

it("stop after the done event but before transport close keeps the answered turn", async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response('{"deleted":false}'));
  vi.stubGlobal("fetch", fetchMock);
  const { handlers, resolve } = await setup();
  act(() => { handlers.onToken?.("確定した返答"); handlers.onDone?.(done); });
  fireEvent.click(screen.getByTestId("chat-stop"));
  expect(handlers.signal?.aborted).toBe(false);
  await act(async () => resolve(done));
  expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent("確定した返答");
  expect(screen.getByTestId("chat-message-user")).toHaveTextContent("明日、滝へ");
  expect(screen.getByTestId("chat-input")).toHaveValue("");
  expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/cancel"))).toHaveLength(0);
});

it("hides the scroll button after stopping the first message, including later empty-screen scrolls", async () => {
  const { resolve } = await setup(false);
  const container = screen.getByTestId("chat-scroll-container");
  Object.defineProperties(container, {
    scrollHeight: { configurable: true, value: 1000 },
    clientHeight: { configurable: true, value: 500 },
    scrollTop: { configurable: true, value: 0 },
  });
  fireEvent.scroll(container);
  expect(screen.getByTestId("chat-scroll-bottom")).toBeInTheDocument();
  await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
  expect(screen.queryByTestId("chat-message-user")).toBeNull();
  expect(screen.queryByTestId("chat-scroll-bottom")).toBeNull();
  fireEvent.scroll(screen.getByTestId("chat-scroll-container"));
  expect(screen.queryByTestId("chat-scroll-bottom")).toBeNull();
  await act(async () => resolve(done));
});
