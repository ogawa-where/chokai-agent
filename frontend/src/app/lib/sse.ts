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
      const { done, value } = await reader.read();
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
