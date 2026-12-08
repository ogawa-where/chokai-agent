// バックエンド呼び出しの共通土台（oc2026 frontend/src/app/lib/api.ts から縮小移植）。
// Stage 1 のエンドポイントは POST /chat（SSE。chat-stream.ts が担当）と GET /health の
// 2つだけなので、ここには例外型と非ストリーミングの薄い request ラッパだけを置く。
//
// dev は Vite の proxy 経由で同一オリジン（VITE_API_BASE 未設定＝空文字）。
// 別オリジンのバックエンドを叩くときだけ VITE_API_BASE を設定する。
import { errorText, t } from "./i18n";

export const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

/** バックエンドのエラーの code（backend/app/schemas/errors.py の ErrorCode）。HTTP の本文・X-Error-Code・SSE の error で共通。 */
export type ErrorCode =
  | "unauthenticated" | "admin_required"
  | "password_required" | "password_wrong" | "too_many_attempts" | "name_taken" | "name_not_found"
  | "validation_error" | "invalid_action" | "too_long" | "not_savable"
  | "unsupported_media_type" | "empty_body" | "invalid_content_length"
  | "stt_too_many" | "stt_unavailable" | "stt_failed" | "stt_too_long" | "stt_too_large"
  | "not_found" | "conversation_not_found" | "snapshot_not_found" | "saved_plan_not_found" | "source_not_found"
  | "user_not_found" | "last_admin" | "duplicate_saved_plan" | "profile_conflict" | "cancelled"
  | "turn_already_sent"
  | "chat_busy" | "chat_capacity" | "model_switching" | "db_unavailable"
  | "llm_unreachable" | "llm_timeout"
  | "method_not_allowed" | "http_error" | "internal_error" | "generic";

/**
 * エラー応答から code を読む。新しいサーバは本文の `code`（と X-Error-Code）に載せる。code が無い古いサーバ向けに、
 * 今までの判定（ヘッダー・入れ子の detail.code・503 のモデル切り替え中の文面）へ落ちる。正規表現はここだけに置く。
 */
export function errorCodeOf(status: number, payload: unknown, message: string, header?: string | null): ErrorCode | undefined {
  const body = payload && typeof payload === "object" ? (payload as { code?: unknown; detail?: unknown }) : undefined;
  if (typeof body?.code === "string") return body.code as ErrorCode;
  if (status === 503 && /モデルを切り替え|switching.*model|model.*switch/i.test(message)) return "model_switching";
  if (header) return header as ErrorCode;
  const nested = body?.detail && typeof body.detail === "object" ? (body.detail as { code?: unknown }).code : undefined;
  if (typeof nested === "string") return nested as ErrorCode;
  return undefined;
}

/** バックエンドが返す {detail, code} エラーを保持する例外。UI はこれを捕捉して表示し、分岐は code で読む。 */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;
  /** 機械が読む名前。古いサーバ（本文に code が無い）でも、分かる範囲で補う。分からなければ undefined。 */
  readonly code: ErrorCode | undefined;
  constructor(status: number, detail: unknown, message: string, code?: ErrorCode) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.code = code ?? errorCodeOf(status, detail, message);
  }
}

/** message が辞書の文（利用者に見せてよい文）の例外。ブラウザの生のメッセージを持つ例外とは別にする。 */
export class DisplayError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "DisplayError";
  }
}

/**
 * 利用者に見せる文。ApiError（サーバの文か辞書の文）と DisplayError だけ message を使い、
 * それ以外（TypeError "network error"・SyntaxError など生の英語）は fallback にして、生の例外は console にだけ出す。
 */
export function displayText(e: unknown, fallback: string): string {
  if ((e instanceof ApiError || e instanceof DisplayError) && e.message) return e.message;
  console.error(e);
  return fallback;
}

export function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/**
 * エラー応答の本文から利用者に見せる 1 行を作る。code があれば画面の辞書の文（errorText。英語は常に辞書、
 * 日本語はサーバの文を優先）、辞書に無い code・code が無い応答は最後の手段としてサーバの detail。
 */
export function detailMessage(status: number, payload: unknown): string {
  const code = payload && typeof payload === "object" && typeof (payload as { code?: unknown }).code === "string"
    ? (payload as { code: string }).code : undefined;
  return errorText(code, serverDetail(status, payload));
}

function serverDetail(status: number, payload: unknown): string {
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = payload.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") return detail.message;
    // 422: FastAPI の {detail: [{loc,msg,...}]}
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { msg?: string };
      if (first?.msg) return first.msg;
    }
  }
  return t("err.http", { status });
}

/** 呼び出し元ごとの既存の通信・応答処理を指定する。省略時は health/model の扱い。 */
interface RequestOptions {
  credentials?: RequestCredentials;
  headers?: Record<string, string>;
  timeoutMs?: number;
  unauthorized?: () => never;
  networkMessage?: () => string;
  wrapNetworkError?: boolean;
  wrapBodyError?: boolean;
  skip204?: boolean;
  notFoundAsNull?: boolean;
  response?: "text" | "json" | "none";
  errorMessage?: (status: number, payload: unknown) => string;
}

export async function request<T>(method: string, path: string, body?: unknown, options: RequestOptions = {}): Promise<T> {
  const networkError = (cause: unknown): never => {
    throw new ApiError(0, cause, (options.networkMessage ?? (() => t("err.network")))());
  };
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      method,
      ...(options.credentials === undefined ? {} : { credentials: options.credentials }),
      headers: options.headers ?? (body === undefined ? undefined : { "content-type": "application/json" }),
      body: body === undefined ? undefined : JSON.stringify(body),
      ...(options.timeoutMs === undefined ? {} : { signal: AbortSignal.timeout(options.timeoutMs) }),
    });
  } catch (cause) {
    if (options.wrapNetworkError === false) throw cause;
    return networkError(cause);
  }
  if (resp.status === 401) options.unauthorized?.();
  if (resp.status === 404 && options.notFoundAsNull) return null as T;
  if (resp.status === 204 && options.skip204 !== false) return undefined as T;

  let payload: unknown;
  if (options.response !== "none") {
    try {
      if (options.response === "json") payload = await resp.json();
      else {
        const text = await resp.text();
        payload = text ? safeJson(text) : undefined;
      }
    } catch (cause) {
      if (!options.wrapBodyError) throw cause;
      return networkError(cause);
    }
  }
  if (!resp.ok) {
    throw new ApiError(resp.status, payload, (options.errorMessage ?? detailMessage)(resp.status, payload));
  }
  return payload as T;
}

/** GET /health（04編 §1）の応答。vLLM 不達・インデックス未構築なら 503（＝ApiError）。 */
export interface HealthResponse {
  status: "ok" | "degraded";
  index: { ready: boolean; chunks?: number; sections?: number; indexed?: boolean };
  llm: { reachable: boolean; model: string; model_available?: boolean };
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("GET", "/health");
}

export interface PublicModelState {
  active: "detailed" | "fast";
  switching: boolean;
  models: { id: "detailed" | "fast"; display_name: string; label_ja: string; label_en: string; description_ja: string; description_en: string }[];
}
export function getModel(): Promise<PublicModelState> {
  return request<PublicModelState>("GET", "/model");
}
