// 会話の読み出し（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §4）。
//
// 会話とプランはサーバが持つ（Cookie のセッションで本人の会話だけを読む）。
// 画面は起動時に GET /conversations/latest で最新の会話を読み、発話とプランを並べ直す。
// 応答の形は backend/app/schemas/conversations.py の ConversationDetail が正。
import { ApiError, API_BASE, detailMessage, safeJson } from "./api";
import { AuthError } from "./auth";
import { t } from "./i18n";
import type { PlanPayload } from "./plan";

export interface ConversationSummary {
  id: number;
  title: string;
  started_at: string;
  last_at: string;
}

export interface ConversationItem extends ConversationSummary {
  has_plan: boolean;
  pinned?: boolean;
}

export interface ConversationMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  created_at: string;
  /** user の「（プランを更新しました：…）」は {kind: "plan_note"}。assistant は done の内容など。 */
  meta: Record<string, unknown>;
}

export interface ConversationDetail {
  conversation: ConversationSummary;
  messages: ConversationMessage[];
  /** 最新のスナップショットのプラン（無ければ null）。 */
  plan: PlanPayload | null;
  snapshot_id: number | null;
}

/**
 * 401。lib/auth.ts の AuthError の別名（既存の呼び出し側のために名前を残す）。
 * ChatScreen は onAuthError で App へ返し、App がログイン画面へ戻す。入口のログイン判定は App の me()。
 */
export { AuthError as NotLoggedInError } from "./auth";

/** plan_note（/plan の操作でサーバが残した1行）か。 */
export function isPlanNote(m: ConversationMessage): boolean {
  return m.role === "user" && m.meta?.kind === "plan_note";
}

/** Cookie 付きで叩き、JSON を返す。404 は null（notFoundAsNull のとき）、401 は AuthError（= NotLoggedInError）。 */
async function call<T = ConversationDetail>(
  method: "GET" | "POST",
  path: string,
  notFoundAsNull: boolean,
): Promise<T | null> {
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, { method, credentials: "include" });
  } catch (cause) {
    throw new ApiError(
      0,
      cause,
      t("err.network"),
    );
  }
  if (resp.status === 401) throw new AuthError();
  if (resp.status === 404 && notFoundAsNull) return null;
  const text = await resp.text();
  const payload: unknown = text ? safeJson(text) : undefined;
  if (!resp.ok)
    throw new ApiError(resp.status, payload, detailMessage(resp.status, payload));
  return payload as T;
}

/** GET /conversations/latest。会話がまだ無ければ（404）null。 */
export function getLatestConversation(): Promise<ConversationDetail | null> {
  return call("GET", "/conversations/latest", true);
}

/** POST /conversations。新しい会話（題は「新しい相談」）。 */
export async function createConversation(): Promise<ConversationDetail> {
  return (await call("POST", "/conversations", false)) as ConversationDetail;
}

/** GET /conversations/{id}。他人の会話・無い id は 404 → ApiError。 */
export async function getConversation(id: number): Promise<ConversationDetail> {
  return (await call("GET", `/conversations/${id}`, false)) as ConversationDetail;
}

/** GET /conversations/{id}。他人の会話・無い id は 404 → null。 */
export function getConversationOrNull(id: number): Promise<ConversationDetail | null> {
  return call("GET", `/conversations/${id}`, true);
}

/** GET /conversations。発話のある会話を更新日時の新しい順に最大50件。 */
export async function listConversations(): Promise<ConversationItem[]> {
  return (await call<ConversationItem[]>("GET", "/conversations", false)) as ConversationItem[];
}

export async function changeSidebarItem(path: string, method: "PATCH" | "DELETE", body?: unknown): Promise<void> {
  const response = await fetch(`${API_BASE}${path}`, {
    method, credentials: "include", headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(10000),
  });
  if (response.status === 401) throw new AuthError();
  if (!response.ok) throw new ApiError(response.status, undefined, t("err.network"));
}


export interface Proposal {
  proposal_no: number;
  snapshot_id: number;
  seq: number;
  note: string;
  activities: { no: number; title: string }[];
  created_at: string;
  saved: boolean;
  payload: PlanPayload;
}

export async function getProposals(id: number): Promise<Proposal[]> {
  const rows = await call<Proposal[]>("GET", `/conversations/${id}/proposals`, false);
  return Array.isArray(rows) ? rows : [];
}
