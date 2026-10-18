// 関心のオンボーディングのテスト（spec 2026-10-17-field-experiment-design.md §3.2）。
// チップは chokai_knowledge/data/interest_tags.json の写し（fixtures）と同じ順・同じ表記。
// 0個で「あとで決める」は PUT を呼ばない（計画2 Review Focus 3）。PUT は送信1回につき1回。
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../src/app/App";
import { OnboardingScreen } from "../src/app/components/OnboardingScreen";
import { INTEREST_TAGS } from "../src/app/lib/plan";
import tagsFixture from "./fixtures/interest_tags.json";

function json(status: number, body?: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

const chip = (label: string) => screen.getByRole("button", { name: label });

beforeEach(() => window.history.replaceState(null, "", "/"));
afterEach(() => vi.unstubAllGlobals());

describe("INTEREST_TAGS", () => {
  it("interest_tags.json と同じ id・表記・順", () => {
    expect(INTEREST_TAGS).toEqual(
      tagsFixture.tags.map((t) => ({ id: t.id, label: t.label_ja, label_en: t.label_en })),
    );
  });
});

describe("OnboardingScreen", () => {
  it("8つのチップを同じ順で出す", () => {
    vi.stubGlobal("fetch", vi.fn());
    render(<OnboardingScreen onDone={() => {}} onAuthError={() => {}} />);
    const pressed = screen
      .getAllByRole("button")
      .filter((b) => b.hasAttribute("aria-pressed"))
      .map((b) => b.textContent);
    expect(pressed).toEqual(tagsFixture.tags.map((t) => t.label_ja));
  });

  it("押すと選ばれ、もう一度押すと外れる。数も変わる", () => {
    vi.stubGlobal("fetch", vi.fn());
    render(<OnboardingScreen onDone={() => {}} onAuthError={() => {}} />);
    const start = screen.getByRole("button", { name: "はじめる" });
    expect(start).toBeDisabled();
    expect(screen.getByTestId("selected-count")).toHaveTextContent("0");

    fireEvent.click(chip("滝・湧水・海"));
    expect(chip("滝・湧水・海")).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(chip("温泉・ひと休み"));
    expect(screen.getByTestId("selected-count")).toHaveTextContent("2");
    expect(start).toBeEnabled();

    fireEvent.click(chip("滝・湧水・海"));
    expect(chip("滝・湧水・海")).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByTestId("selected-count")).toHaveTextContent("1");
  });

  it("0個で「あとで決める」→ PUT を呼ばず onDone", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const onDone = vi.fn();
    render(<OnboardingScreen onDone={onDone} onAuthError={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "あとで決める" }));
    expect(fetchMock).not.toHaveBeenCalled();
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("2つ選んで「はじめる」→ PUT を1回（2回押しても）→ onDone", async () => {
    let resolve!: (r: Response) => void;
    const fetchMock = vi.fn().mockReturnValue(
      new Promise<Response>((r) => {
        resolve = r;
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const onDone = vi.fn();
    render(<OnboardingScreen onDone={onDone} onAuthError={() => {}} />);
    // 押す順ではなく一覧の順で送る（onsen を先に押しても water, onsen）。
    fireEvent.click(chip("温泉・ひと休み"));
    fireEvent.click(chip("滝・湧水・海"));
    const start = screen.getByRole("button", { name: "はじめる" });
    fireEvent.click(start);
    fireEvent.click(start);
    expect(start).toBeDisabled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/auth/interests");
    expect(init.method).toBe("PUT");
    expect(init.credentials).toBe("include");
    expect(JSON.parse(init.body)).toEqual({ tags: ["water", "onsen"] });
    expect(onDone).not.toHaveBeenCalled();

    await act(async () => {
      resolve(new Response(null, { status: 204 }));
    });
    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1));
  });

  it("5xx は接続できない旨を出し、先へ進まない", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(503, { detail: "db down" })));
    const onDone = vi.fn();
    render(<OnboardingScreen onDone={onDone} onAuthError={() => {}} />);
    fireEvent.click(chip("雪あそび"));
    fireEvent.click(screen.getByRole("button", { name: "はじめる" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "保存先に接続できません。しばらくしてからもう一度",
    );
    expect(onDone).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "はじめる" })).toBeEnabled();
  });

  it("401 は onAuthError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(401, { detail: "no" })));
    const onDone = vi.fn();
    const onAuthError = vi.fn();
    render(<OnboardingScreen onDone={onDone} onAuthError={onAuthError} />);
    fireEvent.click(chip("雪あそび"));
    fireEvent.click(screen.getByRole("button", { name: "はじめる" }));
    await waitFor(() => expect(onAuthError).toHaveBeenCalledTimes(1));
    expect(onDone).not.toHaveBeenCalled();
  });
});

describe("OnboardingScreen の送信中", () => {
  it("送信中は「あとで決める」も押せない", async () => {
    let resolve: ((r: Response) => void) | undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn(
        () =>
          new Promise<Response>((res) => {
            resolve = res;
          }),
      ),
    );
    const onDone = vi.fn();
    render(<OnboardingScreen onDone={onDone} onAuthError={() => {}} />);
    fireEvent.click(chip("食・酒・牧場"));
    fireEvent.click(screen.getByRole("button", { name: "はじめる" }));
    const later = screen.getByRole("button", { name: "あとで決める" });
    expect(later).toBeDisabled();
    fireEvent.click(later);
    expect(onDone).not.toHaveBeenCalled();
    await act(async () => resolve?.(new Response(null, { status: 204 })));
    expect(onDone).toHaveBeenCalledTimes(1);
  });
});

describe("App: ID の表示 → オンボーディング → チャット", () => {
  const loggedIn = () =>
    vi.fn((url: string) =>
      Promise.resolve(
        url === "/auth/me"
          ? json(200, { login_id: "K7M2P9QX", display_name: "はるか", lang: "ja" })
          : url === "/auth/interests"
            ? new Response(null, { status: 401 })
            : json(404, { detail: "no conversation" }),
      ),
    );

  it("/login-id →「次へ」→ /onboarding →「あとで決める」→ /", async () => {
    window.history.replaceState(null, "", "/login-id");
    const fetchMock = loggedIn();
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "次へ" }));
    expect(window.location.pathname).toBe("/onboarding");
    fireEvent.click(await screen.findByRole("button", { name: "あとで決める" }));
    expect(window.location.pathname).toBe("/");
    expect(await screen.findByTestId("chat-layout")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u]) => u === "/auth/interests")).toBe(false);
  });

  it("オンボーディングで 401 なら /login へ", async () => {
    window.history.replaceState(null, "", "/onboarding");
    vi.stubGlobal("fetch", loggedIn());
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "食・酒・牧場" }));
    fireEvent.click(screen.getByRole("button", { name: "はじめる" }));
    expect(await screen.findByLabelText("ログイン ID")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
  });
});
