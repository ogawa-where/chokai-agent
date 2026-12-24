// App の遷移の順序と履歴のテスト（計画2 最終レビュー I1〜I3）。
//
// I1 の再現は act の外で行う。testing-library の render は act の中で更新をまとめて流すので、
// setUser（既定レーン）と navigate（useSyncExternalStore、同期レーン）の順序の入れ替わりが
// 起きない。ここでは createRoot で直接描画し、IS_REACT_ACT_ENVIRONMENT を描画の前に false にし、
// fetch は setTimeout の後に返す（ブラウザと同じく応答が act の外で届く）。
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../src/app/App";
import okFixture from "./fixtures/plan_ok.json";
import { me } from "../src/app/lib/auth";

function json(status: number, body?: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

const ME = { login_id: "K7M2P9QX", display_name: "はるか", lang: "ja" };
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
/** 応答を少し遅らせる（act の外、別のタスクで返る）。 */
const later = (r: Response) => new Promise<Response>((ok) => setTimeout(() => ok(r), 5));

/** pushState / replaceState を記録する（"push:/x" / "replace:/x"）。暴走したら止める。 */
let navs: string[] = [];
function recordHistory() {
  navs = [];
  const push = window.history.pushState.bind(window.history);
  const replace = window.history.replaceState.bind(window.history);
  vi.spyOn(window.history, "pushState").mockImplementation((d, u, url) => {
    navs.push(`push:${String(url)}`);
    if (navs.length > 30) throw new Error("navigation loop");
    push(d, u, url);
  });
  vi.spyOn(window.history, "replaceState").mockImplementation((d, u, url) => {
    navs.push(`replace:${String(url)}`);
    if (navs.length > 30) throw new Error("navigation loop");
    replace(d, u, url);
  });
}

const urlOf = (n: string) => n.slice(n.indexOf(":") + 1);

const g = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };

