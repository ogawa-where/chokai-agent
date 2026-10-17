// 認証クライアントと登録・ログイン画面のテスト（spec 2026-10-17-field-experiment-design.md §3.1）。
// fetch は chat-stream.test.ts と同じく vi.stubGlobal で差し替え、呼んだ回数・送った中身・
// 画面に出た文言を確かめる。
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../src/app/App";
import { LoginIdScreen } from "../src/app/components/LoginIdScreen";
import { LoginScreen } from "../src/app/components/LoginScreen";
import { RegisterScreen } from "../src/app/components/RegisterScreen";
import {
  ApiError,
} from "../src/app/lib/api";
import {
  AuthError,
  login,
  me,
  normalizeLoginId,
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

describe("normalizeLoginId", () => {
  it("全角空白・小文字・途中の空白を直す", () => {
    expect(normalizeLoginId("　k7m2 p9qx ")).toBe("K7M2P9QX");
  });
  it("全角英数字を半角にする（NFKC）", () => {
    expect(normalizeLoginId("ｋ７ｍ２ｐ９ｑｘ")).toBe("K7M2P9QX");
  });
  it("タブや改行も除く", () => {
    expect(normalizeLoginId("K7M2\tP9QX\n")).toBe("K7M2P9QX");
  });
});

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
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/auth/register");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(JSON.parse(init.body)).toEqual({ display_name: "はるか" });
  });

  it("login は正規化した ID を送る", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        json(200, { login_id: "K7M2P9QX", display_name: "はるか", lang: "ja" }),
      );
    vi.stubGlobal("fetch", fetchMock);
    await login("k7m2 p9qx");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/auth/login");
    expect(init.credentials).toBe("include");
    expect(JSON.parse(init.body)).toEqual({ login_id: "K7M2P9QX" });
  });

  it("me は 401 で null", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(401, { detail: "not logged in" }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(me()).resolves.toBeNull();
    expect(fetchMock.mock.calls[0][0]).toBe("/auth/me");
    expect(fetchMock.mock.calls[0][1].credentials).toBe("include");
  });

  it("setInterests は tags を PUT し、204 で解決する", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(setInterests(["water", "onsen"])).resolves.toBeUndefined();
    const [url, init] = fetchMock.mock.calls[0];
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

    fireEvent.change(screen.getByLabelText("ユーザー名"), {
      target: { value: "  はるか " },
    });
    const button = screen.getByRole("button", { name: "登録する" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(button).toBeDisabled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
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
    const input = screen.getByLabelText("ユーザー名");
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
    fireEvent.change(screen.getByLabelText("ユーザー名"), {
      target: { value: "はるか" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登録する" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "保存先に接続できません。しばらくしてからもう一度",
    );
  });
});

describe("LoginScreen", () => {
  it("404 で「その ID は見つかりません」", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(json(404, { detail: "unknown login_id" }));
    vi.stubGlobal("fetch", fetchMock);
    const onLoggedIn = vi.fn();
    render(<LoginScreen onLoggedIn={onLoggedIn} onRegister={() => {}} />);
    fireEvent.change(screen.getByLabelText("ログイン ID"), {
      target: { value: "zzzz zzzz" },
    });
    fireEvent.click(screen.getByRole("button", { name: "ログイン" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "その ID は見つかりません",
    );
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ login_id: "ZZZZZZZZ" });
    expect(onLoggedIn).not.toHaveBeenCalled();
  });

  it("5xx は接続できない旨を出す", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(503, { detail: "db down" })));
    render(<LoginScreen onLoggedIn={() => {}} onRegister={() => {}} />);
    fireEvent.change(screen.getByLabelText("ログイン ID"), {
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
  it("セッションが無ければログイン画面（/login）", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    render(<App />);
    expect(await screen.findByLabelText("ログイン ID")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
    expect(screen.queryByTestId("chat-layout")).not.toBeInTheDocument();
  });

  it("/register なら未ログインでも登録画面のまま", async () => {
    window.history.replaceState(null, "", "/register");
    const fetchMock = vi.fn().mockResolvedValue(json(401, { detail: "no" }));
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(await screen.findByLabelText("ユーザー名")).toBeInTheDocument();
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
    expect(screen.queryByLabelText("ログイン ID")).not.toBeInTheDocument();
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
    fireEvent.change(await screen.findByLabelText("ログイン ID"), {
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

describe("LoginIdScreen", () => {
  const originalClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");
  afterEach(() => {
    if (originalClipboard) Object.defineProperty(navigator, "clipboard", originalClipboard);
    else delete (navigator as unknown as Record<string, unknown>).clipboard;
    window.getSelection()?.removeAllRanges();
  });

  it("ID と固定の文言を表示する", () => {
    render(<LoginIdScreen loginId="K7M2P9QX" onNext={() => {}} />);
    expect(screen.getByTestId("login-id")).toHaveTextContent("K7M2P9QX");
    expect(
      screen.getByText("この ID を控えてください（アンケートにも書きます）"),
    ).toBeInTheDocument();
  });

  it("clipboard があればコピーして「コピーしました」", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    render(<LoginIdScreen loginId="K7M2P9QX" onNext={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "コピー" }));
    expect(writeText).toHaveBeenCalledWith("K7M2P9QX");
    expect(await screen.findByText("コピーしました")).toBeInTheDocument();
  });

  it("clipboard が無ければ ID を選択して「長押しでコピーできます」", async () => {
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
    render(<LoginIdScreen loginId="K7M2P9QX" onNext={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "コピー" }));
    expect(await screen.findByText("長押しでコピーできます")).toBeInTheDocument();
    expect(window.getSelection()?.toString()).toBe("K7M2P9QX");
  });

  it("writeText が失敗しても選択にフォールバックする", async () => {
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: vi.fn().mockRejectedValue(new Error("denied")) },
      configurable: true,
    });
    render(<LoginIdScreen loginId="K7M2P9QX" onNext={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "コピー" }));
    expect(await screen.findByText("長押しでコピーできます")).toBeInTheDocument();
    expect(window.getSelection()?.toString()).toBe("K7M2P9QX");
  });

  it("「次へ」で onNext", () => {
    const onNext = vi.fn();
    render(<LoginIdScreen loginId="K7M2P9QX" onNext={onNext} />);
    fireEvent.click(screen.getByRole("button", { name: "次へ" }));
    expect(onNext).toHaveBeenCalledTimes(1);
  });
});

