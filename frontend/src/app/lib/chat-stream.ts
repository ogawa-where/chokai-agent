import { parseFrame, readSSEFrames } from "./sse";
import { deviceHere } from "./geo";
// POST /chat（SSE）のクライアント
// EventSource は GET しか送れず POST ボディに履歴を載せられないので、fetch + ReadableStream の手読みにする。
// フレーム分解は TCP チャンク境界が JSON や行の途中に落ちても壊れない。
// フレームは `event: token\ndata: {"text":"..."}\n\n` の形。data の JSON に type を持つ形も後方互換で受ける。
// 会話の履歴とプランの状態はサーバが持つ。送るのは {conversation_id, message, client_turn_id}
import { ApiError, DisplayError, API_BASE, detailMessage, errorCodeOf, safeJson, type ErrorCode } from "./api";
import { AuthError } from "./auth";
import { errorText, t } from "./i18n";
import type { PlanPayload, PlanResponse } from "./plan";

/** /chat の応答ヘッダ。conversation_id: null で送ったとき、サーバが作った会話の id が載る。 */
export const CONVERSATION_HEADER = "X-Conversation-Id";

/** event: tool_start（schemas.ToolStartEvent）。id は astream_events の run_id。 */
export interface ToolStartPayload {
  id: string;
  tool: string;
  label: string;
  queries?: string[];
  pattern?: string;
  presearch?: boolean;
  /** scope_note が範囲外の判定をしたとき（挨拶・聞き取りの答えでは段を出さない） */
  out_of_scope?: boolean;
  planKey?: string;
}

/** event: tool_end。表示専用の要約でチャンク本文は載らない。 */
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

export interface Highlight {
  start: number;
  end: number;
  kind: "answer" | "fact" | "plan";
  text: string;
}

export function parseHighlights(value: unknown): Highlight[] {
  if (!Array.isArray(value)) return [];
  return value
    .filter((entry): entry is Highlight => {
      if (!entry || typeof entry !== "object") return false;
      const { start, end, kind, text } = entry;
      return (
        Number.isInteger(start) &&
        start >= 0 &&
        Number.isInteger(end) &&
        end > start &&
        ["answer", "fact", "plan"].includes(kind) &&
        typeof text === "string" &&
        !!text.trim()
      );
    })
    .slice(0, 3);
}

/** 答えの下のカード。天気は気象庁の予報の値、場所はナレッジの体験（サーバが写したもの）。 */
export interface WeatherCard {
  kind: "weather";
  date: string;
  area: string;
  weather: string;
  weather_code?: string | null;
  pops?: { from: number; to: number; pop: number }[];
  pop?: number | null;
  temp_max?: number | null;
  temp_min?: number | null;
  warnings?: string[];
  issued_at?: string | null;
}

export interface ActivityCard {
  kind: "activity";
  activity_id: string;
  title: string;
  line?: string | null;
  season?: string | null;
  area?: string | null;
  duration_label?: string | null;
  interest_label?: string | null;
  point?: { lat: number; lon: number; label?: string | null } | null;
  maps_url?: string | null;
  links?: { label: string; url: string }[];
  action?: { kind: "edit"; value: string } | null;
}

export type AnswerCard = WeatherCard | ActivityCard;

/** 形の崩れたカードは捨てる（作れないときは文だけ）。天気3枚・場所2枚まで。 */
export function parseCards(value: unknown): AnswerCard[] {
  if (!Array.isArray(value)) return [];
  const ok = (c: unknown): c is AnswerCard => {
    if (!c || typeof c !== "object") return false;
    const card = c as Record<string, unknown>;
    if (card.kind === "weather")
      return (
        typeof card.date === "string" &&
        /^\d{4}-\d{2}-\d{2}$/.test(card.date) &&
        typeof card.area === "string" &&
        typeof card.weather === "string" &&
        !!card.weather
      );
    if (card.kind === "activity")
      return typeof card.activity_id === "string" && typeof card.title === "string" && !!card.title;
    return false;
  };
  const cards = value.filter(ok);
  return [
    ...cards.filter((c) => c.kind === "weather").slice(0, 3),
    ...cards.filter((c) => c.kind === "activity").slice(0, 2),
  ];
}

/** event: done。本文は持たない（本文は token の累積が正）。 */
export interface DonePayload {
  highlights?: Highlight[];
  cards?: AnswerCard[];
  thought?: string | null;
  elapsed_ms?: number | null;
  finish_reason: FinishReason;
  citations: Citation[];
  tool_calls: number;
  context_chars_used: number;
}

