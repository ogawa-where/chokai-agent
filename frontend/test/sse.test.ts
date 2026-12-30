import { expect, it, vi } from "vitest";
import { parseFrame, readSSEFrames } from "../src/app/lib/sse";

it("CRLF・UTF-8・フレームの分割と末尾を順番どおりに読む", async () => {
  const bytes = new TextEncoder().encode("data: 鳥海\r\n\r\ndata: 終わり");
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const byte of bytes) controller.enqueue(new Uint8Array([byte]));
      controller.close();
    },
  });
  const frames: string[] = [];
  await readSSEFrames(stream, (frame) => {
    frames.push(frame);
  });
  expect(frames).toEqual(["data: 鳥海", "data: 終わり"]);
  expect(stream.locked).toBe(false);
});

it.each(["handler", "read", "cancel"])("失敗時もキャンセルしてロックを解放する: %s", async (failure) => {
  const error = new Error("original");
  const cancel = vi.fn(() => (failure === "cancel" ? Promise.reject(new Error("cleanup")) : undefined));
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      if (failure === "read") controller.error(error);
      else controller.enqueue(new TextEncoder().encode("data: {}\n\n"));
    },
    cancel,
  });
  const reader = stream.getReader();
  const cancelReader = vi.spyOn(reader, "cancel");
  vi.spyOn(stream, "getReader").mockReturnValue(reader);
  vi.spyOn(console, "error").mockImplementation(() => {});
  // 読み取りの失敗は辞書の文の例外に置き換わる（生のメッセージを画面に出さない）。それ以外はそのまま
  const rejected = readSSEFrames(stream, () => {
    throw error;
  });
  if (failure === "read") await expect(rejected).rejects.toMatchObject({ name: "DisplayError" });
  else await expect(rejected).rejects.toBe(error);
  expect(cancelReader).toHaveBeenCalledOnce();
  expect(stream.locked).toBe(false);
});

function streamOf(chunks: string[]) {
  const enc = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(c) {
      for (const x of chunks) c.enqueue(enc.encode(x));
      c.close();
    },
  });
}

it("複数行の data は parseFrame が改行で結合し、event 名を取る", () => {
  expect(parseFrame('event: result\ndata: {"a":\ndata: 1}')).toEqual({ name: "result", data: '{"a":\n1}' });
  expect(parseFrame("data:x")).toEqual({ name: "", data: "x" });
});

it("区切りの途中（\\r\\n\\r と \\n）で切れたチャンクも同じフレームに分ける", async () => {
  const frames: string[] = [];
  await readSSEFrames(streamOf(["event: a\r\ndata: 1\r", "\n\r", "\nevent: b\ndata: 2\n", "\ndata: 3\n"]), (f) => {
    frames.push(f);
  });
  expect(frames).toEqual(["event: a\r\ndata: 1", "event: b\ndata: 2", "data: 3\n"]);
});

it("末尾が空白だけなら余分なフレームを渡さない", async () => {
  const frames: string[] = [];
  await readSSEFrames(streamOf(["data: 1\n\n", "  \n"]), (f) => {
    frames.push(f);
  });
  expect(frames).toEqual(["data: 1"]);
});
