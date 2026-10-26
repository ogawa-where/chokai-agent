import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { ThinkingLine, ThoughtSummary, planTraceEntries } from "./ToolTrace";
import { setCurrentLang } from "../lib/i18n";

afterEach(() => { setCurrentLang("ja"); vi.unstubAllGlobals(); });
it("進行中は最新の一行に置き換え、読み上げる", () => {
  const entries = planTraceEntries([{ key: "read" }, { key: "weather" }, { key: "travel" }]);
  const { rerender } = render(<ThinkingLine entries={entries.slice(0, 1)} />);
  expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(1);
  expect(screen.getByRole("status")).toHaveAttribute("aria-live", "polite");
  expect(screen.getByTestId("chat-thinking-line")).toHaveTextContent("ご要望を読んでいます");
  rerender(<ThinkingLine entries={entries.slice(0, 2)} />);
  expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(1);
  expect(screen.getByTestId("chat-thinking-line")).toHaveTextContent("その日の天気と季節を確かめています");
  rerender(<ThinkingLine entries={entries} />);
  expect(screen.getByTestId("chat-thinking-line")).toHaveTextContent("移動の時間を計算しています");
  expect(screen.queryByText("ご要望を読んでいます…")).toBeNull();
  expect(screen.getByTestId("beech-thinking")).toBeInTheDocument();
});
it.each(["ja", "en"] as const)("終了したら閉じた見出しと散文になる（%s）", lang => {
  setCurrentLang(lang);
  const thought = lang === "ja" ? "天気を確かめました。移動に無理のない順番にしました。" : "I checked the weather. I allowed time for travel.";
  render(<ThoughtSummary entries={[]} thought={thought} elapsed_ms={12000} />);
  const details = screen.getByTestId("chat-thought");
  expect(details).not.toHaveAttribute("open");
  expect(screen.getByTestId("chat-thought-summary")).toHaveTextContent(lang === "ja" ? "12秒考えました" : "Thought for 12s");
  fireEvent.click(screen.getByTestId("chat-thought-summary"));
  expect(details).toHaveAttribute("open");
  expect(screen.getByTestId("chat-thought-text")).toHaveTextContent(thought);
  expect(details.querySelector("ul")).toBeNull();
  expect(details).not.toHaveTextContent("✓");
});
it.each(["ja", "en"] as const)("古い段を一文につなぎ、elapsed だけでは時間を出さない（%s）", lang => {
  setCurrentLang(lang);
  render(<ThoughtSummary entries={planTraceEntries([{ key: "read" }, { key: "weather" }, { key: "plan" }])} elapsed_ms={12000} />);
  expect(screen.getByTestId("chat-thought-summary")).toHaveTextContent(lang === "ja" ? "考えた内容" : "Thoughts");
  const text = screen.getByTestId("chat-thought-text").textContent!;
  expect(text).toContain(lang === "ja" ? "、" : ", ");
  expect(text.endsWith(lang === "ja" ? "。" : ".")).toBe(true);
  expect(text).not.toContain("✓");
  if (lang === "en") expect(text).not.toMatch(/[ぁ-ヺ一-龯]/u);
});
it("elapsed が無ければ考えた内容、短い時間は1秒に丸める", () => {
  const { rerender } = render(<ThoughtSummary thought="考えたこと。" entries={[]} />);
  expect(screen.getByTestId("chat-thought-summary")).toHaveTextContent("考えた内容");
  rerender(<ThoughtSummary thought="考えたこと。" entries={[]} elapsed_ms={10} />);
  expect(screen.getByTestId("chat-thought-summary")).toHaveTextContent("1秒考えました");
});
it("reduced-motion は不透明度の160msフェードを止める", () => {
  const css = readFileSync("src/styles/chat-thought.css", "utf8");
  expect(css).toMatch(/animation: chat-thought-fade 160ms/);
  expect(css).toMatch(/from \{ opacity: 0; \} to \{ opacity: 1; \}/);
  expect(css).toMatch(/prefers-reduced-motion: reduce[\s\S]*animation: none/);
});

it.each(["trace", "tools"])("再読み込みで meta.%s の答えに thought と経過時間を復元する", async kind => {
  const { ChatScreen } = await import("./ChatScreen");
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => ({
    conversation: { id: 12, title: "旅", started_at: "", last_at: "" }, plan: null, snapshot_id: null,
    messages: [{ id: 1, role: "assistant", content: "保存された答えです。", created_at: "", meta: {
      [kind]: kind === "trace" ? [{ key: "weather" }] : ["search_knowledge"],
      thought: "天気と移動を確かめました。余裕のある順番にしました。", elapsed_ms: 12000,
    } }],
  })} />);
  expect(await screen.findByTestId("chat-thought-summary")).toHaveTextContent("12秒考えました");
  expect(screen.getByTestId("chat-thought-text")).toHaveTextContent("天気と移動を確かめました。余裕のある順番にしました。");
  expect(screen.getByTestId("chat-thought").compareDocumentPosition(screen.getByText("保存された答えです。")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByTestId("chat-thinking-line")).toBeNull();
});

it("/chat の done から受け取った散文と時間を答えの上に残す", async () => {
  const { ChatScreen } = await import("./ChatScreen");
  render(<ChatScreen loadLatest={async () => null} onSend={async (_text, handlers) => {
    handlers.onToken?.("丸池様についての答えです。");
    return { finish_reason: "stop", citations: [], tool_calls: 0, context_chars_used: 0,
      thought: "湧水について確かめました。説明をまとめました。", elapsed_ms: 12000 };
  }} />);
  const input = await screen.findByTestId("chat-input");
  const { waitFor } = await import("@testing-library/react");
  await waitFor(() => expect(input).toBeEnabled());
  fireEvent.change(input, { target: { value: "丸池様について" } });
  fireEvent.click(screen.getByTestId("chat-send"));
  expect(await screen.findByTestId("chat-thought-summary")).toHaveTextContent("12秒考えました");
  expect(screen.getByTestId("chat-thought-text")).toHaveTextContent("湧水について確かめました。説明をまとめました。");
  expect(screen.queryByTestId("chat-thinking-line")).toBeNull();
});
