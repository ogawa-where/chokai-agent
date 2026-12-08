// 会話の読み出し（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §4）。
//
// 会話とプランはサーバが持つ（Cookie のセッションで本人の会話だけを読む）。
// 画面は起動時に GET /conversations/latest で最新の会話を読み、発話とプランを並べ直す。
// 応答の形は backend/app/schemas/conversations.py の ConversationDetail が正。
import { request } from "./api";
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
  /** その利用者の生成が進行中か（古い backend では無い）。 */
  generating?: boolean;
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
  return request<T | null>(method, path, undefined, {
    credentials: "include",
    unauthorized: () => { throw new AuthError(); },
    notFoundAsNull,
    skip204: false,
  });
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

/** POST /conversations/{id}/cancel。会話の最後の「返事のない自分の発話」を取り消す（消せたら true）。 */
export async function cancelUnansweredMessage(conversationId: number, messageId: number): Promise<boolean> {
  const out = await request<{ deleted: boolean }>("POST", `/conversations/${conversationId}/cancel`, { message_id: messageId }, {
    credentials: "include",
    unauthorized: () => { throw new AuthError(); },
  });
  return out.deleted;
}

/** GET /conversations。発話のある会話を、ピン留め・更新日時の新しい順に最大200件（ページ送りは無い）。 */
export async function listConversations(): Promise<ConversationItem[]> {
  return (await call<ConversationItem[]>("GET", "/conversations", false)) as ConversationItem[];
}

export async function changeSidebarItem(path: string, method: "PATCH" | "DELETE", body?: unknown): Promise<void> {
  await request<void>(method, path, body, {
    credentials: "include",
    headers: { "content-type": "application/json" },
    timeoutMs: 10000,
    unauthorized: () => { throw new AuthError(); },
    wrapNetworkError: false,
    skip204: false,
    response: "none",
    errorMessage: () => t("err.network"),
  });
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
