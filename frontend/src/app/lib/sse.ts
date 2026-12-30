// SSE のフレーム分解と、ストリームの読み取り
import { DisplayError } from "./api";
import { t } from "./i18n";

export function parseFrame(frame: string): { name: string; data: string } {
  let name = "";
  const data: string[] = [];
  for (const line of frame.split(/\r?\n/)) {
    if (line.startsWith("event:")) name = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  return { name, data: data.join("\n") };
}

/** 未完成のフレームを次のチャンクへ持ち越し、末尾まで順番に渡す。 */
export async function readSSEFrames(
  stream: ReadableStream<Uint8Array>,
  consume: (frame: string) => void,
): Promise<void> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      let chunk: ReadableStreamReadResult<Uint8Array>;
      try {
        chunk = await reader.read();
      } catch (cause) {
        // 利用者の停止（AbortError）はそのまま。それ以外の読み取りの失敗は、生のメッセージを見せず辞書の文にする
        if (cause instanceof Error && cause.name === "AbortError") throw cause;
        console.error(cause);
        throw new DisplayError(t("err.stream_cut"));
      }
      const { done, value } = chunk;
      buffer += decoder.decode(value, { stream: !done });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";
      for (const frame of frames) consume(frame);
      if (done) break;
    }
    if (buffer.trim()) consume(buffer);
  } finally {
    try {
      await reader.cancel();
    } catch {
      // 後始末の失敗で元のエラーを隠さない。
    } finally {
      reader.releaseLock();
    }
  }
}
