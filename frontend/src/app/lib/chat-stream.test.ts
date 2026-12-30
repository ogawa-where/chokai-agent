import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import { sendChatStream } from "./chat-stream";
import { setCurrentLang } from "./i18n";

// 外側 nginx の回数制限（deploy/nginx/chokai-limits.conf）が /chat（SSE の POST）に返す 429 の JSON を、
// 画面が code から辞書の文にして出すこと。
const NGINX_429 = '{"detail":"いま混み合っています。少し待ってからもう一度送ってください","code":"chat_capacity"}';

function stub429(): void {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(NGINX_429, {
          status: 429,
          headers: { "content-type": "application/json; charset=utf-8", "X-Error-Code": "chat_capacity" },
        }),
    ),
  );
}

describe("sendChatStream の 429（nginx の回数制限）", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    setCurrentLang("ja");
  });

  it("日本語：code chat_capacity を持つ ApiError と辞書の文", async () => {
    stub429();
    setCurrentLang("ja");
    const err = await sendChatStream("こんにちは", null).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(429);
    expect((err as ApiError).code).toBe("chat_capacity");
    expect((err as ApiError).message).toBe("いま混み合っています。少し待ってからもう一度送ってください");
  });

  it("英語：辞書の英語の文", async () => {
    stub429();
    setCurrentLang("en");
    const err = await sendChatStream("hello", null).catch((e: unknown) => e);
    expect((err as ApiError).code).toBe("chat_capacity");
    expect((err as ApiError).message).toBe("The service is busy right now. Please wait a moment and try again.");
  });
});
