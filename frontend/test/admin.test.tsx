// 管理ログイン・一覧・モデル操作の検証。外部通信は差し替える。
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AdminScreen } from "../src/app/components/AdminScreen";
import { LoginScreen } from "../src/app/components/LoginScreen";
import { Sidebar } from "../src/app/components/Sidebar";
import { setCurrentLang } from "../src/app/lib/i18n";
import { sendChatStream } from "../src/app/lib/chat-stream";
const user = { login_id: "haruka", display_name: "はるか", role: "admin" as const, is_admin: true };
const users = [{ id: 1, ...user, created_at: "2026-10-01T00:00:00Z", last_active_at: null, conversation_count: 2 }, { id: 2, login_id: "member", display_name: "メンバー", role: "member", created_at: "2026-10-02T00:00:00Z", last_active_at: null, conversation_count: 0 }];
const model = { active: "detailed", switching: false, target: null, switch_enabled: true, last_switched_at: null, last_error: null, profiles: [{ key: "detailed", model: "model-detailed" }, { key: "fast", model: "model-fast" }], switcher: null };
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const props = () => ({ user, onBack: vi.fn(), onAuthError: vi.fn() });
beforeEach(() => {
  setCurrentLang("ja");
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", { configurable: true, value: function(this: HTMLDialogElement) { this.setAttribute("open", ""); } });
  Object.defineProperty(HTMLDialogElement.prototype, "close", { configurable: true, value: function(this: HTMLDialogElement) { this.removeAttribute("open"); } });
});
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); });
function mockAdmin(overrides = {}) {
  const mock = vi.fn().mockImplementation((url: string) => Promise.resolve(json(200, url === "/admin/users" ? { users, me: 1 } : { ...model, ...overrides })));
  vi.stubGlobal("fetch", mock); return mock;
}
it("同じ画面でパスワードを求め、正しい本文を送り、呼び名を変えると欄を隠す", async () => {
  const mock = vi.fn().mockResolvedValueOnce(json(401, { detail: { code: "password_required", message: "パスワードを入力してください。" } })).mockResolvedValueOnce(json(401, { detail: { code: "password_wrong", message: "パスワードが違います。" } })).mockResolvedValueOnce(json(200, { ...user, lang: "ja" }));
  vi.stubGlobal("fetch", mock);
  const logged = vi.fn(); render(<LoginScreen onLoggedIn={logged} onRegister={vi.fn()} />);
  fireEvent.change(screen.getByLabelText(/呼び名/), { target: { value: "haruka" } });
  fireEvent.click(screen.getByRole("button", { name: "ログイン" }));
  const password = await screen.findByLabelText("パスワード");
  expect(password).toHaveAttribute("type", "password"); expect(password).toHaveAttribute("autocomplete", "current-password");
  fireEvent.change(password, { target: { value: "wrong" } }); fireEvent.click(screen.getByRole("button", { name: "ログイン" }));
  await screen.findByText("パスワードが違います。");
  fireEvent.change(password, { target: { value: "secret" } }); fireEvent.click(screen.getByRole("button", { name: "ログイン" }));
  await waitFor(() => expect(logged).toHaveBeenCalled());
  expect(JSON.parse(mock.mock.calls[2][1].body)).toEqual({ name: "haruka", password: "secret" });
  fireEvent.change(screen.getByLabelText(/呼び名/), { target: { value: "member" } }); expect(screen.queryByLabelText("パスワード")).not.toBeInTheDocument();
});
it("429 の文を表示する", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(429, { detail: { code: "too_many_attempts", message: "試行が多すぎます。" } })));
  render(<LoginScreen onLoggedIn={vi.fn()} onRegister={vi.fn()} />);
  fireEvent.change(screen.getByLabelText(/呼び名/), { target: { value: "haruka" } }); fireEvent.click(screen.getByRole("button", { name: "ログイン" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("試行が多すぎます。");
});
it("最後の管理者を無効化し、確認後だけ役割を送信する", async () => {
  const mock = mockAdmin(); render(<AdminScreen {...props()} />); await screen.findByText("はるか");
  expect(screen.getByRole("button", { name: "Member にする" })).toBeDisabled();
  expect(screen.getByText("最後の管理者のため変更できません")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Admin にする" }));
  const dialog = await screen.findByRole("dialog"); expect(dialog).toHaveTextContent("「メンバー」さんを Admin にします。");
  expect(mock.mock.calls.filter(([, init]) => init?.method === "PUT")).toHaveLength(0);
  fireEvent.click(within(dialog).getByRole("button", { name: "変更する" }));
  await waitFor(() => expect(mock).toHaveBeenCalledWith("/admin/users/2/role", expect.objectContaining({ method: "PUT", body: JSON.stringify({ role: "admin" }) })));
});
it("モデル確認後に切り替え中の文と無効なボタンを出す", async () => {
  const mock = mockAdmin(); render(<AdminScreen {...props()} />); await screen.findByText("model-fast");
  fireEvent.click(screen.getAllByRole("button", { name: "このモデルに切り替える" })[1]);
  const dialog = await screen.findByRole("dialog"); expect(dialog).toHaveTextContent("全員の会話が止まります");
  mock.mockImplementation(() => Promise.resolve(json(200, { ...model, switching: true, target: "fast" })));
  fireEvent.click(within(dialog).getByRole("button", { name: "変更する" }));
  expect(await screen.findByRole("status")).toHaveTextContent("切り替え中…約40秒");
  expect(screen.getAllByRole("button", { name: "このモデルに切り替える" }).every(b => (b as HTMLButtonElement).disabled)).toBe(true);
  expect(mock).toHaveBeenCalledWith("/admin/model", expect.objectContaining({ method: "POST", body: JSON.stringify({ target: "fast" }) }));
});
it("3秒ごとに切り替え状態を見て完了後は止める", async () => {
  vi.useFakeTimers(); const mock = mockAdmin({ switching: true });
  await act(async () => { render(<AdminScreen {...props()} />); });
  expect(screen.getByRole("status")).toBeInTheDocument();
  mock.mockImplementation(() => Promise.resolve(json(200, { ...model, active: "fast" })));
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); }); expect(screen.queryByRole("status")).not.toBeInTheDocument();
  const count = mock.mock.calls.length; await act(async () => { await vi.advanceTimersByTimeAsync(6000); }); expect(mock).toHaveBeenCalledTimes(count);
});
it("無効設定と切り替え失敗を表示する", async () => {
  mockAdmin({ switch_enabled: false, last_error: "失敗しました" }); render(<AdminScreen {...props()} />);
  await screen.findByText("モデル切り替えが設定されていないため使えません"); expect(screen.getByRole("alert")).toHaveTextContent("失敗しました");
  expect(screen.getAllByRole("button", { name: "このモデルに切り替える" }).every(b => (b as HTMLButtonElement).disabled)).toBe(true);
});
it("一般セッションでは管理APIを呼ばず戻るリンクを出す", () => {
  const mock = mockAdmin(); render(<AdminScreen {...props()} user={{ ...user, is_admin: false }} />);
  expect(screen.getByRole("alert")).toHaveTextContent("管理者のみ使えます"); expect(screen.getByRole("link", { name: "戻る" })).toHaveAttribute("href", "/"); expect(mock).not.toHaveBeenCalled();
});
it("管理リンクは管理セッションに限る", async () => {
  const p = { currentId: null, busy: false, refreshKey: 0, onNew: vi.fn(), onOpenConversation: vi.fn(), onOpenSaved: vi.fn(), listConversations: async () => [], listSaved: async () => [] };
  const view = render(<Sidebar {...p} />); expect(screen.queryByRole("link", { name: "管理" })).not.toBeInTheDocument();
  view.rerender(<Sidebar {...p} isAdmin />); expect(screen.getByRole("link", { name: "管理" })).toHaveAttribute("href", "/admin"); await screen.findByText("まだ相談はありません");
});
it("501人を50行ずつ表示して絞り込む", async () => {
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => Promise.resolve(json(200, url === "/admin/users" ? { users: Array.from({ length: 501 }, (_, i) => ({ ...users[1], id: i + 10, display_name: `利用者${i}` })), me: 1 } : model))));
  render(<AdminScreen {...props()} />); await screen.findByText("利用者0"); expect(screen.getAllByRole("row")).toHaveLength(51);
  fireEvent.click(screen.getByRole("button", { name: "もっと見る" })); expect(screen.getAllByRole("row")).toHaveLength(101);
  fireEvent.change(screen.getByLabelText("呼び名で絞り込み"), { target: { value: "利用者500" } }); expect(screen.getAllByRole("row")).toHaveLength(2);
});
it("chat の503は切り替えの文を保つ", async () => {
  const message = "いまモデルを切り替えています。少し待ってからもう一度送ってください。";
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(503, { detail: message })));
  await expect(sendChatStream("こんにちは", null, {})).rejects.toThrow(message);
});
it("役割変更の409はサーバの文を表示する", async () => {
  const mock = mockAdmin(); render(<AdminScreen {...props()} />); await screen.findByText("メンバー");
  fireEvent.click(screen.getByRole("button", { name: "Admin にする" }));
  const dialog = await screen.findByRole("dialog");
  mock.mockImplementation((url: string, init?: RequestInit) => Promise.resolve(init?.method === "PUT" ? json(409, { detail: "管理者が1人もいなくなるため変更できません" }) : json(200, url === "/admin/users" ? { users, me: 1 } : model)));
  fireEvent.click(within(dialog).getByRole("button", { name: "変更する" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("管理者が1人もいなくなるため変更できません");
});
