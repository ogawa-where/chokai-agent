import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { Md } from "./Md";
import { AssistantAnswer } from "./AssistantAnswer";
import { ChatScreen } from "./ChatScreen";
import { parseHighlights, sendChatStream, type DonePayload, type ChatStreamHandlers } from "../lib/chat-stream";

const highlight = { start: 99, end: 105, kind: "answer" as const, text: "予約は不要です" };
const done: DonePayload = {
  finish_reason: "stop",
  citations: [],
  tool_calls: 0,
  context_chars_used: 0,
  highlights: [highlight],
};
const marks = (container: HTMLElement) => [...container.querySelectorAll("mark.answer-mark")];

it("marks the exact plain sentence, taking in the sentence-final stop", () => {
  const { container } = render(<Md highlights={["予約は不要です。"]}>予約は不要です。</Md>);
  expect(marks(container).map((m) => m.textContent)).toEqual(["予約は不要です。"]);
});
it("includes a trailing English full stop in the mark", () => {
  const { container } = render(
    <Md highlights={["Added Mototaki Spring Water Walk (back at 16:05)"]}>
      {"Added Mototaki Spring Water Walk (back at 16:05). Next."}
    </Md>,
  );
  expect(marks(container).map((m) => m.textContent)).toEqual(["Added Mototaki Spring Water Walk (back at 16:05)."]);
});
it("splits a span across strong and em without replacing their elements", () => {
  const { container } = render(<Md highlights={["予約は不要です"]}>{"予約は**不要**で*す*。"}</Md>);
  expect(marks(container).map((m) => m.textContent)).toEqual(["予約は", "不要", "で", "す", "\u200b。"]);
  expect(container.querySelector("strong > mark")).toHaveTextContent("不要");
  expect(container.querySelector("em > mark")).toHaveTextContent("す");
});
it("marks displayed link text in a list item", () => {
  const { container } = render(
    <Md highlights={["受付で予約は不要です"]}>{"- [受付](https://example.com)で予約は不要です。\n- 次の項目"}</Md>,
  );
  expect(
    marks(container)
      .map((m) => m.textContent)
      .join(""),
  ).toBe("受付で予約は不要です。");
  expect(container.querySelector("li mark")).not.toBeNull();
  expect(container.querySelector("a")).toBeNull();
});
it("matches a saved Markdown slice across strong and plain text", () => {
  const { container } = render(
    <Md highlights={["祓川ヒュッテ**は予約不要で利用できます"]}>{"**祓川ヒュッテ**は予約不要で利用できます。"}</Md>,
  );
  expect(marks(container).map((m) => m.textContent)).toEqual(["祓川ヒュッテ", "は予約不要で利用できます。"]);
  expect(container.querySelector("strong > mark")).toHaveTextContent("祓川ヒュッテ");
});
it.each([
  ["- **営業時間**: 6:00〜21:30（最終受付21:00）※季節により変動", "営業時間**: 6:00〜21:30（最終受付21:00）"],
  ["**Opening hours:** 6:00–21:30 (last entry 21:00), with …", "Opening hours:** 6:00–21:30 (last entry 21:00)"],
])("keeps balanced closing brackets in a saved Markdown slice: %s", (markdown, span) => {
  const { container } = render(<Md highlights={[span]}>{markdown}</Md>);
  expect(
    marks(container)
      .map((m) => m.textContent)
      .join(""),
  ).toBe(span.replace(/\*\*/g, ""));
});
it.each([
  ["Hours (last entry 21:00)).", "Hours (last entry 21:00)"],
  ["Hours 21:00）", "Hours 21:00"],
  ["Hours （(last entry 21:00)）。", "Hours （(last entry 21:00)）。"],
])("trims trailing punctuation while retaining balanced brackets: %s", (span, expected) => {
  const { container } = render(<Md highlights={[span]}>{span}</Md>);
  expect(
    marks(container)
      .map((m) => m.textContent)
      .join(""),
  ).toBe(expected);
});
it.each(["*", "_"])("matches a saved slice with a trailing %s emphasis delimiter", (marker) => {
  const { container } = render(<Md highlights={[`alpha${marker} beta`]}>{`${marker}alpha${marker} beta`}</Md>);
  expect(marks(container).map((m) => m.textContent)).toEqual(["alpha", " beta"]);
  expect(container.querySelector("em > mark")).toHaveTextContent("alpha");
});
it("normalizes emphasis and U+200B before the collapsed whitespace fallback", () => {
  const { container } = render(<Md highlights={["__alpha__\u200b beta"]}>{"__alpha__  beta"}</Md>);
  expect(marks(container).map((m) => m.textContent)).toEqual(["alpha", "  beta"]);
  expect(container.querySelector("strong > mark")).toHaveTextContent("alpha");
});
it.each(["snake_case", "2*3"])("preserves literal markers within %s", (text) => {
  const { container } = render(<Md highlights={[text]}>{text}</Md>);
  expect(marks(container).map((m) => m.textContent)).toEqual([text]);
});
it("skips spans absent from the displayed body", () => {
  const { container } = render(<Md highlights={["ありません"]}>予約は不要です。</Md>);
  expect(marks(container)).toHaveLength(0);
});
it("does not allow literal raw mark tags, even with the plugin class", () => {
  const { container } = render(<Md>{'<mark>x</mark> <mark class="answer-mark">y</mark>'}</Md>);
  expect(container.querySelector("mark")).toBeNull();
});
it("ignores U+200B inserted by cjkSafeEmphasis", () => {
  const { container } = render(<Md highlights={["指定（無料）です"]}>{"**指定（無料）**です。"}</Md>);
  expect(
    marks(container)
      .map((m) => m.textContent)
      .join("")
      .replace(/\u200b/g, ""),
  ).toBe("指定（無料）です。");
  expect(container.querySelector("strong > mark")).not.toBeNull();
});
it("falls back to collapsed whitespace", () => {
  const { container } = render(<Md highlights={["Open daily from nine"]}>{"Open  daily\nfrom nine"}</Md>);
  expect(
    marks(container)
      .map((m) => m.textContent)
      .join(""),
  ).toBe("Open  daily\nfrom nine");
});
it("uses successive unused occurrences", () => {
  const { container } = render(<Md highlights={["予約不要", "予約不要"]}>予約不要、予約不要</Md>);
  expect(marks(container)).toHaveLength(2);
});
it.each(["first\n\nsecond", "- first\n- second", "> first\n\n> second"])("stops at the first block: %s", (text) => {
  const { container } = render(<Md highlights={["first\nsecond"]}>{text}</Md>);
  expect(marks(container).map((m) => m.textContent)).toEqual(["first"]);
});
it("matches AssistantAnswer after inline source removal", () => {
  const { container } = render(
    <AssistantAnswer highlights={[highlight.text]}>案内（出典: 資料）予約は不要です。</AssistantAnswer>,
  );
  expect(container.textContent).not.toContain("出典");
  expect(marks(container)[0]).toHaveTextContent(highlight.text);
});
it("adding highlights preserves the paragraph and strong DOM nodes", () => {
  const { container, rerender } = render(<AssistantAnswer>{"予約は**不要**です。"}</AssistantAnswer>);
  const p = container.querySelector("p"),
    strong = container.querySelector("strong");
  expect(marks(container)).toHaveLength(0);
  rerender(<AssistantAnswer highlights={[highlight.text]}>{"予約は**不要**です。"}</AssistantAnswer>);
  expect(container.querySelector("p")).toBe(p);
  expect(container.querySelector("strong")).toBe(strong);
  expect(marks(container)).toHaveLength(3);
});
it("restores saved meta.highlights while ignoring invalid entries", async () => {
  const { container } = render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () => ({
        conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
        plan: null,
        snapshot_id: null,
        messages: [
          {
            id: 1,
            role: "assistant",
            content: "案内（出典: 資料）予約は不要です。",
            created_at: "",
            meta: { highlights: [null, highlight, { text: "案内" }] },
          },
        ],
      })}
    />,
  );
  await waitFor(() => expect(marks(container)[0]).toHaveTextContent(highlight.text));
  expect(marks(container)).toHaveLength(1);
});
it("keeps streaming unmarked and marks the final answer after done", async () => {
  let handlers!: ChatStreamHandlers;
  let finish!: (value: DonePayload) => void;
  const { container } = render(
    <ChatScreen
      loadLatest={async () => null}
      onSend={async (_text, h) => {
        handlers = h;
        h.onToken?.("予約は不要です。");
        return await new Promise<DonePayload>((resolve) => {
          finish = resolve;
        });
      }}
    />,
  );
  const input = await screen.findByTestId("chat-input");
  await waitFor(() => expect(input).toBeEnabled());
  fireEvent.change(input, { target: { value: "予約は？" } });
  fireEvent.click(screen.getByTestId("chat-send"));
  await screen.findByText("予約は不要です。");
  expect(marks(container)).toHaveLength(0);
  const bubble = screen.getByTestId("chat-streaming");
  const paragraph = bubble.querySelector("p");
  act(() => {
    handlers.onAnswerReplace?.({ text: "案内（出典: 資料）予約は不要です。", reasons: [] });
    handlers.onDone?.(done);
    finish(done);
  });
  await waitFor(() => expect(marks(container)[0]).toHaveTextContent(highlight.text));
  expect(screen.getByTestId("chat-message-assistant")).toBe(bubble);
  expect(bubble.querySelector("p")).toBe(paragraph);
});
it("defines a dark amber token in .dark", () => {
  const css = readFileSync("src/styles/theme.css", "utf8");
  expect(css).toMatch(/\.dark\s*\{[^}]*--answer-mark:\s*#5A4720/i);
});
it("defensively filters highlight records and caps the result at three", () => {
  expect(parseHighlights(null)).toEqual([]);
  expect(
    parseHighlights([
      null,
      {},
      { ...highlight, start: -1 },
      { ...highlight, end: 99 },
      { ...highlight, kind: "bad" },
      { ...highlight, text: "" },
      highlight,
    ]),
  ).toEqual([highlight]);
  expect(parseHighlights(Array(4).fill(highlight))).toHaveLength(3);
});
it("sanitizes SSE done highlights for both callback and return value", async () => {
  const onDone = vi.fn();
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(
        new ReadableStream({
          start(controller) {
            controller.enqueue(
              new TextEncoder().encode(
                `event: done\ndata: ${JSON.stringify({ ...done, highlights: [null, highlight, {}] })}\n\n`,
              ),
            );
            controller.close();
          },
        }),
        { headers: { "content-type": "text/event-stream" } },
      ),
    ),
  );
  try {
    const result = await sendChatStream("予約は？", 1, { onDone });
    expect(result.highlights).toEqual([highlight]);
    expect(onDone).toHaveBeenCalledWith(result);
  } finally {
    vi.unstubAllGlobals();
  }
});