/**
 * event: answer_replace。token で流した本文の一部をサーバが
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
  /** 変わらない識別子（llm_unreachable・llm_timeout・generic・chat_capacity など）。古いサーバには無い。 */
  code?: ErrorCode;
}

/** SSE を開く前のエラーの code（too_long・conversation_not_found・chat_busy・chat_capacity）を載せる応答ヘッダ。 */
export const ERROR_CODE_HEADER = "X-Error-Code";

/**
 * サーバのエラーの文を利用者の言語で。
 * 辞書に chat.err.<code> があれば英語はその文。日本語はサーバの文（今までと同じ。上限の字数も入る）を
 * そのまま出し、無いときだけ辞書の文。chat_busy/chat_capacity は両言語とも辞書の文。
 * 知らない code・code が無いときはサーバの文のまま。
 */
export function chatErrorText(code: string | null | undefined, serverText: string): string {
  return errorText(code, serverText);
}

export interface TurnPayload {
  user_message_id: number;
  question_message?: string | null;
}

export interface QueuePayload {
  position: number | null;
}

export type ChatStreamEvent =
  | ({ type: "queue" } & QueuePayload)
  | ({ type: "turn" } & TurnPayload)
  | ({ type: "token" } & { text: string })
  | ({ type: "tool_start" } & ToolStartPayload)
  | ({ type: "tool_end" } & ToolEndPayload)
  | ({ type: "plan" } & PlanPayload)
  | ({ type: "answer_replace" } & AnswerReplacePayload)
  | ({ type: "done" } & DonePayload)
  | ({ type: "error" } & ErrorPayload);

/** /plan は queue・result・error を送る。 */
export type PlanStreamEvent =
  | ({ type: "queue" } & QueuePayload)
  | ({ type: "result" } & PlanResponse)
  | ({ type: "error" } & { message: string; recoverable?: boolean; code?: ErrorCode });

export type SSEEventType = ChatStreamEvent["type"] | PlanStreamEvent["type"];

/** event 行を正として絞り込む。追加の検証で従来の受信処理を変えない。 */
function isChatEvent<K extends ChatStreamEvent["type"]>(
  type: string,
  _payload: Record<string, unknown>,
  expected: K,
): _payload is Record<string, unknown> & Omit<Extract<ChatStreamEvent, { type: K }>, "type"> {
  return type === expected;
}

