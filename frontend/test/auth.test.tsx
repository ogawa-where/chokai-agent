import { getChatSend } from "./helpers/chat";
// 認証クライアントと登録・ログイン画面のテスト（spec docs/design/field-experiment-design.md §3.1）。
// fetch は chat-stream.test.ts と同じく vi.stubGlobal で差し替え、呼んだ回数・送った中身・
// 画面に出た文言を確かめる。
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../src/app/App";
import { LoginScreen } from "../src/app/components/LoginScreen";
import { RegisterScreen } from "../src/app/components/RegisterScreen";
import {
  ApiError,
} from "../src/app/lib/api";
import {
  AuthError,
  login,
  me,
  register,
  setInterests,
} from "../src/app/lib/auth";
import { sendChatStream } from "../src/app/lib/chat-stream";
import { NotLoggedInError } from "../src/app/lib/conversations";
import { postPlan } from "../src/app/lib/plan";

function json(status: number, body?: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

beforeEach(() => window.history.replaceState(null, "", "/"));
afterEach(() => vi.unstubAllGlobals());

describe("auth client", () => {
  it("register は display_name を POST し、Cookie を付ける", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(json(200, { login_id: "K7M2P9QX", display_name: "はるか" }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(register("はるか")).resolves.toEqual({
      login_id: "K7M2P9QX",
      display_name: "はるか",
    });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/auth/register");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(JSON.parse(init.body)).toEqual({ display_name: "はるか" });
  });

  it("login は呼び名を変換せず送る", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        json(200, { login_id: "K7M2P9QX", display_name: "はるか", lang: "ja" }),
      );
    vi.stubGlobal("fetch", fetchMock);
    await login("　Ｔａｒｏ  山田 ");
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/auth/login");
    expect(init.credentials).toBe("include");
    expect(JSON.parse(init.body)).toEqual({ name: "　Ｔａｒｏ  山田 " });
  });

  it("me は 401 で null", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(401, { detail: "not logged in" }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(me()).resolves.toBeNull();
    expect(fetchMock.mock.calls[0]![0]).toBe("/auth/me");
    expect(fetchMock.mock.calls[0]![1].credentials).toBe("include");
  });

  it("setInterests は tags を PUT し、204 で解決する", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(setInterests(["water", "onsen"])).resolves.toBeUndefined();
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/auth/interests");
    expect(init.method).toBe("PUT");
    expect(init.credentials).toBe("include");
    expect(JSON.parse(init.body)).toEqual({ tags: ["water", "onsen"] });
  });

  it("setInterests は 401 で AuthError、5xx で ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    await expect(setInterests(["food"])).rejects.toBeInstanceOf(AuthError);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(503, { detail: "db" })));
    await expect(setInterests(["food"])).rejects.toBeInstanceOf(ApiError);
  });

  it("NotLoggedInError は AuthError と同じもの", () => {
    expect(NotLoggedInError).toBe(AuthError);
  });
});

