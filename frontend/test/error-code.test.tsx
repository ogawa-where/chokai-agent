// エラーの分岐は code を優先し、code が無い古い API では今までの判定（ヘッダー・入れ子の detail・文面）に落ちる。
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, errorCodeOf } from "../src/app/lib/api";
import { sendChatStream } from "../src/app/lib/chat-stream";
import { LoginScreen } from "../src/app/components/LoginScreen";
import { RegisterScreen } from "../src/app/components/RegisterScreen";

afterEach(() => vi.unstubAllGlobals());

function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });
}

describe("errorCodeOf", () => {
  it("新しい API は本文の code を読む（detail の形に依らない）", () => {
    expect(
      errorCodeOf(401, { detail: { code: "password_required", message: "x" }, code: "password_required" }, "x"),
    ).toBe("password_required");
    expect(
      errorCodeOf(
        503,
        { detail: "いまモデルを切り替えています。", code: "model_switching" },
        "いまモデルを切り替えています。",
      ),
    ).toBe("model_switching");
    expect(errorCodeOf(422, { detail: [{ msg: "bad" }], code: "validation_error" }, "bad")).toBe("validation_error");
  });
  it("本文の code が新しい API では X-Error-Code より優先される", () => {
    expect(errorCodeOf(409, { detail: "chat_busy", code: "chat_busy" }, "chat_busy", "other")).toBe("chat_busy");
  });
  it("古い API は、入れ子の detail.code・ヘッダー・モデル切り替え中の文面から補う", () => {
    expect(errorCodeOf(401, { detail: { code: "password_required", message: "x" } }, "x")).toBe("password_required");
    expect(errorCodeOf(409, { detail: { code: "cancelled" } }, "")).toBe("cancelled");
    expect(errorCodeOf(404, { detail: "会話が見つかりません" }, "会話が見つかりません", "conversation_not_found")).toBe(
      "conversation_not_found",
    );
    expect(errorCodeOf(503, { detail: "いまモデルを切り替えています。" }, "いまモデルを切り替えています。")).toBe(
      "model_switching",
    );
    expect(errorCodeOf(503, { detail: "The model is being switched." }, "The model is being switched.")).toBe(
      "model_switching",
    );
  });
  it("分からないものは undefined（通常のエラー）", () => {
    expect(errorCodeOf(500, { detail: "oops" }, "oops")).toBeUndefined();
    expect(errorCodeOf(503, { detail: "保存先に接続できません。" }, "保存先に接続できません。")).toBeUndefined();
    expect(errorCodeOf(0, new TypeError("offline"), "offline")).toBeUndefined();
  });
  it("ApiError は code を持つ（明示すればそれを優先）", () => {
    expect(new ApiError(401, { code: "password_wrong", detail: {} }, "m").code).toBe("password_wrong");
    expect(new ApiError(500, undefined, "m", "internal_error").code).toBe("internal_error");
  });
});

describe("SSE を開く前のエラー（/chat）", () => {
  it.each([
    ["新しい API（code あり）", { detail: "会話が見つかりません", code: "conversation_not_found" }],
    ["古い API（ヘッダーだけ）", { detail: "会話が見つかりません" }],
  ])("%s でも code が conversation_not_found になり、文面は同じ", async (_name, body) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(404, body, { "X-Error-Code": "conversation_not_found" })));
    await expect(sendChatStream("hello", 1)).rejects.toMatchObject({
      status: 404,
      code: "conversation_not_found",
      message: "会話が見つかりません",
    });
  });
  it("新しい API の 503（モデル切り替え中）は code で分かる。古い API は文面で分かる", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(json(503, { detail: "いまモデルを切り替えています。", code: "model_switching" })),
    );
    await expect(sendChatStream("hello", 1)).rejects.toMatchObject({ code: "model_switching" });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(503, { detail: "いまモデルを切り替えています。" })));
    await expect(sendChatStream("hello", 1)).rejects.toMatchObject({ code: "model_switching" });
  });
});

describe("ログイン画面のパスワード欄", () => {
  it.each([
    [
      "新しい API",
      { detail: { code: "password_required", message: "パスワードを入力してください。" }, code: "password_required" },
    ],
    ["古い API", { detail: { code: "password_required", message: "パスワードを入力してください。" } }],
  ])("%s の 401 password_required で欄を出す", async (_name, body) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, body)));
    render(<LoginScreen onLoggedIn={() => {}} onRegister={() => {}} />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "admin" } });
    fireEvent.submit(screen.getByRole("textbox").closest("form")!);
    await waitFor(() => expect(document.querySelector('input[type="password"]')).not.toBeNull());
  });
});

describe("登録画面のパスワード欄", () => {
  it("401 password_required で欄を出し、入れた合言葉を password として送り直す", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        json(401, { detail: { code: "password_required", message: "x" }, code: "password_required" }),
      )
      .mockResolvedValueOnce(json(201, { login_id: "admin", display_name: "admin", role: "admin" }));
    vi.stubGlobal("fetch", fetchMock);
    const onRegistered = vi.fn();
    render(<RegisterScreen onRegistered={onRegistered} onLogin={() => {}} />);
    const form = screen.getByRole("textbox").closest("form")!;
    expect(document.querySelector('input[type="password"]')).toBeNull();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "admin" } });
    fireEvent.submit(form);
    await waitFor(() => expect(document.querySelector('input[type="password"]')).not.toBeNull());
    fireEvent.change(document.querySelector('input[type="password"]')!, { target: { value: "secret" } });
    fireEvent.submit(form);
    await waitFor(() => expect(onRegistered).toHaveBeenCalled());
    expect(JSON.parse(String(fetchMock.mock.calls[0]![1].body))).toEqual({ display_name: "admin" });
    expect(JSON.parse(String(fetchMock.mock.calls[1]![1].body))).toEqual({ display_name: "admin", password: "secret" });
  });
});
