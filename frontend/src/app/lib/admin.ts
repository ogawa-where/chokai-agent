// 管理 API。セッションは HttpOnly Cookie のまま扱う。
import { request } from "./api";
import { AuthError } from "./auth";
import { getLang } from "./i18n";

export interface AdminUser {
  id: number;
  login_id: string;
  display_name: string;
  role: "admin" | "member";
  created_at: string;
  last_active_at: string | null;
  conversation_count: number;
}
export interface ModelStatus {
  active: "detailed" | "fast";
  switching: boolean;
  target: string | null;
  last_switched_at: string | null;
  last_error: string | null;
  switch_enabled: boolean;
  profiles: { key: "detailed" | "fast"; model: string; display_name: string }[];
  switcher: unknown;
}
export async function adminCall<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  return request<T>(method, `/admin${path}`, body ? body : undefined, {
    credentials: "include",
    timeoutMs: 15_000,
    headers: { "Accept-Language": getLang(), ...(body ? { "Content-Type": "application/json" } : {}) },
    unauthorized: () => {
      throw new AuthError();
    },
    wrapNetworkError: false,
    skip204: false,
    response: "json",
  });
}