describe("RegisterScreen", () => {
  it("送信中はボタンが無効で、2回押しても fetch は1回", async () => {
    let resolve!: (r: Response) => void;
    const fetchMock = vi.fn().mockReturnValue(
      new Promise<Response>((r) => {
        resolve = r;
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const onRegistered = vi.fn();
    render(<RegisterScreen onRegistered={onRegistered} onLogin={() => {}} />);
    expect(screen.getByText("会話とプランは研究のために保存します")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("呼び名（次回のログインに使います）"), {
      target: { value: "  はるか " },
    });
    const button = screen.getByRole("button", { name: "登録する" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(button).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent("登録中…");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(JSON.parse(fetchMock.mock.calls[0]![1].body)).toEqual({
      display_name: "はるか",
    });

    await act(async () => {
      resolve(json(200, { login_id: "K7M2P9QX", display_name: "はるか" }));
    });
    await waitFor(() =>
      expect(onRegistered).toHaveBeenCalledWith({
        login_id: "K7M2P9QX",
        display_name: "はるか",
      }),
    );
  });

  it("空白だけ・41文字以上は送れない", () => {
    vi.stubGlobal("fetch", vi.fn());
    render(<RegisterScreen onRegistered={() => {}} onLogin={() => {}} />);
    const input = screen.getByLabelText("呼び名（次回のログインに使います）");
    const button = screen.getByRole("button", { name: "登録する" });
    expect(button).toBeDisabled();
    fireEvent.change(input, { target: { value: "   " } });
    expect(button).toBeDisabled();
    fireEvent.change(input, { target: { value: "あ".repeat(41) } });
    expect(button).toBeDisabled();
    fireEvent.change(input, { target: { value: "あ".repeat(40) } });
    expect(button).toBeEnabled();
  });

  it("5xx は接続できない旨を出す", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(500, { detail: "boom" })));
    render(<RegisterScreen onRegistered={() => {}} onLogin={() => {}} />);
    fireEvent.change(screen.getByLabelText("呼び名（次回のログインに使います）"), {
      target: { value: "はるか" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登録する" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "保存先に接続できません。しばらくしてからもう一度",
    );
  });
});

it("登録の409を既存のエラー行に表示する", async () => {
  const detail = "その名前はもう使われています。ほかの名前にしてください";
  vi.stubGlobal("fetch", vi.fn(async () => json(409, { detail })));
  const onRegistered = vi.fn();
  render(<RegisterScreen onRegistered={onRegistered} onLogin={() => {}} />);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Taro" } });
  expect(screen.getByRole("textbox")).toHaveAttribute("autoComplete", "nickname");
  expect(screen.getByText("ほかの人と重ならない名前にします。アンケートにもこの名前を書きます")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "登録する" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(detail);
  expect(onRegistered).not.toHaveBeenCalled();
});

describe("LoginScreen", () => {
  it("404 で「その名前は見つかりませんでした」", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(json(404, { detail: "unknown login_id" }));
    vi.stubGlobal("fetch", fetchMock);
    const onLoggedIn = vi.fn();
    render(<LoginScreen onLoggedIn={onLoggedIn} onRegister={() => {}} />);
    fireEvent.change(screen.getByLabelText("登録した呼び名"), {
      target: { value: "zzzz zzzz" },
    });
    fireEvent.click(screen.getByRole("button", { name: "ログイン" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "その名前は見つかりませんでした",
    );
    expect(JSON.parse(fetchMock.mock.calls[0]![1].body)).toEqual({ name: "zzzz zzzz" });
    expect(onLoggedIn).not.toHaveBeenCalled();
  });

  it("5xx は接続できない旨を出す", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(503, { detail: "db down" })));
    render(<LoginScreen onLoggedIn={() => {}} onRegister={() => {}} />);
    fireEvent.change(screen.getByLabelText("登録した呼び名"), {
      target: { value: "K7M2P9QX" },
    });
    fireEvent.click(screen.getByRole("button", { name: "ログイン" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "保存先に接続できません。しばらくしてからもう一度",
    );
  });

  it("「はじめての方は登録」で登録へ", () => {
    vi.stubGlobal("fetch", vi.fn());
    const onRegister = vi.fn();
    render(<LoginScreen onLoggedIn={() => {}} onRegister={onRegister} />);
    fireEvent.click(screen.getByRole("link", { name: "はじめての方は登録" }));
    expect(onRegister).toHaveBeenCalledTimes(1);
  });
});

describe("App の入口", () => {
  it("セッションが無ければトップ画面（/）", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    render(<App />);
    expect(await screen.findByTestId("top-screen")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
    expect(screen.queryByTestId("chat-layout")).not.toBeInTheDocument();
  });

  it("/register なら未ログインでも登録画面のまま", async () => {
    window.history.replaceState(null, "", "/register");
    const fetchMock = vi.fn().mockResolvedValue(json(401, { detail: "no" }));
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(await screen.findByLabelText("呼び名（次回のログインに使います）")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/register");
  });

  it("セッションがあればチャット画面", async () => {
    const fetchMock = vi.fn((url: string) =>
      Promise.resolve(
        url === "/auth/me"
          ? json(200, { login_id: "K7M2P9QX", display_name: "はるか", lang: "ja" })
          : json(404, { detail: "no conversation" }),
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    expect(await screen.findByTestId("chat-layout")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
    expect(screen.queryByLabelText("登録した呼び名")).not.toBeInTheDocument();
  });

  it("ログイン後はチャットへ進む", async () => {
    window.history.replaceState(null, "", "/login");
    const fetchMock = vi.fn((url: string) =>
      Promise.resolve(
        url === "/auth/me"
          ? json(401, { detail: "no" })
          : url === "/auth/login"
            ? json(200, { login_id: "K7M2P9QX", display_name: "はるか", lang: "ja" })
            : json(404, { detail: "no conversation" }),
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    fireEvent.change(await screen.findByLabelText("登録した呼び名"), {
      target: { value: "k7m2p9qx" },
    });
    fireEvent.click(screen.getByRole("button", { name: "ログイン" }));
    expect(await screen.findByTestId("chat-layout")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
  });
});

describe("登録画面の注記", () => {
  it("会話とプランを研究のために保存する旨がある", () => {
    render(<RegisterScreen onRegistered={() => {}} onLogin={() => {}} />);
    expect(screen.getByText("会話とプランは研究のために保存します")).toBeInTheDocument();
  });
});

describe("登録から関心の選択へ", () => {
  it("登録に成功すると ID 表示なしで /onboarding へ進む", async () => {
    window.history.replaceState(null, "", "/register");
    const fetchMock = vi.fn((url: string) =>
      Promise.resolve(
        url === "/auth/register"
          ? json(200, { login_id: "K7M2P9QX", display_name: "はるか" })
          : json(401, { detail: "no" }),
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    fireEvent.change(await screen.findByLabelText("呼び名（次回のログインに使います）"), {
      target: { value: "はるか" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登録する" }));
    expect(await screen.findByRole("heading", { name: "どんなことに関心がありますか？（いくつでも）" })).toBeInTheDocument();
    expect(screen.queryByText("K7M2P9QX")).not.toBeInTheDocument();
    expect(window.location.pathname).toBe("/onboarding");
  });
  // act の外で応答が返るときの順序（/login・/ を経由しない）は test/app-routing.test.tsx。
});

describe("401 は AuthError（計画2 Task 4）", () => {
  it("sendChatStream は 401 で AuthError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    await expect(sendChatStream("こんにちは", null)).rejects.toBeInstanceOf(AuthError);
  });

  it("postPlan は 401 で AuthError、ほかの失敗は ApiError のまま", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    await expect(postPlan(5, null)).rejects.toBeInstanceOf(AuthError);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(500, { detail: "boom" })));
    const e = await postPlan(5, null).catch((x: unknown) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect(e).not.toBeInstanceOf(AuthError);
  });
});

describe("App: チャットのログイン連携とログアウト（計画2 Task 4）", () => {
  const ME = { login_id: "K7M2P9QX", display_name: "はるか", lang: "ja" };

  it("/chat が 401 なら /login へ戻し「もう一度ログインしてください」を出す（Review Focus 4）", async () => {
    const fetchMock = vi.fn((url: string) =>
      Promise.resolve(
        url === "/auth/me"
          ? json(200, ME)
          : url === "/chat"
            ? json(401, { detail: "no" })
            : json(404, { detail: "no conversation" }),
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    const input = await screen.findByTestId("chat-input");
    await waitFor(() => expect(input).toBeEnabled());
    fireEvent.change(input, { target: { value: "こんにちは" } });
    fireEvent.click(getChatSend());

    expect(await screen.findByLabelText("登録した呼び名")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
    expect(screen.getByText("もう一度ログインしてください")).toBeInTheDocument();
    expect(screen.queryByTestId("chat-layout")).not.toBeInTheDocument();

    // 一度だけ：別の画面へ移ると消え、戻っても出ない。
    fireEvent.click(screen.getByRole("link", { name: "はじめての方は登録" }));
    expect(window.location.pathname).toBe("/register");
    act(() => {
      window.history.pushState(null, "", "/login");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(await screen.findByLabelText("登録した呼び名")).toBeInTheDocument();
    expect(screen.queryByText("もう一度ログインしてください")).not.toBeInTheDocument();
  });

  it("起動時の会話の読み込みが 401 でも /login へ戻す", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(url === "/auth/me" ? json(200, ME) : json(401, { detail: "no" })),
      ),
    );
    render(<App />);
    expect(await screen.findByLabelText("登録した呼び名")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
    expect(screen.getByText("もう一度ログインしてください")).toBeInTheDocument();
  });

  it("右上に呼び名、「ログアウト」で POST /auth/logout → /login（注記は出さない）", async () => {
    const fetchMock = vi.fn((url: string, _init?: RequestInit) =>
      Promise.resolve(
        url === "/auth/me"
          ? json(200, ME)
          : url === "/auth/logout"
            ? new Response(null, { status: 204 })
            : json(404, { detail: "no conversation" }),
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    // 名前・ID・「ログアウト」は ID のボタンのメニューの中（計画3 Task 3）。
    fireEvent.click(await screen.findByTestId("chat-user-menu"));
    const userBox = await screen.findByTestId("chat-user");
    expect(userBox).toHaveTextContent("はるか");
    expect(userBox).not.toHaveTextContent("K7M2P9QX");

    fireEvent.click(screen.getByRole("button", { name: "ログアウト" }));
    expect(await screen.findByLabelText("登録した呼び名")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
    const call = fetchMock.mock.calls.find(([u]) => u === "/auth/logout");
    expect(call?.[1]?.method).toBe("POST");
    expect(call?.[1]?.credentials).toBe("include");
    expect(screen.queryByText("もう一度ログインしてください")).not.toBeInTheDocument();
  });

  it("ログアウトの通信が失敗したら /login へ進まず、ログインしたまま知らせる", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        url === "/auth/logout"
          ? Promise.reject(new TypeError("Failed to fetch"))
          : Promise.resolve(url === "/auth/me" ? json(200, ME) : json(404, { detail: "no" })),
      ),
    );
    render(<App />);
    fireEvent.click(await screen.findByTestId("chat-user-menu"));
    fireEvent.click(await screen.findByRole("button", { name: "ログアウト" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("ログアウトできませんでした");
    expect(screen.getByTestId("chat-user-menu")).toBeInTheDocument();
    expect(window.location.pathname).not.toBe("/login");
  });
});

it("ログイン中の状態を通知する", () => {
  vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => {})));
  render(<LoginScreen onLoggedIn={vi.fn()} onRegister={vi.fn()} />);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "はるか" } });
  fireEvent.click(screen.getByRole("button", { name: "ログイン" }));
  expect(screen.getByRole("status")).toHaveTextContent("ログイン中…");
});
