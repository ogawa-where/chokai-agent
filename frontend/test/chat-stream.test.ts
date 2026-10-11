// SSE クライアントの単体テスト（oc2026 test/lib.api-stream.test.ts の改修流用）。
// チャンク跨ぎ・JSON 途中分割・error の reject という「SSE で一番間違えやすい所」を
// そのまま引き継ぎ、イベント体系を 04編 §2.2（event: 行 + data: JSON）へ差し替えた。
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../src/app/lib/api";
import {
  ChatStreamError,
  sendChatStream,
  trimHistory,
  type ChatMessageWire,
  type DonePayload,
  type ToolEndPayload,
  type ToolStartPayload,
} from "../src/app/lib/chat-stream";

function eventStream(chunks: string[]): Response {
  const encoder = new TextEncoder();
  return new Response(
    new ReadableStream({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
        controller.close();
      },
    }),
    { status: 200, headers: { "content-type": "text/event-stream; charset=utf-8" } },
  );
}

const USER: ChatMessageWire[] = [{ role: "user", content: "丸池様ってどんなところ？" }];

afterEach(() => vi.unstubAllGlobals());

describe("sendChatStream", () => {
  it("行とJSONをまたぐチャンクを復元し、token/tool_start/tool_end/done を処理する", async () => {
    const onToken = vi.fn();
    const onToolStart = vi.fn();
    const onToolEnd = vi.fn();
    const wire = [
      'event: tool_start\ndata: {"id":"run-1","tool":"search_knowledge",',
      '"label":"ナレッジを検索中: 丸池様","queries":["丸池様"]}\n\n',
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

    const done = await sendChatStream(USER, { onToken, onToolStart, onToolEnd });

    expect(onToken.mock.calls.map(([t]) => t).join("")).toBe("丸池様は神秘的な湧水池です。");
    const start = onToolStart.mock.calls[0][0] as ToolStartPayload;
    expect(start).toMatchObject({ id: "run-1", tool: "search_knowledge", queries: ["丸池様"] });
    const end = onToolEnd.mock.calls[0][0] as ToolEndPayload;
    // start/end の対応付けは id（= astream_events の run_id。04編 §4.5-2）で行う。
    expect(end.id).toBe(start.id);
    expect(end).toMatchObject({ hit_count: 5, no_hit: false });
    expect(done as DonePayload).toMatchObject({ finish_reason: "stop", tool_calls: 1 });
    expect(done.citations[0].heading_path).toEqual(["4. 主要湧水地", "4.3 丸池様"]);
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

    await sendChatStream(USER, {
      onToolStart: (p) => started.push(p.id),
      onToolEnd: (p) => ended.push(p.id),
    });

    expect(started).toEqual(["run-1", "run-2"]);
    expect(ended).toEqual(["run-2", "run-1"]);
  });

  it("errorイベントをrejectする（recoverable を保持する）", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        eventStream([
          'event: error\ndata: {"message":"AIサーバーに接続できませんでした。","recoverable":false}\n\n',
        ]),
      ),
    );

    await expect(sendChatStream(USER)).rejects.toThrow("AIサーバーに接続できませんでした。");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        eventStream(['event: error\ndata: {"message":"失敗","recoverable":true}\n\n']),
      ),
    );
    await expect(sendChatStream(USER)).rejects.toBeInstanceOf(ChatStreamError);
  });

  it("done が来ずにストリームが閉じたら失敗として扱う", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(eventStream(['event: token\ndata: {"text":"途中"}\n\n'])),
    );
    await expect(sendChatStream(USER)).rejects.toThrow(/最後まで届きませんでした/);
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
    await expect(sendChatStream(USER)).rejects.toThrow(/上限（40件）/);
    await expect(sendChatStream(USER)).rejects.toBeInstanceOf(ApiError);
  });

  it("POST /chat に {messages} を送る", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      eventStream(['event: done\ndata: {"finish_reason":"stop","citations":[],"tool_calls":0,"context_chars_used":0}\n\n']),
    );
    vi.stubGlobal("fetch", fetchMock);

    await sendChatStream(USER);

    expect(fetchMock.mock.calls[0][0]).toBe("/chat");
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({ messages: USER, plan_state: null });
    expect((init.headers as Record<string, string>).accept).toBe("text/event-stream");
  });

  it("data の JSON に type を持つ形（06編 §3.2 互換）も読める", async () => {
    const onToken = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        eventStream([
          'data: {"type":"token","text":"互換"}\n\n',
          'data: {"type":"done","finish_reason":"stop","citations":[],"tool_calls":0,"context_chars_used":0}\n\n',
        ]),
      ),
    );
    await sendChatStream(USER, { onToken });
    expect(onToken).toHaveBeenCalledWith("互換");
  });
});

describe("trimHistory（04編 §4.5-1: クライアント側で直近20往復に切る）", () => {
  const turn = (i: number): ChatMessageWire[] => [
    { role: "user", content: `q${i}` },
    { role: "assistant", content: `a${i}` },
  ];

  it("直近20往復（40件）に切り、先頭は user から始まる", () => {
    const long = Array.from({ length: 30 }, (_, i) => turn(i)).flat();
    const out = trimHistory(long);
    expect(out).toHaveLength(40);
    expect(out[0]).toEqual({ role: "user", content: "q10" });
    expect(out.at(-1)).toEqual({ role: "assistant", content: "a29" });
  });

  it("上限内の会話はそのまま送る", () => {
    const short = [...turn(0), { role: "user" as const, content: "続きは？" }];
    expect(trimHistory(short)).toEqual(short);
  });

  it("合計字数の上限を超えたら古い側から落とす", () => {
    const heavy: ChatMessageWire[] = [
      { role: "user", content: "あ".repeat(29_000) },
      { role: "assistant", content: "い".repeat(2_000) },
      { role: "user", content: "短い質問" },
    ];
    const out = trimHistory(heavy);
    expect(out.reduce((n, m) => n + m.content.length, 0)).toBeLessThanOrEqual(30_000);
    expect(out.at(-1)?.content).toBe("短い質問");
  });
});
