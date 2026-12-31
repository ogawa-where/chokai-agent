// 利用者に見せる文は辞書の文だけ。ブラウザの生の英語メッセージ（"network error"・JSON の構文エラー）を吹き出しに出さない。
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiError, displayText } from "../src/app/lib/api";
import { sendChatStream } from "../src/app/lib/chat-stream";
import { postPlan } from "../src/app/lib/plan";
import { authErrorMessage } from "../src/app/lib/auth";
import { setCurrentLang } from "../src/app/lib/i18n";

beforeEach(() => {
  setCurrentLang("ja");
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const enc = new TextEncoder();
const sse = (chunks: (string | Error)[]) =>
  new Response(
    new ReadableStream({
      start(c) {
        for (const ch of chunks) {
          if (ch instanceof Error) {
            c.error(ch);
            return;
          }
          c.enqueue(enc.encode(ch));
        }
        c.close();
      },
    }),
    { status: 200, headers: { "content-type": "text/event-stream" } },
  );

const RAW = /network error|Expected property|Unexpected token|JSON|Failed to fetch/i;
const messageOf = async (p: Promise<unknown>) => {
  try {
    await p;
  } catch (e) {
    return displayText(e, "FALLBACK");
  }
  return "no error";
};

it("chat: 途中の通信断（TypeError）は辞書の文になる", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(sse(['event: token\ndata: {"text":"a"}\n\n', new TypeError("network error")])),
  );
  const m = await messageOf(sendChatStream("q", 1, {}));
  expect(m).not.toMatch(RAW);
  expect(m).toBe("答えが途中で途切れました。通信が不安定なときに起きます。もう一度送ってください。");
});

it("chat: 壊れた JSON のフレームは辞書の文になる", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(sse(["event: token\ndata: {bad\n\n"])));
  const m = await messageOf(sendChatStream("q", 1, {}));
  expect(m).not.toMatch(RAW);
  expect(m).toBe("答えが途中で途切れました。通信が不安定なときに起きます。もう一度送ってください。");
});

it("plan: 途中の通信断・壊れたフレームも辞書の文になる", async () => {
  const action = { kind: "remove", activity_id: "ACT-1", reason: "visited" } as const;
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(sse([new TypeError("network error")])));
  expect(await messageOf(postPlan(1, action))).not.toMatch(RAW);
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(sse(["event: result\ndata: {bad\n\n"])));
  expect(await messageOf(postPlan(1, action))).not.toMatch(RAW);
});

it("displayText: ApiError と辞書の文を持つ例外だけ message を使い、それ以外は fallback（生の文は console へ）", () => {
  expect(displayText(new ApiError(500, null, "サーバの文"), "F")).toBe("サーバの文");
  expect(displayText(new TypeError("network error"), "F")).toBe("F");
  expect(displayText(new SyntaxError("Expected property name"), "F")).toBe("F");
  expect(console.error).toHaveBeenCalled();
});

it("auth: 生の Error の message を画面の 1 行にしない", () => {
  expect(authErrorMessage(new TypeError("Failed to fetch"))).not.toMatch(RAW);
});

it("F10: done のあとに来た token は本文に足さない", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        sse([
          'event: token\ndata: {"text":"本文"}\n\n',
          'event: done\ndata: {"finish_reason":"stop","citations":[],"tool_calls":0,"context_chars_used":0}\n\n',
          'event: token\ndata: {"text":"【遅れて来た追記】"}\n\n',
        ]),
      ),
  );
  const tokens: string[] = [];
  await sendChatStream("q", 1, { onToken: (x: string) => tokens.push(x) });
  expect(tokens.join("")).toBe("本文");
});
