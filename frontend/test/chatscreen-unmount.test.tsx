// 画面を離れたら、進行中の送信を止める（分割で落ちた後始末の回帰）。
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ChatScreen } from "../src/app/components/ChatScreen";
import type { ChatStreamHandlers } from "../src/app/lib/chat-stream";

beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(vi.fn(() => null) as never);
});
afterEach(() => vi.restoreAllMocks());

it("送信の途中で画面を離れたら、送信の signal を止める", async () => {
  let signal: AbortSignal | undefined;
  const onSend = vi.fn((_text: string, handlers: ChatStreamHandlers) => {
    signal = handlers.signal;
    return new Promise<never>(() => {});
  });
  const { unmount } = render(<ChatScreen onSend={onSend} loadLatest={async () => null} />);
  const input = await screen.findByTestId("chat-input");
  await waitFor(() => expect(input).not.toBeDisabled());
  fireEvent.change(input, { target: { value: "こんにちは" } });
  fireEvent.click(screen.getByTestId("chat-send"));
  await waitFor(() => expect(onSend).toHaveBeenCalled());
  expect(signal?.aborted).toBe(false);
  unmount();
  expect(signal?.aborted).toBe(true);
});