beforeEach(() => window.history.replaceState(null, "", "/"));
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("I1: 401・ログアウトの遷移の順序（act の外）", () => {
  let root: Root | null = null;
  let el: HTMLDivElement | null = null;
  let prevAct: boolean | undefined;

  beforeEach(() => {
    prevAct = g.IS_REACT_ACT_ENVIRONMENT;
    // 描画より前に切る（描画の後では効かない）。
    g.IS_REACT_ACT_ENVIRONMENT = false;
    el = document.createElement("div");
    document.body.appendChild(el);
  });
  afterEach(() => {
    root?.unmount();
    root = null;
    el?.remove();
    el = null;
    g.IS_REACT_ACT_ENVIRONMENT = prevAct;
  });

  it("起動時の会話の読み込みが 401 → /login に1回で移り、注記が出て、会話を読み直さない", async () => {
    const fetched: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        fetched.push(url);
        return later(url === "/auth/me" ? json(200, ME) : json(401, { detail: "no" }));
      }),
    );
    recordHistory();
    root = createRoot(el!);
    root.render(<App />);
    await sleep(200);

    // 遷移の並び（push か replace かは I3 のテストで見る）。/ を挟まず /login だけ。
    expect(navs.map(urlOf)).toEqual(["/login"]);
    expect(fetched.filter((u) => u === "/conversations/latest")).toHaveLength(1);
    expect(window.location.pathname).toBe("/login");
    expect(document.body.textContent).toContain("もう一度ログインしてください");
  });

  it("ログアウト → /login に1回で移り、会話を読み直さない", async () => {
    const fetched: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        fetched.push(url);
        if (url === "/auth/me") return later(json(200, ME));
        if (url === "/auth/logout") return later(new Response(null, { status: 204 }));
        return later(json(404, { detail: "no conversation" }));
      }),
    );
    root = createRoot(el!);
    root.render(<App />);
    await sleep(100);
    recordHistory();
    // 名前・ID・「ログアウト」は ID のボタンのメニューの中（計画3 Task 3）。
    (document.querySelector('[data-testid="chat-user-menu"]') as HTMLButtonElement).click();
    await sleep(20);
    const button = Array.from(document.querySelectorAll("button")).find(
      (b) => b.textContent === "ログアウト",
    ) as HTMLButtonElement;
    button.click();
    await sleep(200);

    expect(navs.map(urlOf)).toEqual(["/login"]);
    expect(fetched.filter((u) => u === "/conversations/latest")).toHaveLength(1);
    expect(window.location.pathname).toBe("/login");
  });

  it("ログアウトに失敗したらログインしたまま知らせ、移動しない", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url === "/auth/me") return later(json(200, ME));
        if (url === "/auth/logout") return later(json(500, { detail: "boom" }));
        return later(json(404, { detail: "no conversation" }));
      }),
    );
    root = createRoot(el!);
    root.render(<App />);
    await sleep(100);
    recordHistory();
    (document.querySelector('[data-testid="chat-user-menu"]') as HTMLButtonElement).click();
    await sleep(20);
    const button = Array.from(document.querySelectorAll("button")).find(
      (b) => b.textContent === "ログアウト",
    ) as HTMLButtonElement;
    button.click();
    await sleep(200);

    expect(navs).toEqual([]);
    expect(window.location.pathname).toBe("/");
    expect(document.querySelector('[role="alert"]')?.textContent).toContain("ログアウトできませんでした");
    expect(document.querySelector('[data-testid="chat-user-menu"]')).not.toBeNull();
  });

  // 計画2 Task 5 で直した登録の順序（もとの見張りは act の中で、入れ替わりを再現できなかった）。
  it("登録の応答が act の外で返っても /login・/ を経由せず /onboarding へ", async () => {
    window.history.replaceState(null, "", "/register");
    const fetched: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        fetched.push(url);
        return later(
          url === "/auth/register"
            ? json(200, { login_id: "K7M2P9QX", display_name: "はるか" })
            : json(401, { detail: "no" }),
        );
      }),
    );
    root = createRoot(el!);
    root.render(<App />);
    await sleep(50);
    recordHistory();
    const input = document.querySelector("input") as HTMLInputElement;
    const setter = Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    )!.set!;
    setter.call(input, "はるか");
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await sleep(10);
    (
      Array.from(document.querySelectorAll("button")).find(
        (b) => b.textContent === "登録する",
      ) as HTMLButtonElement
    ).click();
    await sleep(100);

    expect(navs).toEqual(["replace:/onboarding"]);
    expect(window.location.pathname).toBe("/onboarding");
    expect(document.querySelector("h1")?.textContent).toBe("どんなことに関心がありますか？（いくつでも）");
    expect(document.body.textContent).not.toContain("K7M2P9QX");
    expect(fetched).not.toContain("/conversations/latest");
  });
});

