// プランの登録とマイプラン（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §5.1）。
//
// 「このプランを登録」は会話の snapshot への参照を1行足す（POST /plans/saved）。同じ内容
// （日付・枠の体験 ID 列）が登録済みならサーバは 200 {id, duplicate: true} を返す。
// 一覧・1件・削除も Cookie のセッションで本人の分だけ。応答の形は
// backend/app/schemas/saved_plans.py が正。401 は AuthError（呼び出し側がログインへ戻す）。
import { ApiError, API_BASE, detailMessage, safeJson } from "./api";
import { AuthError, unavailableMessage } from "./auth";
import type { PlanPayload } from "./plan";

export interface SavedSummary {
  id: number;
  /** 「10月18日（日） 遊佐（吹浦・丸池様）」 */
  title: string;
  saved_at: string;
  date: string | null;
  area: { id: string; name: string } | null;
  /** 「午前 ◯◯」「昼 ◯◯」「午後 ◯◯」（最大3つ。同じ枠の2つは「、」でつなぐ）。 */
  slots_summary: string[];
}

export interface SavedDetail {
  id: number;
  title: string;
  saved_at: string;
  /** 登録の元の会話と snapshot（マイプランから POST /route を呼ぶため。§6.3）。古いサーバは返さない。 */
  conversation_id?: number;
  snapshot_id?: number;
  /** 登録時の snapshot の payload（再計算しない）。 */
  payload: PlanPayload;
}

export interface SaveResult {
  id: number;
  /** 同じ内容が登録済みだった（「登録済みです」）。 */
  duplicate: boolean;
}

/** マイプランの API の待ち時間の上限（auth.ts の AUTH_TIMEOUT_MS と同じ考え）。山道の弱い電波で
 * 「読み込み中…」や登録中のまま止まらないよう、超えたら通信断と同じ扱い（ApiError(0)）にする。 */
const SAVED_PLANS_TIMEOUT_MS = 10_000;

/** Cookie 付きで叩き、JSON を返す（204 は undefined）。401 は AuthError、ほかの失敗（タイムアウトを含む）は ApiError。 */
async function call<T>(method: "GET" | "POST" | "DELETE", path: string, body?: unknown): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      method,
      credentials: "include",
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(SAVED_PLANS_TIMEOUT_MS),
    });
  } catch (cause) {
    // 通信断・TimeoutError・AbortError はどれも status 0。
    throw new ApiError(0, cause, unavailableMessage());
  }
  if (resp.status === 401) throw new AuthError();
  if (resp.status === 204) return undefined as T;
  let text: string;
  try {
    text = await resp.text();
  } catch (cause) {
    // 本文の途中でタイムアウトした場合も同じ扱い。
    throw new ApiError(0, cause, unavailableMessage());
  }
  const payload: unknown = text ? safeJson(text) : undefined;
  if (!resp.ok)
    throw new ApiError(resp.status, payload, detailMessage(resp.status, payload));
  return payload as T;
}

/** POST /plans/saved。201 {id} → duplicate false、200 {id, duplicate: true} → true。 */
export async function savePlan(conversationId: number, snapshotId: number): Promise<SaveResult> {
  const r = await call<{ id: number; duplicate?: boolean | null }>("POST", "/plans/saved", {
    conversation_id: conversationId,
    snapshot_id: snapshotId,
  });
  return { id: r.id, duplicate: r.duplicate === true };
}

/** GET /plans/saved。登録の新しい順（サーバの並びのまま使う）。 */
export function listSaved(): Promise<SavedSummary[]> {
  return call<SavedSummary[]>("GET", "/plans/saved");
}

/** GET /plans/saved/{id}。他人の id・削除済みは 404（ApiError）。 */
export function getSaved(id: number): Promise<SavedDetail> {
  return call<SavedDetail>("GET", `/plans/saved/${id}`);
}

/** DELETE /plans/saved/{id}（204）。 */
export async function deleteSaved(id: number): Promise<void> {
  await call<unknown>("DELETE", `/plans/saved/${id}`);
}