describe("登録から ID の表示へ", () => {
  it("登録に成功すると /login-id に ID が出る", async () => {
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
    fireEvent.change(await screen.findByLabelText("ユーザー名"), {
      target: { value: "はるか" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登録する" }));
    expect(await screen.findByTestId("login-id")).toHaveTextContent("K7M2P9QX");
    expect(window.location.pathname).toBe("/login-id");
  });

  // ブラウザでは登録の応答が act の外で返る。setUser より先に path の更新が描画されると、
  // 未ログインの判定で /login へ飛び、続けて / へ進んで ID の画面を飛ばしていた（計画2 Task 5、
  // Playwright で確認）。jsdom ではこの順序の入れ替わりは再現しないので、遷移の並びの見張りとして置く。
  it("act の外で応答が返っても /login・/ を経由せず /login-id に留まる", async () => {
    window.history.replaceState(null, "", "/register");
    let resolveRegister: (r: Response) => void = () => {};
    const fetchMock = vi.fn((url: string) =>
      url === "/auth/register"
        ? new Promise<Response>((r) => (resolveRegister = r))
        : Promise.resolve(json(401, { detail: "no" })),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    fireEvent.change(await screen.findByLabelText("ユーザー名"), {
      target: { value: "はるか" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登録する" }));
    const pushed: string[] = [];
    const push = window.history.pushState.bind(window.history);
    const spy = vi
      .spyOn(window.history, "pushState")
      .mockImplementation((d, u, url) => {
        pushed.push(String(url));
        push(d, u, url);
      });
    const g = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    const prev = g.IS_REACT_ACT_ENVIRONMENT;
    g.IS_REACT_ACT_ENVIRONMENT = false;
    try {
      resolveRegister(json(200, { login_id: "K7M2P9QX", display_name: "はるか" }));
      await new Promise((r) => setTimeout(r, 50));
    } finally {
      g.IS_REACT_ACT_ENVIRONMENT = prev;
      spy.mockRestore();
    }
    expect(pushed).toEqual(["/login-id"]);
    expect(window.location.pathname).toBe("/login-id");
    expect(await screen.findByTestId("login-id")).toHaveTextContent("K7M2P9QX");
  });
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
    fireEvent.click(screen.getByTestId("chat-send"));

    expect(await screen.findByLabelText("ログイン ID")).toBeInTheDocument();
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
    expect(await screen.findByLabelText("ログイン ID")).toBeInTheDocument();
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
    expect(await screen.findByLabelText("ログイン ID")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
    expect(screen.getByText("もう一度ログインしてください")).toBeInTheDocument();
  });

  it("右上にユーザー名と ID、「ログアウト」で POST /auth/logout → /login（注記は出さない）", async () => {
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
    const userBox = await screen.findByTestId("chat-user");
    expect(userBox).toHaveTextContent("はるか");
    expect(userBox).toHaveTextContent("K7M2P9QX");

    fireEvent.click(screen.getByRole("button", { name: "ログアウト" }));
    expect(await screen.findByLabelText("ログイン ID")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
    const call = fetchMock.mock.calls.find(([u]) => u === "/auth/logout");
    expect(call?.[1]?.method).toBe("POST");
    expect(call?.[1]?.credentials).toBe("include");
    expect(screen.queryByText("もう一度ログインしてください")).not.toBeInTheDocument();
  });

  it("ログアウトの通信が失敗しても /login へ進む", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        url === "/auth/logout"
          ? Promise.reject(new TypeError("Failed to fetch"))
          : Promise.resolve(url === "/auth/me" ? json(200, ME) : json(404, { detail: "no" })),
      ),
    );
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "ログアウト" }));
    expect(await screen.findByLabelText("ログイン ID")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
  });
});
