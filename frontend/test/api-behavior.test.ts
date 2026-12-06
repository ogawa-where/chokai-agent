// 共通化しても、クライアントごとの失敗の扱いを保つ。
import { afterEach, expect, it, vi } from "vitest";
import { ApiError, getHealth } from "../src/app/lib/api";
import { adminCall } from "../src/app/lib/admin";
import { AuthError, login, register, unavailableMessage } from "../src/app/lib/auth";
import { changeSidebarItem, listConversations } from "../src/app/lib/conversations";
import { listSaved } from "../src/app/lib/savedPlans";
import { t } from "../src/app/lib/i18n";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it.each([
  { name: "admin", call: () => adminCall("/users") },
  { name: "sidebar", call: () => changeSidebarItem("/conversations/1", "DELETE") },
])("$name の通信例外はそのまま返す", async ({ call }) => {
  const cause = new TypeError("offline");
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(cause));
  await expect(call()).rejects.toBe(cause);
});

it.each([
  { name: "health", call: getHealth, message: () => t("err.network") },
  { name: "conversations", call: listConversations, message: () => t("err.network") },
  { name: "auth", call: () => register("名前"), message: unavailableMessage },
  { name: "saved", call: listSaved, message: unavailableMessage },
])("$name の通信例外は既存の文言で包む", async ({ call, message }) => {
  const cause = new TypeError("offline");
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(cause));
  await expect(call()).rejects.toMatchObject({ name: "ApiError", status: 0, detail: cause, message: message() });
});

it.each([
  { name: "auth", call: () => register("名前"), wrapped: true },
  { name: "saved", call: listSaved, wrapped: true },
  { name: "conversations", call: listConversations, wrapped: false },
  { name: "health", call: getHealth, wrapped: false },
])("$name の本文読み取り失敗の扱いを保つ", async ({ call, wrapped }) => {
  const cause = new DOMException("timeout", "TimeoutError");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ status: 200, ok: true, text: () => Promise.reject(cause) }));
  if (wrapped) await expect(call()).rejects.toMatchObject({ name: "ApiError", status: 0, detail: cause, message: unavailableMessage() });
  else await expect(call()).rejects.toBe(cause);
});

it("admin は不正な JSON の例外もそのまま返す", async () => {
  const cause = new SyntaxError("invalid JSON");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ status: 500, ok: false, json: () => Promise.reject(cause) }));
  await expect(adminCall("/users")).rejects.toBe(cause);
});

it("sidebar は本文を読まず、HTTP の失敗を共通文言で返す", async () => {
  const text = vi.fn();
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ status: 500, ok: false, text }));
  await expect(changeSidebarItem("/conversations/1", "PATCH", { pinned: true }))
    .rejects.toMatchObject({ name: "ApiError", status: 500, detail: undefined, message: t("err.network") });
  expect(text).not.toHaveBeenCalled();
});

it("共通版と login の 401 は ApiError、認証が必要な呼び出しは AuthError", async () => {
  vi.stubGlobal("fetch", vi.fn().mockImplementation(() => Promise.resolve(new Response('{"detail":"no"}', { status: 401 }))));
  await expect(getHealth()).rejects.toBeInstanceOf(ApiError);
  await expect(login("名前")).rejects.toBeInstanceOf(ApiError);
  await expect(adminCall("/users")).rejects.toBeInstanceOf(AuthError);
});

it("会話の取得はタイムアウトを設定しない", async () => {
  const timeout = vi.spyOn(AbortSignal, "timeout");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("[]")));
  await listConversations();
  expect(timeout).not.toHaveBeenCalled();
});