describe("I2: /auth/me の通信断・5xx は未ログインと扱わない", () => {
  for (const [label, failure] of [
    ["500", () => Promise.resolve(json(500, { detail: "boom" }))],
    ["通信断", () => Promise.reject(new TypeError("Failed to fetch"))],
  ] as const) {
    it(`${label} → 「接続できませんでした」と「もう一度試す」、/login へは行かない`, async () => {
      const fetchMock = vi.fn((url: string) =>
        url === "/auth/me" ? failure() : Promise.resolve(json(404, { detail: "no" })),
      );
      vi.stubGlobal("fetch", fetchMock);
      recordHistory();
      render(<App />);
      expect(
        await screen.findByText(
          "接続できませんでした。電波の良い場所でもう一度お試しください",
        ),
      ).toBeInTheDocument();
      const retry = screen.getByRole("button", { name: "もう一度試す" });
      expect(retry.style.minHeight).toBe("44px");
      expect(window.location.pathname).toBe("/");
      expect(navs).toEqual([]);
      expect(screen.queryByLabelText("登録した呼び名")).not.toBeInTheDocument();
    });
  }

  it("タイムアウト（TimeoutError）→ 「接続できませんでした」、/login へは行かない", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        url === "/auth/me"
          ? Promise.reject(new DOMException("signal timed out", "TimeoutError"))
          : Promise.resolve(json(404, { detail: "no" })),
      ),
    );
    recordHistory();
    render(<App />);
    expect(
      await screen.findByText(
        "接続できませんでした。電波の良い場所でもう一度お試しください",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "もう一度試す" })).toBeInTheDocument();
    expect(navs).toEqual([]);
    expect(window.location.pathname).toBe("/");
  });

  it("認証 API の fetch には AbortSignal（10秒のタイムアウト）が付く", async () => {
    const timeout = vi.spyOn(AbortSignal, "timeout");
    const fetchMock = vi.fn().mockResolvedValue(json(200, ME));
    vi.stubGlobal("fetch", fetchMock);
    await me();
    expect(fetchMock.mock.calls[0]![1].signal).toBeInstanceOf(AbortSignal);
    expect(timeout).toHaveBeenCalledWith(10_000);
  });

  it("「もう一度試す」で /auth/me を呼び直し、成功すればチャット", async () => {
    let meCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url === "/auth/me") {
          meCalls += 1;
          return meCalls === 1
            ? Promise.reject(new TypeError("Failed to fetch"))
            : Promise.resolve(json(200, ME));
        }
        return Promise.resolve(json(404, { detail: "no conversation" }));
      }),
    );
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "もう一度試す" }));
    expect(await screen.findByTestId("chat-layout")).toBeInTheDocument();
    expect(meCalls).toBe(2);
    expect(window.location.pathname).toBe("/");
  });

  it("再試行でも 401 ならトップ画面", async () => {
    let meCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url === "/auth/me") {
          meCalls += 1;
          return Promise.resolve(
            meCalls === 1 ? json(503, {}) : json(401, { detail: "no" }),
          );
        }
        return Promise.resolve(json(404, {}));
      }),
    );
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "もう一度試す" }));
    expect(await screen.findByTestId("top-screen")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
  });

  it("確認中はログイン画面を出さず「読み込み中…」", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => {})),
    );
    render(<App />);
    expect(screen.getByRole("status")).toHaveTextContent("読み込み中…");
    expect(screen.queryByLabelText("登録した呼び名")).not.toBeInTheDocument();
  });
});

