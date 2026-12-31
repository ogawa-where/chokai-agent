// 生成中の読み直しの挙動を固定するテスト。
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChatScreen } from "../src/app/components/ChatScreen";
import type { ConversationDetail } from "../src/app/lib/conversations";

function conv(
  id: number,
  messages: Array<{ role: "user" | "assistant"; content: string }>,
  generating = false,
): ConversationDetail {
  return {
    conversation: { id, title: `相談${id}`, started_at: "", last_at: "" },
    messages: messages.map((m, i) => ({ id: i + 1, role: m.role, content: m.content, created_at: "", meta: {} })),
    plan: null,
    snapshot_id: null,
    generating,
  };
}

const ASK = { role: "user" as const, content: "ご飯はどこで食べる？" };
const REPLY = { role: "assistant" as const, content: "象潟の食堂がおすすめです。" };

beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(vi.fn(() => null) as never);
  vi.useFakeTimers({ shouldAdvanceTime: true });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  Reflect.deleteProperty(document, "hidden");
});

describe("生成中の読み直し", () => {
  it("約 2 分（40 回）で打ち切り、返事が来なかった発話として再送を出す", async () => {
    const loadConversation = vi.fn().mockResolvedValue(conv(12, [ASK], true));
    render(<ChatScreen onSend={vi.fn()} initialConversationId={12} loadConversation={loadConversation} />);
    expect(await screen.findByText("返答を作っています")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000 * 39 + 100);
    });
    expect(screen.getByText("返答を作っています")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "もう一度送る" })).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(screen.queryByText("返答を作っています")).toBeNull();
    expect(screen.getByRole("button", { name: "もう一度送る" })).toBeInTheDocument();
    const calls = loadConversation.mock.calls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(9000);
    });
    expect(loadConversation.mock.calls.length).toBe(calls);
  });

  it("タブが見えない間は読まず、見えたら読み直して返事を表示する", async () => {
    const loadConversation = vi
      .fn()
      .mockResolvedValueOnce(conv(12, [ASK], true))
      .mockResolvedValue(conv(12, [ASK, REPLY]));
    Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
    render(<ChatScreen onSend={vi.fn()} initialConversationId={12} loadConversation={loadConversation} />);
    expect(await screen.findByText("返答を作っています")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(9100);
    });
    expect(loadConversation).toHaveBeenCalledTimes(1);
    expect(screen.getByText("返答を作っています")).toBeInTheDocument();
    Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100);
    });
    expect(await screen.findByText("象潟の食堂がおすすめです。")).toBeInTheDocument();
    expect(screen.queryByText("返答を作っています")).toBeNull();
  });

  it("会話を切り替えたあとに届いた古い応答で、今の画面を上書きしない", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async (url: string) =>
          new Response(
            JSON.stringify(
              url === "/conversations"
                ? [{ id: 2, title: "別の相談", last_at: "2026-10-22T00:00:00Z", has_plan: false }]
                : [],
            ),
            { status: 200 },
          ),
      ),
    );
    let release: (d: ConversationDetail) => void = () => {};
    const late = new Promise<ConversationDetail>((resolve) => {
      release = resolve;
    });
    const loadConversation = vi
      .fn()
      .mockResolvedValueOnce(conv(12, [ASK], true))
      .mockReturnValueOnce(late)
      .mockResolvedValue(conv(2, [{ role: "user", content: "切り替え先の発話" }]));
    render(<ChatScreen onSend={vi.fn()} initialConversationId={12} loadConversation={loadConversation} />);
    expect(await screen.findByText("返答を作っています")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100);
    });
    expect(loadConversation).toHaveBeenCalledTimes(2);
    fireEvent.click(screen.getByTestId("sidebar-menu"));
    fireEvent.click(await screen.findByTestId("sidebar-conv-row"));
    expect(await screen.findByText("切り替え先の発話")).toBeInTheDocument();
    await act(async () => {
      release(conv(12, [ASK, REPLY]));
      await Promise.resolve();
    });
    expect(screen.getByText("切り替え先の発話")).toBeInTheDocument();
    expect(screen.queryByText("象潟の食堂がおすすめです。")).toBeNull();
    expect(screen.queryByText("返答を作っています")).toBeNull();
  });
});
