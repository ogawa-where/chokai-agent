// 再読み込みで、最後に開いていた会話へ戻る。「新しい相談」で作った空の会話が「最新」のままでも。
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../src/app/App";
import { readLastConversation, rememberLastConversation } from "../src/app/lib/lastConversation";

const json = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const ME = { login_id: "K7M2P9QX", display_name: "はるか", lang: "ja", role: "member" };
const detail = (id: number, text: string | null) => ({
  conversation: {
    id,
    title: text ?? "新しい相談",
    started_at: "2026-12-18T01:00:00Z",
    last_at: "2026-12-18T02:00:00Z",
  },
  messages: text ? [{ id: id * 10, role: "user", content: text, created_at: "2026-12-18T01:00:00Z", meta: {} }] : [],
  plan: null,
  snapshot_id: null,
});

let fetched: string[] = [];
function stubServer() {
  fetched = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      fetched.push(url);
      if (/\/auth\/me$/.test(url)) return json(200, ME);
      if (/\/conversations\/latest$/.test(url)) return json(200, detail(6, null)); // 空の新しい会話が「最新」
      if (/\/conversations\/5$/.test(url)) return json(200, detail(5, "過去の相談の発話"));
      if (/\/conversations$/.test(url)) return json(200, []);
      return json(200, {});
    }),
  );
}

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, "", "/");
  stubServer();
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("最後に開いていた会話の記憶", () => {
  it("利用者ごとに覚え、壊れた値は無いものとして扱う", () => {
    rememberLastConversation("K7M2P9QX", 5);
    expect(readLastConversation("K7M2P9QX")).toBe(5);
    expect(readLastConversation("OTHER")).toBeNull();
    localStorage.setItem("chokai.conversation.K7M2P9QX", "abc");
    expect(readLastConversation("K7M2P9QX")).toBeNull();
  });

  it("再読み込みで、覚えている会話を開き、最新の会話（空）は読まない", async () => {
    rememberLastConversation("K7M2P9QX", 5);
    render(<App />);
    await screen.findByText("過去の相談の発話");
    expect(fetched.some((u) => /\/conversations\/5$/.test(u))).toBe(true);
    expect(fetched.some((u) => /\/conversations\/latest$/.test(u))).toBe(false);
  });

  it("開いた会話を覚える（最新の会話を読んだときも）", async () => {
    render(<App />);
    await waitFor(() => expect(fetched.some((u) => /\/conversations\/latest$/.test(u))).toBe(true));
    await waitFor(() => expect(readLastConversation("K7M2P9QX")).toBe(6));
  });
});