describe("I3: リダイレクトと認証まわりの移動は履歴を積まない", () => {
  it("登録 → 関心の選択 → はじめる：/register・/onboarding が履歴に残らない", async () => {
    window.history.replaceState(null, "", "/register");
    const fetchMock = vi.fn((url: string) =>
      Promise.resolve(
        url === "/auth/register"
          ? json(200, { login_id: "K7M2P9QX", display_name: "はるか" })
          : url === "/auth/interests"
            ? new Response(null, { status: 204 })
            : url === "/auth/me"
              ? json(401, { detail: "no" })
              : json(404, { detail: "no conversation" }),
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    fireEvent.change(await screen.findByLabelText("呼び名（次回のログインに使います）"), {
      target: { value: "はるか" },
    });
    recordHistory();
    fireEvent.click(screen.getByRole("button", { name: "登録する" }));
    fireEvent.click(await screen.findByRole("button", { name: "食・酒・牧場" }));
    fireEvent.click(screen.getByRole("button", { name: "はじめる" }));
    expect(await screen.findByTestId("chat-layout")).toBeInTheDocument();

    expect(navs).toEqual(["replace:/onboarding", "replace:/"]);
    expect(navs.some((n) => n.startsWith("push:"))).toBe(false);
    expect(window.location.pathname).toBe("/");
  });

  it("ログイン済みで戻る（popstate で /login）→ replace で / に戻り、行き来しない", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(url === "/auth/me" ? json(200, ME) : json(404, { detail: "no" })),
      ),
    );
    render(<App />);
    expect(await screen.findByTestId("chat-layout")).toBeInTheDocument();
    recordHistory();
    act(() => {
      // ブラウザの「戻る」：URL が先に変わり、popstate が届く。
      window.history.replaceState(null, "", "/login");
      navs = [];
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    await waitFor(() => expect(window.location.pathname).toBe("/"));
    expect(navs).toEqual(["replace:/"]);
    expect(screen.getByTestId("chat-layout")).toBeInTheDocument();
  });

  it("未ログインで / を開く → トップ画面、リダイレクトしない", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    recordHistory();
    render(<App />);
    expect(await screen.findByTestId("top-screen")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
    expect(navs).toEqual([]);
  });

  it("ログイン済みで /register を開く → replace で /（登録フォームは出さない）", async () => {
    window.history.replaceState(null, "", "/register");
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(url === "/auth/me" ? json(200, ME) : json(404, { detail: "no" })),
      ),
    );
    recordHistory();
    render(<App />);
    expect(await screen.findByTestId("chat-layout")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
    expect(navs).toEqual(["replace:/"]);
    expect(screen.queryByLabelText("登録した呼び名")).not.toBeInTheDocument();
  });

  it("未ログインで保護されたパスを開く → replace で /login", async () => {
    for (const start of ["/onboarding", "/my-plans", "/my-plans/12"]) {
      window.history.replaceState(null, "", start);
      vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
      recordHistory();
      const { unmount } = render(<App />);
      expect(await screen.findByLabelText("登録した呼び名")).toBeInTheDocument();
      expect(navs).toEqual(["replace:/login"]);
      unmount();
      vi.restoreAllMocks();
    }
  });

  it("ログイン → / は replace、「はじめての方は登録」は push", async () => {
    window.history.replaceState(null, "", "/login");
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(
          url === "/auth/me"
            ? json(401, { detail: "no" })
            : url === "/auth/login"
              ? json(200, ME)
              : json(404, { detail: "no conversation" }),
        ),
      ),
    );
    render(<App />);
    recordHistory();
    fireEvent.click(await screen.findByRole("link", { name: "はじめての方は登録" }));
    expect(navs).toEqual(["push:/register"]);
    fireEvent.click(screen.getByRole("link", { name: "登録済みの方" }));
    navs = [];
    fireEvent.change(await screen.findByLabelText("登録した呼び名"), {
      target: { value: "k7m2p9qx" },
    });
    fireEvent.click(screen.getByRole("button", { name: "ログイン" }));
    expect(await screen.findByTestId("chat-layout")).toBeInTheDocument();
    expect(navs).toEqual(["replace:/"]);
  });
});

describe("useRoute: popstate", () => {
  it("戻る・進む（popstate）で画面が切り替わる", async () => {
    window.history.replaceState(null, "", "/login");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    render(<App />);
    expect(await screen.findByLabelText("登録した呼び名")).toBeInTheDocument();
    act(() => {
      window.history.pushState(null, "", "/register");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(await screen.findByLabelText("呼び名（次回のログインに使います）")).toBeInTheDocument();
  });
});

it("サイドバーの登録行は /my-plans/{id} を push し、戻ると元の会話を復元する", async () => {
  const detail = { conversation: { id: 7, title: "元の相談", started_at: "", last_at: "" }, messages: [{ id: 1, role: "user", content: "元の発話", created_at: "", meta: {} }], plan: null, snapshot_id: null };
  const fetched: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    fetched.push(url);
    return json(200, url === "/auth/me" ? ME :
      url === "/conversations/latest" || url === "/conversations/7" ? detail :
      url === "/plans/saved" ? [{ id: 12, title: "保存した旅", date: null, area: null, saved_at: "", slots_summary: [] }] :
      url === "/plans/saved/12" ? { id: 12, title: "保存した旅", saved_at: "", payload: okFixture } : []);
  }));
  render(<App />);
  await screen.findByText("元の発話");
  fireEvent.click(screen.getByTestId("sidebar-menu"));
  fireEvent.click(await screen.findByTestId("sidebar-saved-row"));
  await waitFor(() => expect(window.location.pathname).toBe("/my-plans/12"));
  await waitFor(() => expect(fetched).toContain("/plans/saved/12"));
  fireEvent.click(await screen.findByRole("button", { name: "チャットへ戻る" }));
  expect(await screen.findByText("元の発話")).toBeInTheDocument();
  expect(fetched).toContain("/conversations/7");
});