export function createClientTurnId(): string {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  const bytes = new Uint8Array(16);
  if (globalThis.crypto?.getRandomValues) globalThis.crypto.getRandomValues(bytes);
  else for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
  bytes[6] = (bytes[6]! & 0x0f) | 0x40;
  bytes[8] = (bytes[8]! & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export interface ChatStreamHandlers {
  clientTurnId?: string;
  /** 今回の発話はプランを変更せず、質問への回答だけを求める。 */
  askOnly?: boolean;
  onQueue?: (position: number | null) => void;
  onTurn?: (payload: TurnPayload) => void;
  /** サーバへの保存が済んだ（タイプライターの表示とは別） */
  onDone?: (payload: DonePayload) => void;
  onToken?: (text: string) => void;
  onToolStart?: (payload: ToolStartPayload) => void;
  onToolEnd?: (payload: ToolEndPayload) => void;
  /** event: plan。LLM の文章より先に、確定したプランが1回届く。 */
  onPlan?: (payload: PlanPayload) => void;
  /** event: answer_replace。token の後（done の前でも後でも）に最大1回届く。 */
  onAnswerReplace?: (payload: AnswerReplacePayload) => void;
  /** 新しい会話（conversation_id: null）で送ったとき、サーバが作った会話の id を1回渡す。 */
  onConversation?: (conversationId: number) => void;
  signal?: AbortSignal;
}

/** サーバが error イベントで打ち切ったときの例外。recoverable なら再送を促せる。 */
export class ChatStreamError extends DisplayError {
  readonly recoverable: boolean;
  constructor(message: string, recoverable = false) {
    super(message);
    this.name = "ChatStreamError";
    this.recoverable = recoverable;
  }
}

/** SSE フレーム1つを {イベント名, データ} に分解する。data 行は複数行を改行で結合する。 */
export { parseFrame } from "./sse";

/**
 * 1ターンを送信し、SSE を読みながらハンドラへ配る。戻り値は done のペイロード。
 * error イベントは ChatStreamError として reject する（UI は会話の中に置く）。
 * `conversationId` が null なら新しい会話になり、その id を handlers.onConversation で渡す。
 */
export async function sendChatStream(
  text: string,
  conversationId: number | null,
  handlers: ChatStreamHandlers = {},
): Promise<DonePayload> {
  const response = await postChat(text, conversationId, handlers);
  // 401（セッション切れ）は AuthError。画面はログインへ戻す。
  if (response.status === 401) throw new AuthError();
  if (!response.ok) throw await chatHttpError(response);
  const stream = streamBodyOf(response);

  // 新しい会話ならサーバが作った id をヘッダで受け取る（SSE のイベントは増やさない）。
  if (conversationId === null) {
    const created = Number(response.headers.get(CONVERSATION_HEADER));
    if (Number.isInteger(created) && created > 0) handlers.onConversation?.(created);
  }

  let donePayload: DonePayload | undefined;

  const consume = (frame: string) => {
    const { name, data } = parseFrame(frame);
    if (!data) return;
    let payload: Record<string, unknown>;
    try {
      payload = JSON.parse(data) as Record<string, unknown>;
    } catch (cause) {
      console.error(cause);
      throw new ChatStreamError(t("err.stream_cut"), true);
    }
    // event: 行があればそれが正。無ければ data 側の type を見る。
    const type = name || (typeof payload.type === "string" ? payload.type : "");
    if (type === "queue") handlers.onQueue?.(typeof payload.position === "number" ? payload.position : null);
    else if (isChatEvent(type, payload, "turn")) handlers.onTurn?.(payload);
    else if (type === "token") {
      if (!donePayload) handlers.onToken?.(String(payload.text ?? ""));
    } // done のあとの token は捨てる
    else if (isChatEvent(type, payload, "tool_start")) handlers.onToolStart?.(payload);
    else if (isChatEvent(type, payload, "tool_end")) handlers.onToolEnd?.(payload);
    else if (isChatEvent(type, payload, "plan")) handlers.onPlan?.(payload);
    else if (type === "answer_replace") {
      // 本文が文字列でなければ無視する（置き換えは任意の後段。壊れた値で本文を消さない）。
      if (typeof payload.text === "string" && payload.text.trim())
        handlers.onAnswerReplace?.({
          text: payload.text,
          reasons: Array.isArray(payload.reasons) ? payload.reasons.map(String) : [],
        });
    } else if (isChatEvent(type, payload, "done")) {
      donePayload = {
        ...payload,
        ...("highlights" in payload ? { highlights: parseHighlights(payload.highlights) } : {}),
        ...("cards" in payload ? { cards: parseCards(payload.cards) } : {}),
      };
      handlers.onDone?.(donePayload);
    } else if (type === "error")
      throw new ChatStreamError(
        chatErrorText(
          typeof payload.code === "string" ? payload.code : null,
          String(payload.message ?? t("err.server")),
        ),
        Boolean(payload.recoverable),
      );
  };

  await readSSEFrames(stream, consume);

  if (!donePayload) {
    throw new ChatStreamError(t("err.stream_cut"), true);
  }
  return donePayload;
}

// /chat へ発話を POST する（通信断は ApiError、中断はそのまま投げる）。
async function postChat(text: string, conversationId: number | null, handlers: ChatStreamHandlers): Promise<Response> {
  try {
    return await fetch(`${API_BASE}/chat`, {
      method: "POST",
      headers: { "content-type": "application/json", accept: "text/event-stream" },
      // セッションの Cookie で本人を確かめる。履歴・プランの状態はサーバが会話から組み立てる。
      credentials: "include",
      body: JSON.stringify({
        ...(await deviceHere()),
        conversation_id: conversationId,
        message: text,
        client_turn_id: handlers.clientTurnId ?? createClientTurnId(),
        ...(handlers.askOnly ? { ask_only: true } : {}),
      }),
      signal: handlers.signal,
    });
  } catch (cause) {
    if (cause instanceof Error && cause.name === "AbortError") throw cause;
    throw new ApiError(0, cause, t("err.network"));
  }
}

// SSE を開く前のエラー（413 上限超過・422 バリデーション）は通常の JSON で来る。その中身から例外を作る。
async function chatHttpError(response: Response): Promise<ApiError> {
  const text = await response.text();
  const payload = text ? safeJson(text) : undefined;
  const serverText = detailMessage(response.status, payload);
  const code = errorCodeOf(response.status, payload, serverText, response.headers.get(ERROR_CODE_HEADER));
  return new ApiError(response.status, payload, chatErrorText(code, serverText), code);
}

// 応答が SSE として読めるか確かめ、読める本体を返す。
function streamBodyOf(response: Response): ReadableStream<Uint8Array> {
  const contentType = response.headers.get("content-type")?.toLowerCase() ?? "";
  if (!contentType.includes("text/event-stream")) {
    throw new ApiError(response.status, contentType, t("err.stream_failed"));
  }
  if (!response.body) throw new DisplayError(t("err.stream_unreadable"));
  return response.body;
}
