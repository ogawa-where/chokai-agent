// 登録・ログインの API クライアント（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1）。
//
// パスワードは無く、ログイン ID（英大文字＋数字の8文字）だけでログインする。セッションは
// サーバが HttpOnly Cookie に入れるので、ここでは全 fetch に credentials: "include" を付ける
// だけで、トークンには触らない。応答の形は backend/app/schemas の auth が正。
import { ApiError, API_BASE, detailMessage, safeJson } from "./api";
import { t, type Lang } from "./i18n";
import type { InterestTag } from "./plan";

/** 401（未ログイン・セッション切れ）。conversations.ts の NotLoggedInError はこれの別名。 */
export class AuthError extends Error {
  constructor(message = t("err.login_required")) {
    super(message);
    this.name = "AuthError";
  }
}

export interface User {
  login_id: string;
  display_name: string;
}

export interface Me extends User {
  lang: string;
}

/** 5xx・通信断のときに画面へ出す1行（DB が落ちていると /auth/* は 5xx を返す）。今の言語で作る。 */
export const unavailableMessage = (): string => t("err.unavailable");

/**
 * 打ち込まれたログイン ID を整える（クライアント側だけ。サーバは完全一致で照合する）。
 * NFKC（全角英数字・全角空白を半角へ）→ 前後の空白を除く → 途中の空白も除く → 大文字。
 */
export function normalizeLoginId(s: string): string {
  return s.normalize("NFKC").trim().replace(/\s+/g, "").toUpperCase();
}

/** 認証 API の待ち時間の上限。つながるのに応答しない Wi-Fi（キャプティブポータル等）で
 * 「読み込み中…」のまま止まらないよう、超えたら通信断と同じ扱い（ApiError(0)）にする。 */
const AUTH_TIMEOUT_MS = 10_000;

/** Cookie 付きで叩き、JSON を返す。401 は AuthError、ほかの失敗（タイムアウトを含む）は ApiError。 */
async function call<T>(
  method: "GET" | "POST" | "PUT",
  path: string,
  body?: unknown,
): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      method,
      credentials: "include",
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(AUTH_TIMEOUT_MS),
    });
  } catch (cause) {
    // 通信断・TimeoutError・AbortError はどれも status 0。
    throw new ApiError(0, cause, unavailableMessage());
  }
  if (resp.status === 401) throw new AuthError();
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

/** POST /auth/register。ログイン ID が発行され、そのままログイン状態になる（Cookie）。 */
export function register(displayName: string): Promise<User> {
  return call<User>("POST", "/auth/register", { display_name: displayName });
}

/** POST /auth/login。ID は normalizeLoginId を通してから送る。無い ID は 404（ApiError）。 */
export function login(loginId: string): Promise<Me> {
  return call<Me>("POST", "/auth/login", { login_id: normalizeLoginId(loginId) });
}

/** POST /auth/logout。サーバ側のセッションを無効にし、Cookie を消す。 */
export async function logout(): Promise<void> {
  await call<unknown>("POST", "/auth/logout");
}

/**
 * PUT /auth/interests（spec §3.2）。登録時の関心（チップ）を送る。204 で本文なし。
 * サーバは呼ぶたびにチップの観測を1回ずつ足す（上書きではない）ので、呼ぶのは送信1回につき1回。
 */
export async function setInterests(tags: InterestTag[]): Promise<void> {
  await call<unknown>("PUT", "/auth/interests", { tags });
}

/** PUT /auth/lang（計画6 Task 5）。以後に組むプランと説明文の言語。204 で本文なし。 */
export async function setLangApi(lang: Lang): Promise<void> {
  await call<unknown>("PUT", "/auth/lang", { lang });
}

/** GET /auth/me。ログインしていなければ（401）null。 */
export async function me(): Promise<Me | null> {
  try {
    return await call<Me>("GET", "/auth/me");
  } catch (e) {
    if (e instanceof AuthError) return null;
    throw e;
  }
}

/** 登録・ログインの失敗を画面の1行にする。5xx と通信断は共通の文、それ以外はサーバの detail。 */
export function authErrorMessage(e: unknown): string {
  if (e instanceof ApiError && (e.status === 0 || e.status >= 500))
    return unavailableMessage();
  if (e instanceof Error) return e.message;
  return unavailableMessage();
}
