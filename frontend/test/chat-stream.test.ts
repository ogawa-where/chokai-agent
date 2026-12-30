// SSE クライアントの単体テスト
// チャンク跨ぎ・JSON 途中分割・error の reject という「SSE で一番間違えやすい所」を固定する
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../src/app/lib/api";
import {
  chatErrorText,
  ChatStreamError,
  CONVERSATION_HEADER,
  sendChatStream,
  type ToolEndPayload,
  type ToolStartPayload,
} from "../src/app/lib/chat-stream";
import { setCurrentLang } from "../src/app/lib/i18n";

function eventStream(chunks: string[], headers: Record<string, string> = {}): Response {
  const encoder = new TextEncoder();
  return new Response(
    new ReadableStream({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
        controller.close();
      },
    }),
    {
      status: 200,
      headers: { "content-type": "text/event-stream; charset=utf-8", ...headers },
    },
  );
}

const USER = "丸池様ってどんなところ？";
const DONE_FRAME =
  'event: done\ndata: {"finish_reason":"stop","citations":[],"tool_calls":0,"context_chars_used":0}\n\n';

afterEach(() => vi.unstubAllGlobals());

describe("sendChatStream", () => {
  it.each([true, false, undefined])("askOnly=%s is serialized only when true", async (askOnly) => {
    const fetchMock = vi.fn().mockResolvedValue(eventStream([DONE_FRAME]));
    vi.stubGlobal("fetch", fetchMock);
    await sendChatStream("q", 3, { askOnly });
    const body = JSON.parse(fetchMock.mock.calls[0]![1].body);
    expect(body).toMatchObject({ conversation_id: 3, message: "q" });
    if (askOnly) expect(body.ask_only).toBe(true);
    else expect(body).not.toHaveProperty("ask_only");
  });

  it("行とJSONをまたぐチャンクを復元し、token/tool_start/tool_end/done を処理する", async () => {
    const onToken = vi.fn();
    const onToolStart = vi.fn();
    const onToolEnd = vi.fn();
    const wire = [
      'event: tool_start\ndata: {"id":"run-1","tool":"search_knowledge",',
      '"label":"鳥海の情報を探しています: 丸池様","queries":["丸池様"]}\n\n',
      'event: tool_end\ndata: {"id":"run-1","tool":"search_knowledge","hit_count":5,',
      '"no_hit":false,"top_score":0.91,"docs":["06_水環境と湧水.md"],"elapsed_ms":240}\n\n',
      'event: token\ndata: {"text":"丸池',
      '様は"}\n\nevent: token\ndata: {"text":"神秘的な湧水池です。"}\n\n',
      "event: done\ndata: ",
      JSON.stringify({
        finish_reason: "stop",
        citations: [{ doc: "06_水環境と湧水.md", heading_path: ["4. 主要湧水地", "4.3 丸池様"] }],
        tool_calls: 1,
        context_chars_used: 4200,
      }),
      "\n\n",
    ];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(eventStream(wire)));

    const done = await sendChatStream(USER, null, { onToken, onToolStart, onToolEnd });

    expect(onToken.mock.calls.map(([t]) => t).join("")).toBe("丸池様は神秘的な湧水池です。");
    const start = onToolStart.mock.calls[0]![0] as ToolStartPayload;
    expect(start).toMatchObject({ id: "run-1", tool: "search_knowledge", queries: ["丸池様"] });
    const end = onToolEnd.mock.calls[0]![0] as ToolEndPayload;
    // start/end の対応付けは id（= astream_events の run_id）で行う。
    expect(end.id).toBe(start.id);
    expect(end).toMatchObject({ hit_count: 5, no_hit: false });
    expect(done).toMatchObject({ finish_reason: "stop", tool_calls: 1 });
    expect(done.citations[0]!.heading_path).toEqual(["4. 主要湧水地", "4.3 丸池様"]);
  });

  it("同じツールが複数回呼ばれても id ごとに tool_start と tool_end が対応する", async () => {
    const started: string[] = [];
    const ended: string[] = [];
    const wire = [
      'event: tool_start\ndata: {"id":"run-1","tool":"search_knowledge","label":"a","queries":["a"]}\n\n',
      'event: tool_start\ndata: {"id":"run-2","tool":"search_knowledge","label":"b","queries":["b"]}\n\n',
      'event: tool_end\ndata: {"id":"run-2","tool":"search_knowledge","hit_count":0,"no_hit":true,"docs":[],"elapsed_ms":10}\n\n',
      'event: tool_end\ndata: {"id":"run-1","tool":"search_knowledge","hit_count":3,"no_hit":false,"docs":[],"elapsed_ms":12}\n\n',
      'event: done\ndata: {"finish_reason":"stop","citations":[],"tool_calls":2,"context_chars_used":0}\n\n',
    ];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(eventStream(wire)));

    await sendChatStream(USER, null, {
      onToolStart: (p) => started.push(p.id),
      onToolEnd: (p) => ended.push(p.id),
    });

    expect(started).toEqual(["run-1", "run-2"]);
    expect(ended).toEqual(["run-2", "run-1"]);
  });

  it("errorイベントをrejectする（recoverable を保持する）", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          eventStream(['event: error\ndata: {"message":"AIサーバーに接続できませんでした。","recoverable":false}\n\n']),
        ),
    );

    await expect(sendChatStream(USER, null)).rejects.toThrow("AIサーバーに接続できませんでした。");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(eventStream(['event: error\ndata: {"message":"失敗","recoverable":true}\n\n'])),
    );
    await expect(sendChatStream(USER, null)).rejects.toBeInstanceOf(ChatStreamError);
  });

  it("error の code から利用者の言語の文を出す（英語。知らない code はサーバの文。最終レビュー I3）", async () => {
    const frame = (code: string) =>
      eventStream([
        `event: error\ndata: {"message":"AIサーバーに接続できませんでした。しばらくしてからお試しください。","recoverable":false,"code":"${code}"}\n\n`,
      ]);
    setCurrentLang("en");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(frame("llm_unreachable")));
    await expect(sendChatStream(USER, null)).rejects.toThrow(
      "Couldn't connect to the AI server. Please try again later.",
    );
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(frame("brand_new_code")));
    await expect(sendChatStream(USER, null)).rejects.toThrow(
      "AIサーバーに接続できませんでした。しばらくしてからお試しください。",
    );
    expect(chatErrorText(undefined, "server says")).toBe("server says");
    // 日本語はサーバの文のまま（今までと同じ）
    setCurrentLang("ja");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(frame("llm_timeout")));
    await expect(sendChatStream(USER, null)).rejects.toThrow(
      "AIサーバーに接続できませんでした。しばらくしてからお試しください。",
    );
  });

  it("SSE 開始前のエラーは X-Error-Code から英語の文（413・404）", async () => {
    setCurrentLang("en");
    const res = (status: number, detail: string, code: string) =>
      new Response(JSON.stringify({ detail }), {
        status,
        headers: { "content-type": "application/json", "X-Error-Code": code },
      });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(res(413, "文字数の上限（30000字）を超えています", "too_long")));
    await expect(sendChatStream(USER, null)).rejects.toThrow("Your message is too long. Please shorten it.");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(res(404, "会話が見つかりません", "conversation_not_found")));
    await expect(sendChatStream(USER, 9)).rejects.toThrow("The conversation wasn't found.");
    setCurrentLang("ja");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(res(413, "文字数の上限（30000字）を超えています", "too_long")));
    await expect(sendChatStream(USER, null)).rejects.toThrow("文字数の上限（30000字）を超えています");
  });

  it("done が来ずにストリームが閉じたら失敗として扱う", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(eventStream(['event: token\ndata: {"text":"途中"}\n\n'])));
    await expect(sendChatStream(USER, null)).rejects.toThrow(/答えが途中で途切れました/);
  });

  it("SSE 開始前のエラー（413/422）は ApiError の detail を message にする", async () => {
    // Response の body は一度しか読めないので、呼び出しごとに作り直す。
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(JSON.stringify({ detail: "メッセージ数の上限（40件）を超えています" }), {
            status: 413,
            headers: { "content-type": "application/json" },
          }),
      ),
    );
    await expect(sendChatStream(USER, null)).rejects.toThrow(/上限（40件）/);
    await expect(sendChatStream(USER, null)).rejects.toBeInstanceOf(ApiError);
  });

  it("409 turn_already_sent は code つきの ApiError で届く（ヘッダだけでも code を読む）", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(JSON.stringify({ detail: "同じ発話はもう送ってあります", code: "turn_already_sent" }), {
            status: 409,
            headers: { "content-type": "application/json", "X-Error-Code": "turn_already_sent" },
          }),
      ),
    );
    await expect(sendChatStream(USER, null)).rejects.toMatchObject({ status: 409, code: "turn_already_sent" });
  });

  it("POST /chat に {conversation_id, message} を Cookie 付きで送り、履歴は送らない", async () => {
    const fetchMock = vi.fn().mockResolvedValue(eventStream([DONE_FRAME]));
    vi.stubGlobal("fetch", fetchMock);

    await sendChatStream(USER, 7);

    expect(fetchMock.mock.calls[0]![0]).toBe("/chat");
    const init = fetchMock.mock.calls[0]![1] as RequestInit;
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    // 履歴・plan_state はサーバが会話から組み立てる。
    expect(JSON.parse(String(init.body))).toEqual({
      conversation_id: 7,
      message: USER,
      client_turn_id: expect.any(String),
    });
    expect((init.headers as Record<string, string>).accept).toBe("text/event-stream");
  });

  it("新しい会話（null）で送ると、応答ヘッダの会話 id を onConversation で渡す", async () => {
    const fetchMock = vi.fn().mockResolvedValue(eventStream([DONE_FRAME], { [CONVERSATION_HEADER]: "42" }));
    vi.stubGlobal("fetch", fetchMock);
    const onConversation = vi.fn();

    await sendChatStream(USER, null, { onConversation });

    const init = fetchMock.mock.calls[0]![1] as RequestInit;
    expect(JSON.parse(String(init.body))).toEqual({
      conversation_id: null,
      message: USER,
      client_turn_id: expect.any(String),
    });
    expect(onConversation).toHaveBeenCalledExactlyOnceWith(42);
  });

  it("会話 id を指定して送ったときは onConversation を呼ばない", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(eventStream([DONE_FRAME], { [CONVERSATION_HEADER]: "7" })));
    const onConversation = vi.fn();
    await sendChatStream(USER, 7, { onConversation });
    expect(onConversation).not.toHaveBeenCalled();
  });

  it("data の JSON に type を持つ形（06編 §3.2 互換）も読める", async () => {
    const onToken = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          eventStream([
            'data: {"type":"token","text":"互換"}\n\n',
            'data: {"type":"done","finish_reason":"stop","citations":[],"tool_calls":0,"context_chars_used":0}\n\n',
          ]),
        ),
    );
    await sendChatStream(USER, null, { onToken });
    expect(onToken).toHaveBeenCalledWith("互換");
  });
});

it("queue の人数更新と待機終了を通知する", async () => {
  const onQueue = vi.fn();
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        eventStream([
          'event: queue\ndata: {"position":2}\n\n',
          'event: queue\ndata: {"position":1}\n\n',
          'event: queue\ndata: {"position":null}\n\n',
          DONE_FRAME,
        ]),
      ),
  );
  await sendChatStream(USER, 1, { onQueue });
  expect(onQueue.mock.calls).toEqual([[2], [1], [null]]);
});

it("ハンドラの例外でも未読のストリームをキャンセルして解放する", async () => {
  const cancel = vi.fn();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(new TextEncoder().encode('event: token\ndata: {"text":"a"}\n\n'));
    },
    cancel,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response(stream, { headers: { "content-type": "text/event-stream" } })),
  );
  const error = new Error("handler");
  await expect(
    sendChatStream("q", 3, {
      onToken: () => {
        throw error;
      },
    }),
  ).rejects.toBe(error);
  expect(cancel).toHaveBeenCalledOnce();
  expect(stream.locked).toBe(false);
});
