// バックエンド呼び出しの共通土台（oc2026 frontend/src/app/lib/api.ts から縮小移植）。
// Stage 1 のエンドポイントは POST /chat（SSE。chat-stream.ts が担当）と GET /health の
// 2つだけなので、ここには例外型と非ストリーミングの薄い request ラッパだけを置く。
//
// dev は Vite の proxy 経由で同一オリジン（VITE_API_BASE 未設定＝空文字）。
// 別オリジンのバックエンドを叩くときだけ VITE_API_BASE を設定する。
import { t } from "./i18n";

export const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

/** バックエンドが返す {detail} エラーを保持する例外。UI はこれを捕捉して表示する。 */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;
  constructor(status: number, detail: unknown, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

export function detailMessage(status: number, payload: unknown): string {
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = (payload as { detail: unknown }).detail;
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

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      method,
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (cause) {
    // ネットワーク到達不能（サーバ停止・CORS 等）。モックへは決してフォールバックしない。
    throw new ApiError(
      0,
      cause,
      t("err.network"),
    );
  }
  if (resp.status === 204) return undefined as T;

  const text = await resp.text();
  const payload: unknown = text ? safeJson(text) : undefined;
  if (!resp.ok) {
    throw new ApiError(resp.status, payload, detailMessage(resp.status, payload));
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
