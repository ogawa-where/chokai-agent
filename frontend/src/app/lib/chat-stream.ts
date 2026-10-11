// POST /chat（SSE）のクライアント。04編 §2.2 のイベント形式が正。
//
// EventSource は GET しか送れず POST ボディに履歴を載せられないので、
// oc2026 と同じく fetch + ReadableStream の手読みにする（06編 F3）。
// フレーム分解ループは oc2026 `sendChatStream` から無改造で流用した資産で、
// TCP チャンク境界が JSON や行の途中に落ちても壊れない（06編 F4）。
//
// バックエンドのフレームは
//     event: token\ndata: {"text":"..."}\n\n
// の形（`event:` 行にイベント名、`data:` 行にペイロード）。06編 §3.2 が想定していた
// 「data の JSON に type を持つ」形も後方互換で受ける。
import { ApiError, API_BASE, detailMessage, safeJson } from "./api";
import type { PlanPayload, PlanState } from "./plan";

export interface ChatMessageWire {
  role: "user" | "assistant";
  content: string;
}

/** event: tool_start（04編 §2.2 / schemas.ToolStartEvent）。id は astream_events の run_id。 */
export interface ToolStartPayload {
  id: string;
  tool: string;
  label: string;
  queries?: string[];
  pattern?: string;
}

/** event: tool_end（フィールドは 04編 §4.5-3 で確定）。表示専用の要約でチャンク本文は載らない。 */
export interface ToolEndPayload {
  id: string;
  tool: string;
  hit_count: number;
  no_hit: boolean;
  top_score?: number;
  docs: string[];
  total_matches?: number; // grep のみ
  expanded_from?: Record<string, string>; // grep のみ（{入力, 展開}）
  elapsed_ms: number;
}

export interface Citation {
  doc: string;
  heading_path: string[];
}

export type FinishReason = "stop" | "budget" | "error";

/** event: done。本文は持たない（本文は token の累積が正）。 */
export interface DonePayload {
  finish_reason: FinishReason;
  citations: Citation[];
  tool_calls: number;
  context_chars_used: number;
}

/**
 * event: answer_replace（21編 §7.4 の照合の後段）。token で流した本文の一部をサーバが
 * 直したとき、最新の応答の本文を text に置き換える。reasons は記録用（画面には出さない）。
 * 来ないこともある（来なければ token の累積がそのまま正）。
 */
export interface AnswerReplacePayload {
  text: string;
  reasons: string[];
}

export interface ErrorPayload {
  message: string;
  recoverable: boolean;
}

export type ChatStreamEvent =
  | ({ type: "token" } & { text: string })
  | ({ type: "tool_start" } & ToolStartPayload)
  | ({ type: "tool_end" } & ToolEndPayload)
  | ({ type: "plan" } & PlanPayload)
  | ({ type: "answer_replace" } & AnswerReplacePayload)
  | ({ type: "done" } & DonePayload)
  | ({ type: "error" } & ErrorPayload);

export interface ChatStreamHandlers {
  onToken?: (text: string) => void;
  onToolStart?: (payload: ToolStartPayload) => void;
  onToolEnd?: (payload: ToolEndPayload) => void;
  /** event: plan（21編 §7.1）。LLM の文章より先に、確定したプランが1回届く。 */
  onPlan?: (payload: PlanPayload) => void;
  /** event: answer_replace。token の後（done の前でも後でも）に最大1回届く。 */
  onAnswerReplace?: (payload: AnswerReplacePayload) => void;
  signal?: AbortSignal;
}

/** サーバが error イベントで打ち切ったときの例外。recoverable なら再送を促せる。 */
export class ChatStreamError extends Error {
  readonly recoverable: boolean;
  constructor(message: string, recoverable = false) {
    super(message);
    this.name = "ChatStreamError";
    this.recoverable = recoverable;
  }
}

/** クライアント側の履歴上限（04編 §4.5-1）。サーバは 40件/30,000字で 413。 */
export const HISTORY_MAX_TURNS = 20;
const HISTORY_MAX_CHARS = 30_000;

/**
 * 送信する履歴を直近 `maxTurns` 往復に切る（04編 §4.5-1）。
 * 合計字数の上限も同時に守り、先頭が assistant にならないよう整える
 * （会話は user の発話から始まるのが自然で、末尾は必ず今回の user 発話）。
 */
export function trimHistory(
  messages: ChatMessageWire[],
  maxTurns = HISTORY_MAX_TURNS,
  maxChars = HISTORY_MAX_CHARS,
): ChatMessageWire[] {
  let out = messages.slice(-maxTurns * 2);
  while (out.length > 1 && out.reduce((n, m) => n + m.content.length, 0) > maxChars) {
    out = out.slice(1);
  }
  while (out.length > 1 && out[0].role === "assistant") out = out.slice(1);
  return out;
}

/**
 * 連続する同じ role の発話を1つにまとめる。/plan の操作で会話に残す
 * 「（プランを更新しました：…）」は user 側の1行なので、次の発話と user が
 * 続く。モデルのチャットテンプレートが交互を前提にしていても崩れないよう、
 * 送る直前に改行でつなぐ（表示の履歴はそのまま）。
 */
export function mergeSameRole(messages: ChatMessageWire[]): ChatMessageWire[] {
  const out: ChatMessageWire[] = [];
  for (const m of messages) {
    const last = out[out.length - 1];
    if (last && last.role === m.role)
      out[out.length - 1] = { ...last, content: `${last.content}\n${m.content}` };
    else out.push({ ...m });
  }
  return out;
}

/** SSE フレーム1つを {イベント名, データ} に分解する。data 行は複数行を改行で結合する。 */
export function parseFrame(frame: string): { name: string; data: string } {
  let name = "";
  const data: string[] = [];
  for (const line of frame.split(/\r?\n/)) {
    if (line.startsWith("event:")) name = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  return { name, data: data.join("\n") };
}

/**
 * 1ターンを送信し、SSE を読みながらハンドラへ配る。戻り値は done のペイロード。
 * error イベントは ChatStreamError として reject する（UI は会話の中に置く）。
 */
export async function sendChatStream(
  messages: ChatMessageWire[],
  handlers: ChatStreamHandlers = {},
  planState: PlanState | null = null,
): Promise<DonePayload> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/chat`, {
      method: "POST",
      headers: { "content-type": "application/json", accept: "text/event-stream" },
      // plan_state は今のプランの状態（無ければ null）。サーバはこれを要約して
      // システムプロンプトに足す（21編 §7.1）。
      body: JSON.stringify({
        messages: trimHistory(mergeSameRole(messages)),
        plan_state: planState,
      }),
      signal: handlers.signal,
    });
  } catch (cause) {
    if (cause instanceof Error && cause.name === "AbortError") throw cause;
    throw new ApiError(
      0,
      cause,
      "サーバに接続できませんでした。通信環境を確認してください。",
    );
  }

  // SSE を開く前のエラー（413 上限超過・422 バリデーション）は通常の JSON で来る。
  if (!response.ok) {
    const text = await response.text();
    const payload = text ? safeJson(text) : undefined;
    throw new ApiError(response.status, payload, detailMessage(response.status, payload));
  }
  const contentType = response.headers.get("content-type")?.toLowerCase() ?? "";
  if (!contentType.includes("text/event-stream")) {
    throw new ApiError(
      response.status,
      contentType,
      "ストリーミング応答を受け取れませんでした。",
    );
  }
  if (!response.body) throw new Error("ストリーミング応答を読み取れませんでした");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let donePayload: DonePayload | undefined;

  const consume = (frame: string) => {
    const { name, data } = parseFrame(frame);
    if (!data) return;
    const payload = JSON.parse(data) as Record<string, unknown>;
    // event: 行があればそれが正。無ければ data 側の type を見る（06編 §3.2 互換）。
    const type = name || (typeof payload.type === "string" ? payload.type : "");
    if (type === "token") handlers.onToken?.(String(payload.text ?? ""));
    else if (type === "tool_start")
      handlers.onToolStart?.(payload as unknown as ToolStartPayload);
    else if (type === "tool_end")
      handlers.onToolEnd?.(payload as unknown as ToolEndPayload);
    else if (type === "plan") handlers.onPlan?.(payload as unknown as PlanPayload);
    else if (type === "answer_replace") {
      // 本文が文字列でなければ無視する（置き換えは任意の後段。壊れた値で本文を消さない）。
      if (typeof payload.text === "string" && payload.text.trim())
        handlers.onAnswerReplace?.({
          text: payload.text,
          reasons: Array.isArray(payload.reasons) ? payload.reasons.map(String) : [],
        });
    }
    else if (type === "done") donePayload = payload as unknown as DonePayload;
    else if (type === "error")
      throw new ChatStreamError(
        String(payload.message ?? "エラーが発生しました。もう一度お試しください。"),
        Boolean(payload.recoverable),
      );
  };

  // --- oc2026 から無改造で流用（未完成フレームは次チャンクへ持ち越す） ---
  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const frames = buffer.split(/\r?\n\r?\n/);
    buffer = frames.pop() ?? "";
    for (const frame of frames) consume(frame);
    if (done) break;
  }
  if (buffer.trim()) consume(buffer);
  // ------------------------------------------------------------------

  if (!donePayload) {
    throw new ChatStreamError(
      "応答が最後まで届きませんでした。もう一度お試しください。",
      true,
    );
  }
  return donePayload;
}
