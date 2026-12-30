import { getChatInput, getChatSend } from "./helpers/chat";
import { openConditionRow } from "./helpers/conditions";
import { configure } from "@testing-library/react";
configure({ asyncUtilTimeout: 5000 });
// ChatScreen の単体テスト。挨拶／送信→応答／思考中表示／通信失敗の縮退／スクロール制御／ツールトレース・出典リスト・会話の復元
import { cloneElement, isValidElement, type ReactElement } from "react";
import { act, fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChatScreen } from "../src/app/components/ChatScreen";
import { DeleteToasts } from "../src/app/components/DeleteToasts";
import { clearToasts } from "../src/app/lib/toasts";
import { sendChatStream, type ChatStreamHandlers, type DonePayload } from "../src/app/lib/chat-stream";
import { setCurrentLang } from "../src/app/lib/i18n";
import { ApiError, getModel } from "../src/app/lib/api";
import { AuthError } from "../src/app/lib/auth";
import { NotLoggedInError, type ConversationDetail } from "../src/app/lib/conversations";
import type { PlanPayload } from "../src/app/lib/plan";
import okFixture from "./fixtures/plan_ok.json";

// 読み込み中は composer が押せない。描画の直後に打つテストのため、
// 「会話なし」をその場で（同期で）返す thenable にする。Promise だと解決が次の tick になる。
const noConversationNow = () => ({ then: (ok: (v: null) => unknown) => ok(null) }) as unknown as Promise<null>;

// ChatScreen は loadLatest を渡されないと本物の fetch で最新の会話を取りに行く。jsdom で
// 実ネットワークに触れないよう、指定の無い描画では「会話なし」を既定にする。
function render(ui: ReactElement) {
  if (isValidElement<{ loadLatest?: unknown }>(ui) && ui.type === ChatScreen && ui.props.loadLatest === undefined) {
    return rtlRender(cloneElement(ui, { loadLatest: noConversationNow }));
  }
  return rtlRender(ui);
}

const DONE: DonePayload = {
  finish_reason: "stop",
  citations: [],
  tool_calls: 0,
  context_chars_used: 0,
};

/** onSend を捕まえて、テスト側から token/tool_start/tool_end を流せるようにする。 */
function deferredSend() {
  let handlers: ChatStreamHandlers | undefined;
  let resolve: ((done: DonePayload) => void) | undefined;
  let reject: ((e: unknown) => void) | undefined;
  const onSend = vi.fn((_text: string, nextHandlers: ChatStreamHandlers) => {
    handlers = nextHandlers;
    return new Promise<DonePayload>((res, rej) => {
      resolve = res;
      reject = rej;
    });
  });
  return {
    onSend,
    get handlers() {
      return handlers;
    },
    resolve: (done: DonePayload = DONE) => resolve?.(done),
    reject: (e: unknown) => reject?.(e),
  };
}

// 条件変更で既存の /plan 操作を起こす。
function rebuildTomorrow() {
  openConditionRow("date");
  fireEvent.click(screen.getByRole("button", { name: "明日" }));
  fireEvent.click(screen.getByRole("button", { name: "決定" }));
  fireEvent.click(screen.getByTestId("conditions-rebuild"));
}

function type(text: string) {
  fireEvent.change(getChatInput(), { target: { value: text } });
}

beforeEach(() => {
  const context = Object.fromEntries(
    [
      "clearRect",
      "setTransform",
      "save",
      "restore",
      "scale",
      "translate",
      "rotate",
      "beginPath",
      "moveTo",
      "lineTo",
      "quadraticCurveTo",
      "bezierCurveTo",
      "stroke",
      "fill",
      "closePath",
      "ellipse",
    ].map((key) => [key, vi.fn()]),
  ) as unknown as CanvasRenderingContext2D;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(vi.fn(() => context));
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("挨拶と入力バー", () => {
  it("挨拶の下に、できることと対象外を1行で出す（0.875rem = 14px）", async () => {
    render(<ChatScreen onSend={vi.fn()} />);
    const scope = await screen.findByTestId("empty-scope");
    expect(scope).toHaveTextContent("宿泊・ほかの地域は対象外です");
    expect(scope.style.fontSize).toBe("0.875rem");
  });

  it("会話が無いときシステム名の挨拶とスターターと入力バーを出す", async () => {
    render(<ChatScreen onSend={vi.fn()} />);

    expect(await screen.findByText(/鳥海国定公園での一日をいっしょに考えます。/)).toBeInTheDocument();
    expect(screen.getByText("鳥海国定公園について聞く")).toBeInTheDocument();
    expect(getChatInput()).toHaveAttribute("placeholder", "質問や、行きたい日の相談をどうぞ");
    expect(screen.getByTestId("empty-ridge")).toHaveAttribute("aria-hidden", "true");
    // 送信ボタンは未入力では押せない。
    expect(getChatSend()).toBeDisabled();
    expect(getChatSend()).toHaveAccessibleName("送信");
    expect(getChatSend().textContent).toBe("");
    expect(getChatSend().querySelector("svg")).not.toBeNull();
    expect(screen.getByRole("group", { name: "たとえば" })).toHaveClass("starters");
  });
  it.each([390, 1280])(
    "%ipx の空画面は見出し直下に稜線と案内文を置き、2つの入口から質問を送信できる",
    async (width) => {
      if (width >= 1024) desktopLists();
      vi.spyOn(window, "matchMedia").mockImplementation(
        (query) =>
          ({
            matches: width >= 1024 && ["(min-width: 1024px)", "(min-width: 1080px)"].includes(query),
            media: query,
            onchange: null,
            addListener() {},
            removeListener() {},
            dispatchEvent() {
              return true;
            },
            addEventListener() {},
            removeEventListener() {},
          }) as MediaQueryList,
      );
      const d = deferredSend();
      const { container } = render(<ChatScreen onSend={d.onSend} />);
      const heading = screen.getByRole("heading", { level: 1 });
      const ridge = screen.getByTestId("empty-ridge");
      expect(heading.nextElementSibling?.nextElementSibling?.nextElementSibling).toBe(ridge);
      expect(heading.nextElementSibling).toHaveTextContent(/鳥海国定公園での一日をいっしょに考えます。/);
      expect(heading.parentElement).toHaveClass("w-full", "text-center");
      expect(ridge.parentElement).not.toBe(container.querySelector(".composer")?.parentElement);
      const starters = container.querySelectorAll<HTMLButtonElement>(".starters > button");
      expect(starters).toHaveLength(2);
      for (const button of starters) {
        expect(button.className).not.toMatch(/rounded|bg-card/);
        expect(button).toBeEnabled();
      }
      fireEvent.click(starters[1]!);
      expect(getChatInput()).toHaveFocus();
      expect(getChatInput()).toHaveAttribute("placeholder", "例：元滝伏流水までどれくらい歩く？");
      const examples = container.querySelectorAll<HTMLButtonElement>(".question-examples > button");
      expect(examples).toHaveLength(3);
      const question = examples[0]!.textContent;
      fireEvent.click(examples[0]!);
      expect(d.onSend).toHaveBeenCalledWith(question, expect.any(Object));
      await act(async () => d.resolve());
    },
  );
});

describe("送信と応答", () => {
  it("送信するとユーザー発話→思考中→アシスタント応答の順に並ぶ", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("丸池様ってどんなところ？");
    fireEvent.click(getChatSend());

    expect(screen.getByTestId("chat-message-user")).toHaveTextContent("丸池様ってどんなところ？");
    expect(await screen.findByTestId("chat-thinking")).toBeInTheDocument();
    expect(screen.queryByTestId("empty-ridge")).not.toBeInTheDocument();
    // 履歴・プランの状態は送らない（サーバが会話から組み立てる）。
    expect(d.onSend).toHaveBeenCalledWith("丸池様ってどんなところ？", expect.any(Object));
    // 送信済みの入力は消える。挨拶も消える（会話が始まった）。
    expect(getChatInput()).toHaveValue("");
    expect(screen.queryByText(/鳥海国定公園での一日をいっしょに考えます。/)).not.toBeInTheDocument();

    act(() => d.handlers?.onToken?.("神秘的な湧水池です。"));
    act(() => d.resolve());

    expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent("神秘的な湧水池です。");
    await waitFor(() => expect(screen.queryByTestId("chat-thinking")).not.toBeInTheDocument());
  });

  it("token の進行中バブルを done で確定バブルに差し替える", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("詳しく教えて");
    fireEvent.click(getChatSend());

    act(() => d.handlers?.onToken?.("丸池様は"));
    await waitFor(() => expect(screen.getByTestId("chat-streaming")).toHaveTextContent(/丸池/));

    act(() => d.handlers?.onToken?.("神秘的な湧水池です。"));
    act(() => d.resolve());
    await waitFor(() => expect(screen.queryByTestId("chat-streaming")).not.toBeInTheDocument());
    // 未表示分が飛ばない（finalize→吐き切りのハンドシェイク）。
    expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent("丸池様は神秘的な湧水池です。");
  });

  it("会話が続いても、送るのは今回の発話だけ（履歴はサーバが持つ）", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("丸池様ってどんなところ？");
    fireEvent.click(getChatSend());
    act(() => d.handlers?.onToken?.("神秘的な湧水池です。"));
    act(() => d.resolve());
    await screen.findByTestId("chat-message-assistant");

    type("そこの水はなんで青いの？");
    fireEvent.click(getChatSend());

    await waitFor(() => expect(d.onSend).toHaveBeenCalledTimes(2));
    expect(d.onSend.mock.calls[1]).toEqual(["そこの水はなんで青いの？", expect.any(Object)]);
  });

  it("アシスタント応答の **強調** は <strong> として整形描画される（Md 経由）", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("おすすめは?");
    fireEvent.click(getChatSend());
    act(() => d.handlers?.onToken?.("**丸池様**がおすすめです"));
    act(() => d.resolve());

    const bubble = await screen.findByTestId("chat-message-assistant");
    expect(bubble).toHaveTextContent("丸池様がおすすめです");
    expect(bubble.querySelector("strong")).toHaveTextContent("丸池様");
  });

  it("空白のみの入力は送信しない", async () => {
    const onSend = vi.fn();
    render(<ChatScreen onSend={onSend} />);

    type("   ");
    fireEvent.keyDown(getChatInput(), { key: "Enter" });

    expect(onSend).not.toHaveBeenCalled();
  });

  it("モデルの切り替え表示は管理者にだけ出す", async () => {
    vi.mocked(getModel).mockResolvedValue({
      active: "detailed",
      switching: false,
      models: [
        {
          id: "detailed",
          display_name: "詳細",
          label_ja: "詳しく",
          label_en: "Detailed",
          description_ja: "",
          description_en: "",
        },
      ],
    } as never);
    const first = render(<ChatScreen onSend={vi.fn()} user={{ login_id: "ABCDEFGH", display_name: "参加者" }} />);
    await new Promise((r) => setTimeout(r, 30));
    expect(document.querySelector(".model-badge")).toBeNull();
    first.unmount();
    render(<ChatScreen onSend={vi.fn()} user={{ login_id: "ADMIN001", display_name: "管理", is_admin: true }} />);
    await waitFor(() => expect(document.querySelector(".model-badge")).not.toBeNull());
    vi.mocked(getModel).mockResolvedValue({ active: "detailed", switching: false, models: [] } as never);
  });

  it("IME 変換確定の Enter では送信しない（未変換のかなが飛ばない）", async () => {
    const onSend = vi.fn().mockResolvedValue(DONE);
    render(<ChatScreen onSend={onSend} />);

    const input = getChatInput();
    fireEvent.change(input, { target: { value: "まるいけ" } });
    fireEvent.keyDown(input, { key: "Enter", isComposing: true });
    expect(onSend).not.toHaveBeenCalled();
    // Safari は確定の Enter を isComposing なし・keyCode 229 で送る。
    fireEvent.keyDown(input, { key: "Enter", keyCode: 229 });
    expect(onSend).not.toHaveBeenCalled();

    // 変換が確定した後の Enter は送信する。
    fireEvent.change(input, { target: { value: "丸池様" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSend).toHaveBeenCalledExactlyOnceWith("丸池様", expect.any(Object));
  });

  it("通信失敗は会話の中に出し（トーストではない）、次の送信を妨げない", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("こんにちは");
    fireEvent.click(getChatSend());
    act(() => d.reject(new ApiError(0, null, "サーバに接続できませんでした。")));

    expect(await screen.findByText("サーバに接続できませんでした。")).toBeInTheDocument();
    expect(getChatInput()).not.toBeDisabled();
  });

  it("409 turn_already_sent（もう送ってある）は、エラーも再送の導線も出さず、会話を読み直して保存済みの応答を表示する", async () => {
    const onSend = vi
      .fn()
      .mockRejectedValue(new ApiError(409, undefined, "同じ発話はもう送ってあります", "turn_already_sent"));
    // 1 本目の応答は画面に届かなかった。サーバには発話も応答も保存されている
    const saved = detail({
      conversation: { id: 31, title: "鳥海山の天気は？", started_at: "", last_at: "" },
      messages: [
        { id: 1, role: "user", content: "鳥海山の天気は？", created_at: "", meta: {} },
        { id: 2, role: "assistant", content: "保存済みの応答です。", created_at: "", meta: {} },
      ],
    });
    const loadLatest = vi.fn().mockResolvedValueOnce(null).mockResolvedValue(saved);
    const onConversation = vi.fn();
    render(<ChatScreen onSend={onSend} loadLatest={loadLatest} onConversation={onConversation} />);
    await waitFor(() => expect(loadLatest).toHaveBeenCalledTimes(1));
    type("鳥海山の天気は？");
    fireEvent.click(getChatSend());
    expect(await screen.findByText("保存済みの応答です。")).toBeInTheDocument();
    expect(loadLatest).toHaveBeenCalledTimes(2);
    expect(onConversation).toHaveBeenCalledWith(31);
    expect(screen.queryByText("同じ発話はもう送ってあります")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "もう一度送る" })).not.toBeInTheDocument();
    expect(screen.getAllByTestId("chat-message-user")).toHaveLength(1);
    expect(getChatInput()).not.toBeDisabled();
    expect(onSend).toHaveBeenCalledTimes(1);
  });

  it("失敗した発話の再送は同じ文を送り、入力中の文を残す", async () => {
    const onSend = vi
      .fn()
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValue({ ...DONE, text: "答え" });
    render(<ChatScreen onSend={onSend} />);
    type("鳥海山の天気は？");
    fireEvent.click(getChatSend());
    const retry = await screen.findByRole("button", { name: "もう一度送る" });
    expect(retry.closest('[data-testid="chat-message-user"]')).toHaveTextContent("鳥海山の天気は？");
    type("次に聞くこと");
    fireEvent.click(retry);
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(2));
    expect(onSend.mock.calls[1]![0]).toBe("鳥海山の天気は？");
    expect(screen.getAllByTestId("chat-message-user")).toHaveLength(1);
    expect(getChatInput()).toHaveValue("次に聞くこと");
  });

  it("再送を押したら、失敗した試行の「考えました」の状態を引き継がず、進行中の表示を新しく始める", async () => {
    const calls: Array<ReturnType<typeof deferredSend>> = [];
    const onSend = vi.fn((...args: Parameters<ReturnType<typeof deferredSend>["onSend"]>) => {
      const d = deferredSend();
      calls.push(d);
      return d.onSend(...args);
    });
    render(<ChatScreen onSend={onSend} />);
    type("丸池様ってどんなところ？");
    fireEvent.click(getChatSend());
    const first = calls[0]!;
    act(() => first.handlers?.onToolStart?.({ id: "run-1", tool: "search_knowledge", label: "", queries: ["丸池様"] }));
    act(() =>
      first.handlers?.onToolEnd?.({
        id: "run-1",
        tool: "search_knowledge",
        hit_count: 3,
        no_hit: false,
        docs: [],
        elapsed_ms: 10,
      }),
    );
    act(() => first.handlers?.onToken?.("丸池様は"));
    await screen.findByTestId("chat-streaming");
    act(() => first.reject(new ApiError(0, null, "切れました。")));
    const oldThought = await screen.findByTestId("chat-thought");
    fireEvent.click(await screen.findByRole("button", { name: "もう一度送る" }));
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(2));
    expect(oldThought.isConnected).toBe(false);
    expect(screen.queryByTestId("chat-thought")).toBeNull();
  });

  it("前置きの本文のあとにまたツールを呼んだら、「まとめています」は末尾に移る（時間の順）", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("祓川ヒュッテは予約が要りますか？");
    fireEvent.click(getChatSend());
    const tool = (id: string, tool: string) => {
      act(() => d.handlers?.onToolStart?.({ id, tool, label: "", queries: ["q"] }));
      act(() => d.handlers?.onToolEnd?.({ id, tool, hit_count: 1, no_hit: false, docs: [], elapsed_ms: 1 }));
    };
    tool("run-1", "search_knowledge");
    act(() => d.handlers?.onToken?.("まず、"));
    await screen.findByTestId("chat-streaming");
    tool("run-2", "grep_knowledge");
    act(() => d.handlers?.onToken?.("祓川ヒュッテは"));
    act(() => d.resolve());
    await screen.findByTestId("chat-message-assistant");
    const text = await screen.findByTestId("chat-thought-text");
    expect(text).toHaveTextContent("ご要望を読みました");
    expect(text).toHaveTextContent("原文で確かめました");
    expect(text).toHaveTextContent("調べた内容をまとめました");
  });

  it("本文が一括で差し替わって token が来なくても、「まとめました」の行は残る", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("祓川ヒュッテは予約が要りますか？");
    fireEvent.click(getChatSend());
    const tool = (id: string, tool: string) => {
      act(() => d.handlers?.onToolStart?.({ id, tool, label: "", queries: ["q"] }));
      act(() => d.handlers?.onToolEnd?.({ id, tool, hit_count: 1, no_hit: false, docs: [], elapsed_ms: 1 }));
    };
    tool("run-1", "search_knowledge");
    act(() => d.handlers?.onToken?.("まず、"));
    await screen.findByTestId("chat-streaming");
    tool("run-2", "grep_knowledge");
    act(() => d.handlers?.onAnswerReplace?.({ text: "言い直した本文です。", reasons: ["E4c"] }));
    act(() => d.resolve());
    await screen.findByTestId("chat-message-assistant");
    const text = await screen.findByTestId("chat-thought-text");
    expect(text).toHaveTextContent("原文で確かめました");
    expect(text).toHaveTextContent("調べた内容をまとめました");
    expect(text).toHaveTextContent("資料と突き合わせて言い直しました");
  });

  it("聞き返しの plan が tool_start より先に届き、tool_end だけが来ても「次に伺うことを決めました」の行になる", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("滝を見に行きたい");
    fireEvent.click(getChatSend());
    act(() =>
      d.handlers?.onPlan?.({
        ...(okFixture as unknown as PlanPayload),
        status: "need_time",
        slots: [],
        decisions: [],
        time_chips: [{ id: "time:780", label: "午後から", minutes: 780 }],
      }),
    );
    act(() =>
      d.handlers?.onToolEnd?.({ id: "p1", tool: "plan_day", hit_count: 0, no_hit: true, docs: [], elapsed_ms: 1 }),
    );
    act(() => d.handlers?.onToken?.("何時ごろ出発しますか？"));
    act(() => d.resolve());
    await screen.findByTestId("chat-message-assistant");
    const row = await screen.findByTestId("chat-thought-text");
    expect(row).toHaveTextContent("次に伺うことを決めました");
    expect(row).not.toHaveTextContent("組めませんでした");
    expect(screen.getByTestId("chat-thought")).toHaveTextContent("秒考えました");
  });

  it("途中で切れたターンでも「まとめています」の行を進行中のまま残さない", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("丸池様ってどんなところ？");
    fireEvent.click(getChatSend());
    act(() => d.handlers?.onToolStart?.({ id: "run-1", tool: "search_knowledge", label: "", queries: ["丸池様"] }));
    act(() =>
      d.handlers?.onToolEnd?.({
        id: "run-1",
        tool: "search_knowledge",
        hit_count: 3,
        no_hit: false,
        docs: [],
        elapsed_ms: 10,
      }),
    );
    act(() => d.handlers?.onToken?.("丸池様は"));
    await screen.findByTestId("chat-streaming");
    act(() => d.reject(new ApiError(0, null, "切れました。")));
    await screen.findByText("切れました。");
    expect(await screen.findByTestId("chat-thought-text")).toHaveTextContent("調べた内容をまとめました");
    expect(screen.queryByTestId("chat-thinking-line")).toBeNull();
  });
});

describe("ツール実行トレース (FR-1.4)", () => {
  it("tool_start で行が出て、tool_end で完了状態になり、done 後は畳まれて残る", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("丸池様の水はなぜ青いの？");
    fireEvent.click(getChatSend());

    act(() =>
      d.handlers?.onToolStart?.({
        id: "run-1",
        tool: "search_knowledge",
        label: "公園の資料を調べています：丸池様の水が青い理由",
        queries: ["丸池様の水が青い理由"],
      }),
    );
    await waitFor(() =>
      expect(screen.getAllByTestId("chat-thinking-line").at(-1)).toHaveTextContent(
        "公園の資料を調べています：丸池様の水が青い理由",
      ),
    );
    expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(2);

    act(() =>
      d.handlers?.onToolEnd?.({
        id: "run-1",
        tool: "search_knowledge",
        hit_count: 5,
        no_hit: false,
        top_score: 0.91,
        docs: ["06_水環境と湧水.md"],
        elapsed_ms: 240,
      }),
    );
    expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(2);
    expect(screen.queryByTestId("tool-trace-result")).toBeNull();

    // 本文が流れてもトレースは消えない（試行錯誤の可視化）。
    act(() => d.handlers?.onToken?.("水が青いのは"));
    await waitFor(() => expect(screen.getByTestId("chat-streaming")).toBeInTheDocument());
    expect(screen.queryByTestId("chat-thinking-line")).toBeNull();
    act(() => d.handlers?.onToken?.("理由です"));
    expect(screen.getByTestId("chat-thought")).toBeInTheDocument();

    // 確定後は <details> で畳んで、そのターンの中に残す。
    act(() => d.resolve());
    await screen.findByTestId("chat-message-assistant");
    const collapsed = await screen.findByTestId("chat-thought");
    expect(collapsed.tagName).toBe("DETAILS");
    expect(collapsed).toHaveTextContent("秒考えました");
    expect(await screen.findByTestId("chat-thought-text")).toHaveTextContent("調べた内容をまとめました");
  });

  it("複数回のツール呼び出しは最新の一行に置き換わる", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("祓川ヒュッテは予約が要りますか？");
    fireEvent.click(getChatSend());

    act(() =>
      d.handlers?.onToolStart?.({
        id: "run-1",
        tool: "search_knowledge",
        label: "鳥海の情報を探しています: 祓川ヒュッテ 予約",
        queries: ["祓川ヒュッテ 予約"],
      }),
    );
    act(() =>
      d.handlers?.onToolEnd?.({
        id: "run-1",
        tool: "search_knowledge",
        hit_count: 0,
        no_hit: true,
        docs: [],
        elapsed_ms: 120,
      }),
    );
    act(() =>
      d.handlers?.onToolStart?.({
        id: "run-2",
        tool: "grep_knowledge",
        label: "表記で検索中: 祓川ヒュッテ",
        pattern: "祓川ヒュッテ",
      }),
    );

    await waitFor(() =>
      expect(screen.getAllByTestId("chat-thinking-line").at(-1)).toHaveTextContent(
        "原文で確かめています：祓川ヒュッテ",
      ),
    );
    expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(3);
    expect(screen.queryByText("見つからなかったので、別の言葉で探し直します")).toBeNull();
  });
});

describe("出典と予算の注記", () => {
  it("done.citations を受け取っても出典は表示しない", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("丸池様ってどんなところ？");
    fireEvent.click(getChatSend());
    act(() => d.handlers?.onToken?.("（出典: 06編 4.3 丸池様）"));
    act(() =>
      d.resolve({
        ...DONE,
        citations: [{ doc: "06_水環境と湧水.md", heading_path: ["4. 主要湧水地", "4.3 丸池様"] }],
      }),
    );

    await screen.findByTestId("chat-message-assistant");
    expect(screen.queryByTestId("chat-citations")).toBeNull();
    expect(screen.queryByTestId("chat-citation")).toBeNull();
  });

  it("finish_reason=budget のときだけ控えめな注記を出す", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("鳥海山の全部を教えて");
    fireEvent.click(getChatSend());
    act(() => d.handlers?.onToken?.("ここまでで分かった範囲では"));
    act(() => d.resolve({ ...DONE, finish_reason: "budget" }));

    expect(await screen.findByTestId("chat-budget-note")).toHaveTextContent("検索の上限に達したため");
  });
});

describe("チャットのスクロール制御", () => {
  /** 送信した発話 240px / 最終ターン末尾 360px の会話に固定する（差 = 120px）。 */
  function stubLayout(clientHeight = 500) {
    const container = screen.getByTestId("chat-scroll-container");
    Object.defineProperty(container, "clientHeight", {
      configurable: true,
      value: clientHeight,
    });
    return vi.spyOn(HTMLElement.prototype, "offsetTop", "get").mockImplementation(function (this: HTMLElement) {
      if (this.dataset.testid === "chat-message-user") return 240;
      if (this.dataset.testid === "chat-tail-marker") return 360;
      return 0;
    });
  }

  it("送信時は自分の発話を上端へアンカーし、応答到着では強制スクロールしない", async () => {
    const d = deferredSend();
    const scrollIntoView = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {});
    render(<ChatScreen onSend={d.onSend} />);
    const offsetTop = stubLayout();

    type("続きを相談したい");
    fireEvent.click(getChatSend());

    // 500(領域) - 68(ヘッダー) - 128(composer 既定) - 120(最終ターン) = 184。
    expect(screen.getByTestId("chat-tail-spacer")).toHaveStyle({ height: "184px" });
    // smooth は自前の rAF アニメーション（ネイティブ smooth は途中で止まるため）。
    expect(scrollIntoView).not.toHaveBeenCalled();
    expect(screen.getByTestId("chat-message-user")).toHaveStyle({
      scrollMarginTop: "68px",
    });
    const container = screen.getByTestId("chat-scroll-container");
    Object.defineProperty(container, "scrollHeight", { configurable: true, value: 900 });
    Object.defineProperty(container, "clientHeight", { configurable: true, value: 500 });
    const rect = (top: number) =>
      ({ top, bottom: top, left: 0, right: 0, width: 0, height: 0, x: 0, y: top, toJSON() {} }) as DOMRect;
    vi.spyOn(container, "getBoundingClientRect").mockReturnValue(rect(0));
    vi.spyOn(screen.getByTestId("chat-message-user"), "getBoundingClientRect").mockImplementation(() =>
      rect(240 - container.scrollTop),
    );
    await waitFor(() => expect(container.scrollTop).toBe(172), { timeout: 3000 });

    // 応答が流れてもスクロールし直さない（発話は上端に留まり、応答が下へ伸びる）。
    act(() => d.handlers?.onToken?.("続きを案内します"));
    act(() => d.resolve());
    await screen.findByText("続きを案内します");
    expect(container.scrollTop).toBe(172);
    offsetTop.mockRestore();
    scrollIntoView.mockRestore();
  });

  const anchorThenGrowAbove = async (userScrolls: boolean) => {
    const d = deferredSend();
    const scrollIntoView = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {});
    render(<ChatScreen onSend={d.onSend} />);
    const offsetTop = stubLayout();
    type("続きを相談したい");
    fireEvent.click(getChatSend());
    const container = screen.getByTestId("chat-scroll-container");
    Object.defineProperty(container, "scrollHeight", { configurable: true, value: 900 });
    Object.defineProperty(container, "clientHeight", { configurable: true, value: 500 });
    const rect = (top: number) =>
      ({ top, bottom: top, left: 0, right: 0, width: 0, height: 0, x: 0, y: top, toJSON() {} }) as DOMRect;
    let above = 0;
    vi.spyOn(container, "getBoundingClientRect").mockReturnValue(rect(0));
    vi.spyOn(screen.getByTestId("chat-message-user"), "getBoundingClientRect").mockImplementation(() =>
      rect(240 + above - container.scrollTop),
    );
    await waitFor(() => expect(container.scrollTop).toBe(172), { timeout: 3000 });
    // 発話の上に質問などが後から挿入され、発話が下へずれた。
    above = 124;
    if (userScrolls) fireEvent.wheel(container);
    act(() => d.handlers?.onToken?.("続きを案内します"));
    await screen.findByText("続きを案内します");
    const result = container.scrollTop;
    act(() => d.resolve());
    offsetTop.mockRestore();
    scrollIntoView.mockRestore();
    return result;
  };

  it("アンカー後に発話の上の高さが変わっても、発話をヘッダー直下に保つ", async () => {
    expect(await anchorThenGrowAbove(false)).toBe(172 + 124);
  });

  it("利用者が自分でスクロールしたあとは、発話を引き戻さない", async () => {
    expect(await anchorThenGrowAbove(true)).toBe(172);
  });

  it("prefers-reduced-motion ではアンカーを即時に飛ばす", async () => {
    const d = deferredSend();
    const scrollIntoView = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {});
    vi.stubGlobal(
      "matchMedia",
      (query: string) =>
        ({
          matches: query === "(prefers-reduced-motion: reduce)",
          media: query,
          addEventListener: () => {},
          removeEventListener: () => {},
        }) as unknown as MediaQueryList,
    );
    render(<ChatScreen onSend={d.onSend} />);
    const offsetTop = stubLayout();

    type("視差を減らしたい");
    fireEvent.click(getChatSend());

    expect(scrollIntoView).toHaveBeenCalledExactlyOnceWith({
      behavior: "auto",
      block: "start",
    });
    offsetTop.mockRestore();
    scrollIntoView.mockRestore();
  });

  it("重なる composer の実高さぶんを下端余白として空け、その分スペーサーを詰める", async () => {
    const d = deferredSend();
    const offsetHeight = vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.dataset.testid === "chat-composer-bar" ? 160 : 0;
    });
    render(<ChatScreen onSend={d.onSend} />);
    const offsetTop = stubLayout();

    // 入力欄 160px ＋ 余白 16px。固定 padding では伸びた入力欄に最終行が隠れる。
    expect(screen.getByTestId("chat-scroll-container")).toHaveStyle({
      paddingBottom: "176px",
    });

    type("入力欄が伸びても隠れない");
    fireEvent.click(getChatSend());
    // 500 - 68 - 176 - 120 = 136。
    expect(screen.getByTestId("chat-tail-spacer")).toHaveStyle({ height: "136px" });
    offsetTop.mockRestore();
    offsetHeight.mockRestore();
  });

  it("スクロール領域は高さを内容に伸ばさず、自分の中でスクロールする", () => {
    render(<ChatScreen onSend={vi.fn()} />);

    // 枠は画面高で固定し（h-full）、ログだけが overflow-y-auto でスクロールする。
    // min-h-0 が無いと flex アイテムが内容高さより縮まず、下端が読めなくなる。
    expect(screen.getByTestId("chat-screen").className).toContain("h-full");
    expect(screen.getByTestId("chat-screen").className).not.toContain("min-h-full");
    const container = screen.getByTestId("chat-scroll-container");
    expect(container.className).toContain("min-h-0");
    expect(container.className).toContain("overflow-y-auto");
    expect(container.className).toContain("flex-1");
  });

  it("最下部から離れると↓ボタンを表示し、押すと末尾へスムーススクロールする", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("丸池様");
    fireEvent.click(getChatSend());

    const container = screen.getByTestId("chat-scroll-container");
    Object.defineProperties(container, {
      scrollHeight: { configurable: true, value: 1_000 },
      clientHeight: { configurable: true, value: 500 },
      scrollTop: { configurable: true, writable: true, value: 200 },
    });
    const scrollTo = vi.fn();
    Object.defineProperty(container, "scrollTo", { configurable: true, value: scrollTo });
    fireEvent.scroll(container);

    const button = await screen.findByTestId("chat-scroll-bottom");
    expect(button).toHaveAttribute("aria-label", "最下部へ移動");
    fireEvent.click(button);
    expect(scrollTo).toHaveBeenCalledWith({ top: 1_000, behavior: "smooth" });
  });
});

// --- 会話の復元（会話はサーバが持ち、起動時に最新の会話を読む） ---

function detail(overrides: Partial<ConversationDetail> = {}): ConversationDetail {
  return {
    conversation: {
      id: 12,
      title: "丸池様",
      started_at: "2026-10-17T01:00:00Z",
      last_at: "2026-10-17T01:05:00Z",
    },
    messages: [
      { id: 1, role: "user", content: "丸池様ってどんなところ？", created_at: "2026-10-17T01:00:00Z", meta: {} },
      {
        id: 2,
        role: "assistant",
        content: "**神秘的な**湧水池です。",
        created_at: "2026-10-17T01:00:05Z",
        meta: { plan: false },
      },
      {
        id: 3,
        role: "user",
        content: "（プランを更新しました：水辺を増やしました）",
        created_at: "2026-10-17T01:01:00Z",
        meta: { kind: "plan_note" },
      },
    ],
    plan: null,
    snapshot_id: null,
    ...overrides,
  };
}

describe("会話を開いた直後の位置", () => {
  const rect = (top: number) =>
    ({ top, bottom: top, left: 0, right: 0, width: 0, height: 0, x: 0, y: top, toJSON() {} }) as DOMRect;
  const twoTurns = () =>
    detail({
      messages: [
        { id: 1, role: "user", content: "一つ目の相談", created_at: "2026-10-17T01:00:00Z", meta: {} },
        { id: 2, role: "assistant", content: "一つ目の答え", created_at: "2026-10-17T01:00:05Z", meta: {} },
        { id: 3, role: "user", content: "二つ目の相談", created_at: "2026-10-17T01:01:00Z", meta: {} },
        { id: 4, role: "assistant", content: "二つ目の答え", created_at: "2026-10-17T01:01:05Z", meta: {} },
      ],
    });
  const stub = (scrollHeight: number, userTop: number) => {
    const dims = [
      vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(scrollHeight),
      vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(700),
    ];
    const box = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
      this: HTMLElement,
    ) {
      if (this.dataset.testid === "chat-scroll-container") return rect(0);
      const container = document.querySelector<HTMLElement>('[data-testid="chat-scroll-container"]');
      const scrolled = container?.scrollTop ?? 0;
      return rect(
        this.dataset.testid === "chat-message-user" && this.textContent?.includes("二つ目") ? userTop - scrolled : 0,
      );
    });
    return () => [...dims, box].forEach((m) => m.mockRestore());
  };

  it("開いた直後は、最後の発話をヘッダーの下に合わせる（先頭へ着地しない）", async () => {
    const restore = stub(3000, 2000);
    render(
      <ChatScreen
        onSend={vi.fn()}
        initialConversationId={12}
        loadConversation={vi.fn().mockResolvedValue(twoTurns())}
      />,
    );
    await screen.findByText("二つ目の答え");
    expect(screen.getByTestId("chat-scroll-container").scrollTop).toBe(2000 - 68);
    restore();
  });

  it("最後の発話が最下部より下になるときは、最下部で止める", async () => {
    const restore = stub(2200, 2000);
    render(
      <ChatScreen
        onSend={vi.fn()}
        initialConversationId={12}
        loadConversation={vi.fn().mockResolvedValue(twoTurns())}
      />,
    );
    await screen.findByText("二つ目の答え");
    expect(screen.getByTestId("chat-scroll-container").scrollTop).toBe(2200 - 700);
    restore();
  });
});

describe("会話の復元", () => {
  it("restores the initial conversation instead of latest", async () => {
    const loadConversation = vi.fn().mockResolvedValue(detail());
    const loadLatest = vi.fn();
    const onConversation = vi.fn();
    render(
      <ChatScreen
        onSend={vi.fn()}
        initialConversationId={7}
        loadConversation={loadConversation}
        loadLatest={loadLatest}
        onConversation={onConversation}
      />,
    );
    await waitFor(() => expect(onConversation).toHaveBeenCalledWith(detail().conversation.id));
    expect(loadConversation).toHaveBeenCalledWith(7);
    expect(loadLatest).not.toHaveBeenCalled();
    expect(screen.getByTestId("chat-message-user")).toHaveTextContent(detail().messages[0]!.content);
  });

  it("返事のない自分の発話で終わる会話を読み直すと、中立の文と「もう一度送る」を戻す。再送は古い発話を取り消してから送る", async () => {
    const unanswered = detail({
      messages: [
        { id: 1, role: "user", content: "丸池様ってどんなところ？", created_at: "", meta: {} },
        { id: 2, role: "assistant", content: "湧水池です。", created_at: "", meta: {} },
        { id: 3, role: "user", content: "ご飯はどこで食べる？", created_at: "", meta: {} },
      ],
    });
    const order: string[] = [];
    const fetchMock = vi.fn(async (url: string) => {
      order.push(`fetch ${url}`);
      return new Response(JSON.stringify({ deleted: true }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    const onSend = vi.fn(async () => {
      order.push("send");
      return { ...DONE, text: "答え" };
    });
    render(
      <ChatScreen
        onSend={onSend}
        loadLatest={vi.fn().mockResolvedValue(unanswered)}
        loadConversation={vi.fn().mockResolvedValue(unanswered)}
      />,
    );
    const retry = await screen.findByRole("button", { name: "もう一度送る" });
    expect(
      screen.getByText("答えを受け取れませんでした。通信が不安定な可能性があります。もう一度送れます。"),
    ).toBeInTheDocument();
    expect(retry.closest('[data-testid="chat-message-user"]')).toHaveTextContent("ご飯はどこで食べる？");
    fireEvent.click(retry);
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(1));
    expect(order).toEqual(["fetch /conversations/12/cancel", "send"]);
    expect(JSON.parse(String((fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].body))).toEqual({
      message_id: 3,
    });
    expect(
      screen.getAllByTestId("chat-message-user").filter((e) => e.textContent?.includes("ご飯はどこで食べる？")),
    ).toHaveLength(1);
  });

  it("再送を押した時点でサーバが生成中なら、取り消さず送らず、「返答を作っています」に戻す（生成中の発話を消さない）", async () => {
    const unanswered = detail({
      messages: [{ id: 3, role: "user", content: "ご飯はどこで食べる？", created_at: "", meta: {} }],
    });
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ deleted: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const onSend = vi.fn();
    const loadConversation = vi.fn().mockResolvedValue({ ...unanswered, generating: true });
    render(
      <ChatScreen
        onSend={onSend}
        loadLatest={vi.fn().mockResolvedValue(unanswered)}
        loadConversation={loadConversation}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "もう一度送る" }));
    expect(await screen.findByText("返答を作っています")).toBeInTheDocument();
    expect(onSend).not.toHaveBeenCalled();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("最後が応答・プランの更新記録の会話では、再送の導線を出さない", async () => {
    render(<ChatScreen onSend={vi.fn()} loadLatest={vi.fn().mockResolvedValue(detail())} />);
    await screen.findByTestId("chat-message-assistant");
    expect(screen.queryByRole("button", { name: "もう一度送る" })).not.toBeInTheDocument();
  });

  it("返事のない発話が生成中（generating）なら、失敗とは出さず「返答を作っています」を出し、数秒おきに読み直して返事を表示する", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const asking = detail({
      messages: [{ id: 1, role: "user", content: "ご飯はどこで食べる？", created_at: "", meta: {} }],
      generating: true,
    });
    const answered = detail({
      messages: [
        { id: 1, role: "user", content: "ご飯はどこで食べる？", created_at: "", meta: {} },
        { id: 2, role: "assistant", content: "象潟の食堂がおすすめです。", created_at: "", meta: {} },
      ],
    });
    const loadConversation = vi
      .fn()
      .mockResolvedValueOnce(asking)
      .mockResolvedValueOnce(asking)
      .mockResolvedValue(answered);
    render(<ChatScreen onSend={vi.fn()} initialConversationId={12} loadConversation={loadConversation} />);
    expect(await screen.findByText("返答を作っています")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "もう一度送る" })).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100);
    });
    expect(screen.getByText("返答を作っています")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100);
    });
    expect(await screen.findByText("象潟の食堂がおすすめです。")).toBeInTheDocument();
    expect(screen.queryByText("返答を作っています")).toBeNull();
    vi.useRealTimers();
  });

  it("falls back to latest when the initial conversation returns null", async () => {
    const loadConversation = vi.fn().mockResolvedValue(null);
    const loadLatest = vi.fn().mockResolvedValue(detail());
    const onConversation = vi.fn();
    render(
      <ChatScreen
        onSend={vi.fn()}
        initialConversationId={7}
        loadConversation={loadConversation}
        loadLatest={loadLatest}
        onConversation={onConversation}
      />,
    );
    await waitFor(() => expect(onConversation).toHaveBeenCalledWith(detail().conversation.id));
    expect(loadConversation).toHaveBeenCalledWith(7);
    expect(loadLatest).toHaveBeenCalledTimes(1);
  });

  it("古い会話 id が見つからず最新の会話に切り替わったときだけ、1 行のお知らせを出す", async () => {
    render(
      <>
        <ChatScreen
          onSend={vi.fn()}
          initialConversationId={7}
          loadConversation={vi.fn().mockResolvedValue(null)}
          loadLatest={vi.fn().mockResolvedValue(detail())}
        />
        <DeleteToasts />
      </>,
    );
    expect(await screen.findByText("その相談は見つかりませんでした。最新の相談を開きました")).toBeInTheDocument();
  });

  it("会話がまだ無い利用者（latest も 404）にも、id を渡さない起動にも、お知らせは出さない", async () => {
    clearToasts();
    const { unmount } = render(
      <>
        <ChatScreen
          onSend={vi.fn()}
          initialConversationId={7}
          loadConversation={vi.fn().mockResolvedValue(null)}
          loadLatest={vi.fn().mockResolvedValue(null)}
        />
        <DeleteToasts />
      </>,
    );
    await waitFor(() => expect(screen.getByTestId("chat-input")).not.toBeDisabled());
    expect(screen.queryByText("その相談は見つかりませんでした。最新の相談を開きました")).toBeNull();
    unmount();
    render(
      <>
        <ChatScreen onSend={vi.fn()} loadLatest={vi.fn().mockResolvedValue(detail())} />
        <DeleteToasts />
      </>,
    );
    await screen.findByTestId("chat-message-assistant");
    expect(screen.queryByText("その相談は見つかりませんでした。最新の相談を開きました")).toBeNull();
  });

  it("falls back to latest when the default initial loader receives HTTP 404", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("", { status: 404 }));
    vi.stubGlobal("fetch", fetchMock);
    const loadLatest = vi.fn().mockResolvedValue(detail());
    const onConversation = vi.fn();
    render(
      <ChatScreen onSend={vi.fn()} initialConversationId={7} loadLatest={loadLatest} onConversation={onConversation} />,
    );

    await waitFor(() => expect(onConversation).toHaveBeenCalledWith(detail().conversation.id));
    expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/\/conversations\/7$/), {
      method: "GET",
      credentials: "include",
    });
    expect(loadLatest).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("chat-message-user")).toHaveTextContent(detail().messages[0]!.content);
  });

  it("起動時に最新の会話を読み、発話・応答を復元してプランの更新記録を隠す", async () => {
    const loadLatest = vi.fn().mockResolvedValue(detail());
    const onConversation = vi.fn();
    render(<ChatScreen onSend={vi.fn()} loadLatest={loadLatest} onConversation={onConversation} />);

    expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent("神秘的な湧水池です。");
    expect(loadLatest).toHaveBeenCalledTimes(1);
    // plan_note は非表示のアンカーとして復元する。
    const users = screen.getAllByTestId("chat-message-user");
    expect(users).toHaveLength(1);
    expect(users[0]).toHaveTextContent("丸池様ってどんなところ？");
    expect(screen.getByTestId("chat-plan-anchor")).toBeEmptyDOMElement();
    expect(screen.queryByText(/プランを更新しました/)).not.toBeInTheDocument();
    // 会話が始まっているので挨拶は出さない。
    expect(screen.queryByText(/鳥海国定公園での一日をいっしょに考えます。/)).not.toBeInTheDocument();
    expect(onConversation).toHaveBeenCalledWith(12);
  });

  it("会話が無ければ（null）空の状態から始める", async () => {
    const loadLatest = vi.fn().mockResolvedValue(null);
    render(<ChatScreen onSend={vi.fn()} loadLatest={loadLatest} />);
    await waitFor(() => expect(loadLatest).toHaveBeenCalled());
    expect(await screen.findByText(/鳥海国定公園での一日をいっしょに考えます。/)).toBeInTheDocument();
    expect(screen.queryByTestId("chat-message-user")).not.toBeInTheDocument();
  });

  it("ログインしていなければ（401）onAuthError を呼ぶ（画面の1行は出さない）", async () => {
    const loadLatest = vi.fn().mockRejectedValue(new NotLoggedInError());
    const onAuthError = vi.fn();
    render(<ChatScreen onSend={vi.fn()} loadLatest={loadLatest} onAuthError={onAuthError} />);
    await waitFor(() => expect(onAuthError).toHaveBeenCalledTimes(1));
    expect(screen.queryByText("ログインが必要です")).not.toBeInTheDocument();
    expect(screen.queryByText("前回の会話を読み込めませんでした")).not.toBeInTheDocument();
  });

  it("新しい会話の id は onSend の onConversation で受け取り、親へ渡す", async () => {
    const d = deferredSend();
    const onConversation = vi.fn();
    render(
      <ChatScreen onSend={d.onSend} loadLatest={vi.fn().mockResolvedValue(null)} onConversation={onConversation} />,
    );
    await waitFor(() => expect(getChatInput()).toBeEnabled());
    type("こんにちは");
    fireEvent.click(getChatSend());
    act(() => d.handlers?.onConversation?.(99));
    expect(onConversation).toHaveBeenCalledWith(99);
  });
});

describe("読み込み中の入力バー（計画2 Task 4）", () => {
  it("最新の会話を読み終えるまで入力欄・スターターは押せず、読み終えたら押せる", async () => {
    let resolve: ((v: ConversationDetail | null) => void) | undefined;
    const loadLatest = vi.fn(
      () =>
        new Promise<ConversationDetail | null>((res) => {
          resolve = res;
        }),
    );
    const onSend = vi.fn();
    render(<ChatScreen onSend={onSend} loadLatest={loadLatest} />);
    expect(getChatInput()).toBeDisabled();
    const starter = screen.getByRole("button", { name: /鳥海国定公園について聞く/ });
    expect(starter).toBeDisabled();
    fireEvent.click(starter);
    expect(onSend).not.toHaveBeenCalled();

    await act(async () => resolve?.(null));
    expect(getChatInput()).toBeEnabled();
    expect(screen.getByRole("button", { name: /鳥海国定公園について聞く/ })).toBeEnabled();
  });

  it("読み込みに失敗（500）したら空の会話ではなく1行と「再読み込み」を出し、押すと読み直す", async () => {
    const loadLatest = vi
      .fn()
      .mockRejectedValueOnce(new ApiError(500, undefined, "サーバでエラーが発生しました"))
      .mockResolvedValueOnce(detail());
    const onAuthError = vi.fn();
    render(<ChatScreen onSend={vi.fn()} loadLatest={loadLatest} onAuthError={onAuthError} />);

    expect(await screen.findByText("前回の会話を読み込めませんでした")).toBeInTheDocument();
    expect(screen.queryByTestId("empty-ridge")).not.toBeInTheDocument();
    // 空の会話（挨拶・スターター）は出さず、入力欄も押せない（新しい会話を作らせない）。
    expect(screen.queryByText(/鳥海国定公園での一日をいっしょに考えます。/)).not.toBeInTheDocument();
    expect(screen.queryByText("丸池様ってどんなところ？")).not.toBeInTheDocument();
    expect(getChatInput()).toBeDisabled();
    expect(onAuthError).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "再読み込み" }));
    expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent("神秘的な湧水池です。");
    expect(loadLatest).toHaveBeenCalledTimes(2);
    expect(screen.queryByText("前回の会話を読み込めませんでした")).not.toBeInTheDocument();
    expect(getChatInput()).toBeEnabled();
  });
});

describe("ログイン連携（計画2 Task 4・spec §3.3）", () => {
  const USER = { login_id: "K7M2P9QX", display_name: "はるか" };

  it("アカウントのボタンは menu ではなく開閉（aria-expanded / aria-controls）で、Escape で閉じて戻る", () => {
    render(<ChatScreen onSend={vi.fn()} user={USER} onLogout={vi.fn()} />);
    const toggle = screen.getByTestId("chat-user-menu");
    expect(toggle).not.toHaveAttribute("aria-haspopup");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(toggle.getAttribute("aria-controls")).toBe(screen.getByTestId("chat-user-menu-panel").id);
    screen.getByRole("button", { name: "ログアウト" }).focus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("chat-user-menu-panel")).toBeNull();
    expect(document.activeElement).toBe(toggle);
  });

  it("右上にユーザー名と ID を出し、「ログアウト」で onLogout", () => {
    const onLogout = vi.fn();
    render(<ChatScreen onSend={vi.fn()} user={USER} onLogout={onLogout} />);
    // 名前・ID・「ログアウト」は ID のボタン（44px）のメニューの中。
    expect(screen.getByTestId("chat-user-menu")).toHaveClass("min-h-[44px]");
    fireEvent.click(screen.getByTestId("chat-user-menu"));
    const header = screen.getByTestId("chat-user");
    expect(header).toHaveTextContent("はるか");
    expect(header).not.toHaveTextContent("K7M2P9QX");
    // タップ領域は 44px 以上。
    expect(screen.getByRole("button", { name: "ログアウト" })).toHaveClass("min-h-[44px]");
    fireEvent.click(screen.getByRole("button", { name: "ログアウト" }));
    expect(onLogout).toHaveBeenCalledTimes(1);
  });

  it("/chat が 401（AuthError）なら onAuthError を呼び、失敗の吹き出しは出さない", async () => {
    const d = deferredSend();
    const onAuthError = vi.fn();
    render(<ChatScreen onSend={d.onSend} onAuthError={onAuthError} />);
    type("こんにちは");
    fireEvent.click(getChatSend());
    await act(async () => d.reject(new AuthError()));
    expect(onAuthError).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("chat-message-assistant")).not.toBeInTheDocument();
  });

  it("ほかの失敗はこれまでどおり会話の中に出し、onAuthError は呼ばない", async () => {
    const d = deferredSend();
    const onAuthError = vi.fn();
    render(<ChatScreen onSend={d.onSend} onAuthError={onAuthError} />);
    type("こんにちは");
    fireEvent.click(getChatSend());
    await act(async () => d.reject(new ApiError(500, undefined, "サーバでエラーが発生しました")));
    expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent("サーバでエラーが発生しました");
    expect(onAuthError).not.toHaveBeenCalled();
  });

  it("プランの操作（/plan）が 401 なら onAuthError を呼ぶ", async () => {
    const postPlan = vi.fn().mockRejectedValue(new AuthError());
    const onAuthError = vi.fn();
    render(
      <ChatScreen
        onSend={vi.fn()}
        postPlan={postPlan}
        onAuthError={onAuthError}
        loadLatest={vi.fn().mockResolvedValue(
          detail({
            messages: [
              { id: 1, role: "user", content: "今度の日曜、子どもと", created_at: "2026-10-17T01:00:00Z", meta: {} },
              {
                id: 2,
                role: "assistant",
                content: "10月18日の日曜はどうでしょう。",
                created_at: "2026-10-17T01:00:05Z",
                meta: { plan: true },
              },
            ],
            plan: { ...okFixture } as PlanPayload,
            snapshot_id: 1,
          }),
        )}
      />,
    );
    await screen.findByTestId("chat-plan-block");
    rebuildTomorrow();
    await waitFor(() => expect(onAuthError).toHaveBeenCalledTimes(1));
    expect(postPlan).toHaveBeenCalledWith(12, expect.objectContaining({ kind: "set_conditions" }));
    // 「プランを更新できませんでした」の1行は出さない（ログイン画面へ戻すので）。
    expect(screen.queryByText(/プランを更新できませんでした/)).not.toBeInTheDocument();
  });
});

describe("invisible plan updates", () => {
  it.each([
    [false, false],
    [true, false],
    [false, true],
    [true, true],
  ])("plan moves down only with plan changes (wide/reduced=%s, request_message=%s)", async (wide, request) => {
    vi.spyOn(window, "matchMedia").mockImplementation(
      (query) =>
        ({
          matches:
            wide && ["(min-width: 1024px)", "(min-width: 1080px)", "(prefers-reduced-motion: reduce)"].includes(query),
          media: query,
          onchange: null,
          addListener() {},
          removeListener() {},
          dispatchEvent() {
            return true;
          },
          addEventListener() {},
          removeEventListener() {},
        }) as MediaQueryList,
    );
    const scroll = vi.spyOn(Element.prototype, "scrollIntoView");
    const d = deferredSend();
    const restored = detail({ plan: { ...okFixture, can_undo: true } as PlanPayload, snapshot_id: 1 });
    restored.messages.push({ id: 4, role: "assistant", content: "その後の返答", created_at: "", meta: {} });
    const postPlan = vi.fn().mockResolvedValue({
      ...okFixture,
      change_note: "日付を10月25日にしました",
      ...(request ? { request_message: "条件を組み直してください" } : {}),
    });
    render(<ChatScreen onSend={d.onSend} postPlan={postPlan} loadLatest={async () => restored} />);
    const block = () => screen.getByTestId("chat-plan-block");
    await screen.findByTestId("chat-plan-block");
    const follows = (a: Node, b: Node) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    const one = () => {
      expect(screen.getAllByTestId("chat-plan-block")).toHaveLength(1);
      expect(screen.queryByText(/プランを更新しました/)).not.toBeInTheDocument();
    };
    // 質問だけの返答はプランの後ろに続く（時系列）
    one();
    expect(follows(block(), screen.getByText("その後の返答"))).toBe(true);
    expect(scroll).not.toHaveBeenCalled();
    // /plan の操作：見えない印が最下部に足され、プランも最下部へ。上へは戻さない
    expect(screen.queryByTestId("plan-suggestions")).toBeNull();
    expect(screen.queryByTestId("plan-chips")).toBeNull();
    expect(screen.queryByText("次に送る言葉の候補")).toBeNull();
    expect(screen.queryByText("直し方")).toBeNull();
    openConditionRow("date");
    fireEvent.click(screen.getByRole("button", { name: "明日" }));
    fireEvent.click(screen.getByRole("button", { name: "決定" }));
    fireEvent.click(screen.getByTestId("conditions-rebuild"));
    await waitFor(() =>
      request
        ? expect(screen.getByText("条件を組み直してください")).toBeInTheDocument()
        : expect(screen.getAllByTestId("chat-plan-anchor")).toHaveLength(2),
    );
    one();
    expect(follows(screen.getByText("その後の返答"), block())).toBe(true);
    // 視差を減らす設定（wide=true の stub）と、プランの追記（request=false）は scrollIntoView。発話のアンカーは rAF で滑らかに動かす。
    expect(scroll).toHaveBeenCalledTimes(wide || !request ? 1 : 0);
    if (wide || !request)
      expect(scroll.mock.instances[0]).toBe(request ? screen.getByText("条件を組み直してください") : block());
    expect(block()).toHaveStyle({ scrollMarginTop: "68px" });
    for (const marker of screen.getAllByTestId("chat-plan-anchor")) {
      expect(marker).toBeEmptyDOMElement();
      expect(marker).not.toBeVisible();
      expect(marker).toHaveAttribute("aria-hidden", "true");
    }
    // 文で話しかける：プランはその場に残り、発話と返答は下に続く
    type("さらに条件を追加");
    fireEvent.click(getChatSend());
    const user = screen.getAllByTestId("chat-message-user").at(-1)!;
    one();
    expect(follows(block(), user)).toBe(true);
    act(() => d.handlers?.onToken?.("新しい返答"));
    if (wide) expect(screen.getByTestId("chat-streaming")).toBeInTheDocument();
    else expect(screen.queryByTestId("chat-streaming")).toBeNull();
    act(() => d.resolve());
    await screen.findByText("新しい返答");
    one();
    expect(follows(block(), screen.getByText("新しい返答"))).toBe(true);
  });
});

describe("chat and plan serialization", () => {
  it("offers stop and ignores Enter while a plan action is pending", async () => {
    let resolvePlan!: (plan: PlanPayload) => void;
    const postPlan = vi.fn(
      () =>
        new Promise<PlanPayload>((resolve) => {
          resolvePlan = resolve;
        }),
    );
    const onSend = vi.fn();
    render(
      <ChatScreen
        onSend={onSend}
        postPlan={postPlan}
        loadLatest={vi.fn().mockResolvedValue(detail({ plan: { ...okFixture } as PlanPayload, snapshot_id: 1 }))}
      />,
    );
    await screen.findByTestId("chat-plan-block");
    type("次の質問");
    expect(getChatSend()).toBeEnabled();
    rebuildTomorrow();
    expect(postPlan).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("chat-stop")).toBeEnabled();
    fireEvent.keyDown(getChatInput(), { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getAllByTestId("chat-message-user")).toHaveLength(1);
    expect(getChatInput()).toHaveValue("次の質問");
    await act(async () => resolvePlan(okFixture as unknown as PlanPayload));
    expect(getChatSend()).toBeEnabled();
  });
});

describe("chat admission errors", () => {
  it.each([
    ["ja", 503, "switching", "いまモデルを切り替えています。少し待ってからもう一度送ってください。"],
    ["en", 503, "switching", "The model is being switched. Please wait a moment and send again."],
    ["ja", 409, "chat_busy", "前の返答を作っています。少し待ってから送ってください"],
    ["en", 409, "chat_busy", "Still working on the previous reply. Please wait a moment and send again."],
    ["ja", 503, "chat_capacity", "いま混み合っています。少し待ってからもう一度送ってください"],
    ["en", 503, "chat_capacity", "The service is busy right now. Please wait a moment and try again."],
  ] as const)("renders %s HTTP %i %s as one chat line", async (lang, status, code, message) => {
    setCurrentLang(lang);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: code === "switching" ? message : "server detail" }), {
          status,
          headers: { "content-type": "application/json", "X-Error-Code": code },
        }),
      ),
    );
    try {
      render(
        <ChatScreen
          onSend={(text, handlers) => sendChatStream(text, null, handlers)}
          user={{ login_id: "ADMIN001", display_name: "管理", is_admin: true }}
        />,
      );
      const initialModelCalls = vi.mocked(getModel).mock.calls.length;
      type("hello");
      fireEvent.click(getChatSend());
      const messages = await screen.findAllByTestId("chat-message-assistant");
      expect(messages).toHaveLength(1);
      expect(messages[0]).toHaveTextContent(message);
      await waitFor(() =>
        expect(vi.mocked(getModel).mock.calls.length).toBe(initialModelCalls + (code === "switching" ? 1 : 0)),
      );
      expect(getChatInput()).toBeEnabled();
    } finally {
      setCurrentLang("ja");
    }
  });
});

describe("inline sources are hidden (only the collapsed list remains)", () => {
  it.each(["ja", "en"] as const)("hides inline sources in %s and preserves user text", async (lang) => {
    setCurrentLang(lang);
    const text = "記載されています（出典: 06_水環境と湧水.md > 4. 主要湧水地 > 4.3 丸池様）。";
    try {
      render(
        <ChatScreen
          onSend={vi.fn()}
          loadLatest={vi.fn().mockResolvedValue(
            detail({
              messages: [
                { id: 1, role: "user", content: text, created_at: "2026-10-17T01:00:00Z", meta: {} },
                { id: 2, role: "assistant", content: text, created_at: "2026-10-17T01:00:05Z", meta: { plan: false } },
              ],
            }),
          )}
        />,
      );
      const bubble = await screen.findByTestId("chat-message-assistant");
      expect(bubble).not.toHaveTextContent("（出典");
      expect(bubble).toHaveTextContent("記載されています。");
      expect(screen.queryByTestId("chat-end-sources")).toBeNull();
      expect(screen.getByTestId("chat-message-user")).toHaveTextContent(text);
    } finally {
      setCurrentLang("ja");
    }
  });
});

it("hides streaming source tails and completed inline sources", async () => {
  const d = deferredSend();
  render(<ChatScreen onSend={d.onSend} />);
  type("丸池様");
  fireEvent.click(getChatSend());
  act(() => d.handlers?.onToken?.("本文（出典: 06_"));
  await waitFor(() => expect(screen.getByTestId("chat-streaming")).toHaveTextContent("本文"));
  expect(screen.getByTestId("chat-streaming")).not.toHaveTextContent("出典");
  act(() => d.handlers?.onToken?.("水環境と湧水.md > 丸池様）。"));
  await waitFor(() => expect(screen.getByTestId("chat-streaming")).toHaveTextContent("本文。"));
  expect(screen.queryByTestId("chat-end-sources")).toBeNull();
  await act(async () => d.resolve());
  expect(screen.getByTestId("chat-message-assistant")).not.toHaveTextContent("（出典");
});

describe("plan decision event ordering", () => {
  it.each(["before-start", "before-end", "after-end", "end-only"])(
    "attaches decisions %s and retains them on finalization",
    async (order) => {
      const d = deferredSend();
      render(<ChatScreen onSend={d.onSend} />);
      type("プランを組んで");
      fireEvent.click(getChatSend());
      const plan = () => d.handlers?.onPlan?.(okFixture as PlanPayload);
      const start = () => d.handlers?.onToolStart?.({ id: "p", tool: "plan_day", label: "" });
      const end = () =>
        d.handlers?.onToolEnd?.({ id: "p", tool: "plan_day", hit_count: 4, no_hit: false, docs: [], elapsed_ms: 1 });
      act(() => {
        if (order === "before-start" || order === "end-only") plan();
        if (order !== "end-only") start();
        if (order === "before-end") plan();
        end();
        if (order === "after-end") plan();
      });
      expect(screen.queryByTestId("tool-trace-decision")).toBeNull();
      expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(1);
      act(() => d.resolve());
      await waitFor(() => expect(screen.getByTestId("chat-thought").tagName).toBe("DETAILS"));
      expect(screen.queryByTestId("tool-trace-decision")).toBeNull();
      expect(screen.getByTestId("chat-thought").querySelector("summary")).toHaveTextContent("考えた内容");
    },
  );
});

describe("plan decision compatibility", () => {
  it.each(["legacy", "need_date", "need_time", "day_over"] as const)("omits decision rows for %s", async (status) => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("プランを組んで");
    fireEvent.click(getChatSend());
    act(() => {
      d.handlers?.onToolStart?.({ id: "p", tool: "plan_day", label: "" });
      d.handlers?.onPlan?.({
        ...(okFixture as PlanPayload),
        status: status === "legacy" ? "ok" : status,
        decisions: status === "legacy" ? undefined : (okFixture.decisions as PlanPayload["decisions"]),
      });
    });
    expect(screen.queryByTestId("tool-trace-decision")).not.toBeInTheDocument();
    act(() => d.resolve());
    await waitFor(() => expect(screen.getByTestId("chat-thought").tagName).toBe("DETAILS"));
    expect(screen.queryByTestId("tool-trace-decision")).not.toBeInTheDocument();
  });
});

describe("サイドバー", () => {
  const detail = (id: number, content: string, plan: PlanPayload | null = null): ConversationDetail => ({
    conversation: { id, title: content, started_at: "", last_at: "" },
    messages: [{ id, role: "user", content, created_at: "", meta: {} }],
    plan,
    snapshot_id: null,
  });
  const mockLists = () =>
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async (url: string) =>
          new Response(
            JSON.stringify(
              url === "/conversations"
                ? [{ id: 2, title: "別の相談", last_at: "2026-10-22T00:00:00Z", has_plan: false }]
                : [],
            ),
            { status: 200 },
          ),
      ),
    );
  it("引き出しを外側・Escape・会話選択で閉じ、同じ復元経路でメッセージとプランを置き換える", async () => {
    mockLists();
    const onConversation = vi.fn();
    const loadConversation = vi.fn().mockResolvedValue(detail(2, "復元した発話"));
    render(
      <ChatScreen
        onSend={vi.fn()}
        loadLatest={async () => detail(1, "以前の発話", okFixture as PlanPayload)}
        loadConversation={loadConversation}
        onConversation={onConversation}
        onOpenPlans={vi.fn()}
      />,
    );
    await screen.findByText("以前の発話");
    expect(screen.getByTestId("chat-header-actions")).not.toHaveTextContent("登録したプラン");
    fireEvent.click(screen.getByTestId("sidebar-menu"));
    expect(screen.getByRole("dialog", { name: "メニュー" })).toHaveAttribute("aria-modal", "true");
    expect(screen.getByTestId("sidebar-new")).toHaveFocus();
    fireEvent.click(screen.getByTestId("sidebar-drawer"));
    expect(screen.getByTestId("sidebar-menu")).toHaveFocus();
    expect(screen.queryByTestId("sidebar-drawer")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("sidebar-menu"));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("sidebar-drawer")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("sidebar-menu"));
    fireEvent.click(await screen.findByTestId("sidebar-conv-row"));
    expect(await screen.findByText("復元した発話")).toBeInTheDocument();
    expect(screen.queryByText("以前の発話")).not.toBeInTheDocument();
    expect(screen.queryByTestId("plan-summary")).not.toBeInTheDocument();
    expect(screen.queryByTestId("sidebar-drawer")).not.toBeInTheDocument();
    expect(loadConversation).toHaveBeenCalledWith(2);
    expect(onConversation).toHaveBeenLastCalledWith(2);
  });
  it.each([false, true])("項目メニューと改名のEscapeでは引き出しを閉じない（改名=%s）", async (editing) => {
    mockLists();
    render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail(1, "現在の題")} />);
    await screen.findByText("現在の題");
    fireEvent.click(screen.getByTestId("sidebar-menu"));
    fireEvent.click(await screen.findByRole("button", { name: "別の相談 のメニュー" }));
    if (editing) fireEvent.click(screen.getByRole("menuitem", { name: "名前を変更" }));
    fireEvent.keyDown(editing ? screen.getByRole("textbox", { name: "名前を変更" }) : screen.getByRole("menu"), {
      key: "Escape",
    });
    expect(screen.getByTestId("sidebar-drawer")).toBeInTheDocument();
    expect(screen.queryByRole("menu")).toBeNull();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("sidebar-drawer")).toBeNull();
  });
  it("デスクトップは常設で、中央に会話の題を表示", async () => {
    mockLists();
    vi.spyOn(window, "matchMedia").mockImplementation(
      (query) =>
        ({
          matches: ["(min-width: 1024px)", "(min-width: 1080px)"].includes(query),
          media: query,
          addEventListener() {},
          removeEventListener() {},
          onchange: null,
          addListener() {},
          removeListener() {},
          dispatchEvent() {
            return true;
          },
        }) as MediaQueryList,
    );
    render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail(1, "現在の題")} />);
    expect(await screen.findByTestId("sidebar")).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector("header")).toHaveTextContent("現在の題"));
    expect(screen.queryByTestId("sidebar-menu")).not.toBeInTheDocument();
  });
});

it("送信中はサイドバーから切り替えず、完了後の新しい相談で引き出しを閉じる", async () => {
  const d = deferredSend();
  const newConversation = vi.fn().mockResolvedValue({
    conversation: { id: 9, title: "新しい相談", started_at: "", last_at: "" },
    messages: [],
    plan: null,
    snapshot_id: null,
  });
  const loadConversation = vi.fn();
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async (url: string) =>
        new Response(
          JSON.stringify(
            url === "/conversations"
              ? [{ id: 2, title: "過去", last_at: "2026-10-22T00:00:00Z", has_plan: false }]
              : [],
          ),
        ),
    ),
  );
  render(<ChatScreen onSend={d.onSend} newConversation={newConversation} loadConversation={loadConversation} />);
  type("最初の相談");
  fireEvent.click(getChatSend());
  fireEvent.click(screen.getByTestId("sidebar-menu"));
  const row = await screen.findByTestId("sidebar-conv-row");
  fireEvent.click(row);
  fireEvent.click(screen.getByTestId("sidebar-new"));
  expect(row).toBeDisabled();
  expect(loadConversation).not.toHaveBeenCalled();
  expect(newConversation).not.toHaveBeenCalled();
  await act(async () => {
    d.handlers?.onConversation?.(1);
    d.resolve();
  });
  await waitFor(() => expect(screen.getByTestId("sidebar-new")).toBeEnabled());
  fireEvent.click(screen.getByTestId("sidebar-new"));
  await waitFor(() => expect(screen.queryByTestId("sidebar-drawer")).not.toBeInTheDocument());
  expect(newConversation).toHaveBeenCalledTimes(1);
});

function desktopLists() {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query) =>
      ({
        matches: ["(min-width: 1024px)", "(min-width: 1080px)"].includes(query),
        media: query,
        onchange: null,
        addListener() {},
        removeListener() {},
        dispatchEvent() {
          return true;
        },
        addEventListener() {},
        removeEventListener() {},
      }) as MediaQueryList,
  );
  const listConversations = vi
    .fn()
    .mockResolvedValue([{ id: 12, title: "サーバーが決めた題", last_at: "2026-10-22T00:00:00Z", has_plan: true }]);
  const listSaved = vi.fn().mockResolvedValue([]);
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async (url: string) =>
        new Response(
          JSON.stringify(
            await (url === "/conversations" ? listConversations() : url === "/plans/saved" ? listSaved() : []),
          ),
        ),
    ),
  );
  return { listConversations, listSaved };
}
it.each(["success", "error", "cancel"])("最初の発話の %s 後に両一覧を再取得しサーバーの題を使う", async (outcome) => {
  const lists = desktopLists();
  const d = deferredSend();
  render(<ChatScreen onSend={d.onSend} />);
  await waitFor(() => expect(lists.listSaved).toHaveBeenCalledTimes(1));
  type("クライアントの発話");
  fireEvent.click(getChatSend());
  act(() => d.handlers?.onConversation?.(12));
  if (outcome === "cancel") {
    act(() => d.handlers?.onPlan?.(okFixture as PlanPayload));
    fireEvent.click(screen.getByTestId("chat-stop"));
  } else {
    await act(async () => (outcome === "success" ? d.resolve() : d.reject(new Error("offline"))));
  }
  await waitFor(() => expect(lists.listSaved).toHaveBeenCalledTimes(2));
  expect(lists.listConversations).toHaveBeenCalledTimes(2);
  expect(document.querySelector("header")).toHaveTextContent("サーバーが決めた題");
});
it("保存成功後に両一覧を再取得する", async () => {
  const lists = desktopLists();
  const savePlan = vi.fn().mockResolvedValue({ id: 3, duplicate: false });
  render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () => detail({ plan: { ...okFixture, snapshot_id: 42 } as PlanPayload })}
      savePlan={savePlan}
    />,
  );
  await waitFor(() => expect(lists.listSaved).toHaveBeenCalledTimes(1));
  fireEvent.click(await screen.findByRole("button", { name: "このプランを登録" }));
  await waitFor(() => expect(lists.listSaved).toHaveBeenCalledTimes(2));
  expect(lists.listConversations).toHaveBeenCalledTimes(2);
  expect(savePlan).toHaveBeenCalledWith(12, 42);
});
it("新しい相談でも入力中の下書きを保持する", async () => {
  const lists = desktopLists();
  render(<ChatScreen onSend={vi.fn()} newConversation={async () => detail({ messages: [] })} />);
  await waitFor(() => expect(lists.listSaved).toHaveBeenCalledTimes(1));
  type("書きかけ");
  fireEvent.click(screen.getByTestId("sidebar-new"));
  await waitFor(() => expect(getChatInput()).toBeEnabled());
  expect(getChatInput()).toHaveValue("書きかけ");
});
it.each(["new", "row"])("読み込み失敗後も %s から相談を開ける", async (action) => {
  desktopLists();
  const newConversation = vi.fn().mockResolvedValue(detail());
  const loadConversation = vi.fn().mockResolvedValue(detail());
  render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () => {
        throw new Error("offline");
      }}
      newConversation={newConversation}
      loadConversation={loadConversation}
    />,
  );
  await screen.findByTestId("chat-load-failed");
  const button = await screen.findByTestId(action === "new" ? "sidebar-new" : "sidebar-conv-row");
  expect(button).toBeEnabled();
  fireEvent.click(button);
  await waitFor(() => expect(action === "new" ? newConversation : loadConversation).toHaveBeenCalled());
  await waitFor(() => expect(getChatInput()).toBeEnabled());
});
it("再照合に失敗した後の会話切替で前の再照合を再実行しない", async () => {
  desktopLists();
  let reads = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url === "/conversations/12") {
        reads++;
        throw new Error("offline");
      }
      return new Response(
        JSON.stringify(url === "/conversations" ? [{ id: 99, title: "切替先", last_at: "", has_plan: false }] : []),
      );
    }),
  );
  const d = deferredSend();
  const next = detail({
    conversation: { ...detail().conversation, id: 99, title: "切替先" },
    messages: [{ ...detail().messages[0]!, content: "新しい履歴" }],
  });
  render(<ChatScreen onSend={d.onSend} loadConversation={async () => next} />);
  type("古い発話");
  fireEvent.click(getChatSend());
  act(() => d.handlers?.onConversation?.(12));
  fireEvent.click(screen.getByTestId("chat-stop"));
  await screen.findByTestId("chat-load-failed");
  fireEvent.click(await screen.findByTestId("sidebar-conv-row"));
  await screen.findByText("新しい履歴");
  expect(reads).toBe(1);
  expect(screen.getByText("新しい履歴")).toBeInTheDocument();
  expect(screen.queryByText("丸池様ってどんなところ？")).not.toBeInTheDocument();
});
it.each([390, 1280])("%ipx のヘッダーはタイトルの幅を左右の操作領域の残りに制限する", async (width) => {
  desktopLists();
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query) =>
      ({
        matches:
          (width >= 1024 && query === "(min-width: 1024px)") || (width >= 1080 && query === "(min-width: 1080px)"),
        media: query,
        onchange: null,
        addListener() {},
        removeListener() {},
        dispatchEvent() {
          return true;
        },
        addEventListener() {},
        removeEventListener() {},
      }) as MediaQueryList,
  );
  const view = render(
    <ChatScreen
      onSend={vi.fn()}
      user={{ login_id: "ABCDEFGH", display_name: "利用者" }}
      loadLatest={async () => detail({ conversation: { ...detail().conversation, title: "あ".repeat(30) } })}
    />,
  );
  view.container.style.width = `${width}px`;
  await waitFor(() => expect(getChatInput()).toBeEnabled());
  const actions = screen.getByTestId("chat-header-actions");
  const header = actions.parentElement!;
  const title = actions.previousElementSibling!;
  expect(header).toHaveClass("flex");
  expect(title).toHaveClass("flex-1", "min-w-0", "whitespace-nowrap", "truncate");
  expect(actions).toHaveClass("shrink-0");
  expect(actions).not.toHaveClass("absolute");
  expect(header.firstElementChild).toHaveClass("shrink-0");
});

// 稜線はプランだけが復元された場合にも表示しない。
it("プランがあれば空状態の稜線を表示しない", async () => {
  const loadLatest = vi.fn(
    async () =>
      ({
        conversation: { id: 1, title: "相談", created_at: "", updated_at: "" },
        messages: [],
        plan: okFixture as PlanPayload,
      }) as unknown as ConversationDetail,
  );
  render(<ChatScreen onSend={vi.fn()} loadLatest={loadLatest} />);
  await waitFor(() => expect(loadLatest).toHaveBeenCalled());
  await waitFor(() => expect(screen.queryByTestId("empty-ridge")).not.toBeInTheDocument());
});

describe("思考中のブナ", () => {
  it.each(["ja", "en"] as const)("%s: 読み取り・検索・プラン作成の一行を置き換えて散文に畳む", async (lang) => {
    setCurrentLang(lang);
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("相談");
    fireEvent.click(getChatSend());
    const status = screen.getByTestId("chat-thinking").querySelector('[role="status"]');
    expect(status).toHaveAttribute("aria-live", "polite");
    expect(status).toHaveTextContent(lang === "ja" ? "ご要望を読んでいます…" : "Reading your request…");
    expect(screen.getByTestId("chat-thinking")).toContainElement(screen.getByTestId("beech-thinking"));
    act(() => d.handlers?.onToolStart?.({ id: "s", tool: "search_knowledge", label: "", queries: ["丸池様"] }));
    await waitFor(() =>
      expect(status).toHaveTextContent(
        lang === "ja" ? "公園の資料を調べています：丸池様" : "Searching park information",
      ),
    );
    expect(status!.querySelectorAll('[data-testid="chat-thinking-line"]')).toHaveLength(2);
    expect(status).not.toHaveTextContent("✓");
    act(() => d.handlers?.onToolStart?.({ id: "p", tool: "plan_day", label: "" }));
    await waitFor(() =>
      expect(status).toHaveTextContent(lang === "ja" ? "プランを組み立てています" : "Putting your plan together"),
    );
    expect(status!.querySelectorAll('[data-testid="chat-thinking-line"]')).toHaveLength(3);
    await act(async () => {
      d.handlers?.onDone?.(DONE);
      d.resolve();
    });
    const trace = await screen.findByTestId("chat-thought");
    expect(trace?.tagName).toBe("DETAILS");
    expect(trace).not.toHaveAttribute("open");
    expect(trace).toHaveTextContent(lang === "ja" ? "ご要望を読みました" : "Read your request");
    expect(trace.querySelectorAll("p")).toHaveLength(1);
    expect(trace).not.toHaveTextContent("✓");
  });
  it("ツールなしでも最初の本文で読み取りを完了する", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("相談");
    fireEvent.click(getChatSend());
    expect(screen.getByTestId("chat-thinking-line")).toHaveTextContent("ご要望を読んでいます");
    act(() => d.handlers?.onToken?.("こんにちは。"));
    expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(1);
    await act(async () => {
      d.handlers?.onDone?.(DONE);
      d.resolve();
    });
    expect(await screen.findByTestId("chat-thought")).not.toHaveAttribute("open");
  });
  it("ツール状態から本文のバブルへ切り替える", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("相談");
    fireEvent.click(getChatSend());
    expect(screen.getByTestId("chat-thinking")).toHaveTextContent("ご要望を読んでいます…");
    expect(screen.getByTestId("beech-thinking")).toHaveAttribute("data-status", "thinking");
    for (const [tool, status] of [
      ["search_knowledge", "searching", "鳥海の情報を探しています…"],
      ["grep_knowledge", "searching", "鳥海の情報を探しています…"],
      ["plan_day", "organizing", "プランを組み立てています…"],
      ["other", "thinking", "ご要望を読んでいます…"],
    ]) {
      act(() => d.handlers?.onToolStart?.({ id: tool!, tool: tool!, label: "" }));
      expect(screen.getByTestId("beech-thinking")).toHaveAttribute("data-status", status);
      expect(screen.getByTestId("chat-thinking").querySelector('[role="status"]')).toHaveAttribute(
        "aria-live",
        "polite",
      );
    }
    act(() => d.handlers?.onToken?.("湧水池です。"));
    expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(1);
    expect(screen.queryByTestId("chat-streaming")).toBeNull();
    await act(async () => {
      d.handlers?.onDone?.(DONE);
      d.resolve();
    });
    await screen.findByTestId("chat-message-assistant");
    await waitFor(() => expect(screen.queryByTestId("beech-thinking")).not.toBeInTheDocument());
  });
  it("本文なしの完了で閉じ、次のターンは古いイベントを無視する", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("相談");
    fireEvent.click(getChatSend());
    act(() => d.handlers?.onToolStart?.({ id: "p", tool: "plan_day", label: "" }));
    await act(async () => {
      d.handlers?.onDone?.(DONE);
      d.resolve();
    });
    await waitFor(() => expect(screen.queryByTestId("beech-thinking")).not.toBeInTheDocument());
    const old = d.handlers!;
    type("次の相談");
    fireEvent.click(getChatSend());
    expect(d.handlers?.clientTurnId).not.toBe(old.clientTurnId);
    act(() => {
      old.onToolStart?.({ id: "old", tool: "search_knowledge", label: "" });
      old.onToken?.("古い本文");
      old.onDone?.(DONE);
    });
    expect(screen.getByTestId("beech-thinking")).toHaveAttribute("data-status", "thinking");
    expect(screen.queryByTestId("chat-streaming")).not.toBeInTheDocument();
    await act(async () => d.resolve());
  });
  it.each(["stop", "error"])("%s で木を閉じる", async (action) => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("相談");
    fireEvent.click(getChatSend());
    expect(screen.getByTestId("beech-thinking")).toBeInTheDocument();
    if (action === "stop") {
      fireEvent.click(screen.getByRole("button", { name: "止める" }));
      await waitFor(() => expect(screen.queryByTestId("beech-thinking")).not.toBeInTheDocument());
      await act(async () => d.resolve());
    } else {
      await act(async () => d.reject(new Error("offline")));
      await waitFor(() => expect(screen.queryByTestId("beech-thinking")).not.toBeInTheDocument());
    }
  });
});

// 1024px ではサイドバーだけを常設し、行程は重ねて開く。
it("1024px はパネルを出さずプランをオーバーレイで開く", async () => {
  desktopLists();
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query) =>
      ({
        matches: query === "(min-width: 1024px)",
        media: query,
        onchange: null,
        addListener() {},
        removeListener() {},
        dispatchEvent() {
          return true;
        },
        addEventListener() {},
        removeEventListener() {},
      }) as MediaQueryList,
  );
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail({ plan: okFixture as PlanPayload })} />);
  await screen.findByTestId("plan-summary");
  expect(screen.getByTestId("sidebar")).toBeInTheDocument();
  expect(screen.queryByTestId("plan-panel")).not.toBeInTheDocument();
  expect(screen.queryByTestId("plan-reopen")).not.toBeInTheDocument();
  fireEvent.click(screen.getByTestId("plan-summary-open"));
  expect(await screen.findByTestId("plan-overlay")).toBeInTheDocument();
  expect(screen.queryByTestId("plan-panel")).not.toBeInTheDocument();
});

it.each([
  ["ja", "", "送信", "たとえば"],
  ["en", "", "Send", "For example"],
] as const)("%s: 送信は矢印で示し、読み上げ名と最初の質問を保つ", (lang, label, aria, examples) => {
  setCurrentLang(lang);
  const { container } = render(<ChatScreen onSend={deferredSend().onSend} />);
  const button = getChatSend();
  expect(button.textContent).toBe(label);
  expect(button).toHaveAttribute("aria-label", aria);
  expect(button.querySelector("svg")).not.toBeNull();
  expect(screen.getByRole("group", { name: examples })).toHaveClass("starters");
  expect(container.querySelector(".chat-state-dot")).toBeNull();
});

it.each([390, 1280])("%ipx: 思考中は印なしで小さい木を表示する", (width) => {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query) =>
      ({
        matches: width >= 1024 && ["(min-width: 1024px)", "(min-width: 1080px)"].includes(query),
        media: query,
        onchange: null,
        addListener() {},
        removeListener() {},
        dispatchEvent() {
          return true;
        },
        addEventListener() {},
        removeEventListener() {},
      }) as MediaQueryList,
  );
  const d = deferredSend();
  render(<ChatScreen onSend={d.onSend} />);
  type("相談");
  fireEvent.click(getChatSend());
  expect(screen.getByTestId("chat-thinking")).not.toHaveClass("bubble-assistant");
  expect(screen.getByTestId("beech-thinking")).toHaveStyle({ width: "40px", height: "32px" });
});

it.each([true, false, undefined])(
  "保存されたプラン（first_ok=%s）の条件は要約カードの1行だけで、一覧は開くまで出さない",
  async (first_ok) => {
    const plan = { ...okFixture, first_ok } as PlanPayload;
    render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail({ plan })} />);
    const card = await screen.findByTestId("plan-summary");
    expect(within(card).getByTestId("condition-summary")).toHaveAttribute("aria-haspopup", "dialog");
    expect(screen.getAllByTestId("condition-summary")).toHaveLength(1);
    expect(screen.queryByTestId("condition-list")).toBeNull();
    expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
  },
);

it("保存された ok プランの直しの案も既存の QuestionCard の経路で表示する", async () => {
  const plan: PlanPayload = {
    ...okFixture,
    first_ok: false,
    question: {
      kind: "edit",
      key: "edit",
      text: "",
      free_text: false,
      options: [
        { label: "延ばす", action: { kind: "edit", value: "{}" } },
        { label: "このままで", action: { kind: "skip_question", key: "edit" } },
      ],
    },
  } as PlanPayload;
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail({ plan })} />);
  const card = await screen.findByTestId("chat-question");
  expect(card.querySelectorAll("button")).toHaveLength(2);
  expect(card.querySelector(".bubble-assistant")).toBeNull();
  expect(screen.queryByTestId("plan-suggestions")).toBeNull();
});

// Model discovery has independent coverage; preserve chat fetch response sequences.
vi.mock("../src/app/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/app/lib/api")>()),
  getModel: vi.fn().mockResolvedValue({ active: "detailed", switching: false, models: [] }),
}));

it.each([
  ["ja", "質問や相談をどうぞ"],
  ["en", "Ask or plan your day"],
] as const)("狭い幅（max-width: 640px）では 1 行に収まる短い案内文を出す（%s）", async (lang, short) => {
  setCurrentLang(lang);
  const original = window.matchMedia;
  window.matchMedia = (query: string) => ({ ...original(query), matches: query === "(max-width: 640px)" });
  try {
    render(<ChatScreen onSend={vi.fn()} />);
    await waitFor(() => expect(getChatInput()).toHaveAttribute("placeholder", short));
  } finally {
    window.matchMedia = original;
  }
});

it("発話の上限（2000字）: 近づくと残り字数を出し、超えたら送れない", () => {
  render(<ChatScreen onSend={vi.fn()} />);
  type("あ".repeat(1500));
  expect(screen.queryByTestId("chat-count")).toBeNull();
  type("あ".repeat(1900));
  expect(screen.getByTestId("chat-count")).toHaveTextContent("あと100字");
  expect(getChatSend()).toBeEnabled();
  type("あ".repeat(2005));
  expect(screen.getByTestId("chat-count")).toHaveTextContent("5字超えています");
  expect(getChatSend()).toBeDisabled();
});

it("サーバーが長すぎる発話を 413 で断ったら、失敗の吹き出しにせず、文を入力欄に戻して「長すぎます」を出す", async () => {
  const onSend = vi.fn().mockRejectedValue(new ApiError(413, undefined, "サーバの文", "too_long"));
  render(<ChatScreen onSend={onSend} />);
  type("長い相談");
  fireEvent.click(getChatSend());
  expect(await screen.findByTestId("chat-too-long")).toHaveTextContent("長すぎます");
  expect(getChatInput()).toHaveValue("長い相談");
  expect(screen.queryByTestId("chat-message-user")).toBeNull();
  expect(screen.queryByRole("button", { name: "もう一度送る" })).toBeNull();
});

it("長さが原因でない 422（NUL・孤立サロゲートなど）は「長すぎます」にせず、サーバの文を出して、文は入力欄に戻す", async () => {
  const onSend = vi
    .fn()
    .mockRejectedValue(new ApiError(422, undefined, "入力に使えない文字が含まれています", "validation_error"));
  render(<ChatScreen onSend={onSend} />);
  type("相談");
  fireEvent.click(getChatSend());
  expect(await screen.findByTestId("chat-rejected")).toHaveTextContent("入力に使えない文字が含まれています");
  expect(screen.queryByTestId("chat-too-long")).toBeNull();
  expect(getChatInput()).toHaveValue("相談");
  expect(screen.queryByTestId("chat-message-user")).toBeNull();
});

it.each([
  ["完了", false],
  ["エラー", true],
] as const)("応答の%s後、入力欄へフォーカスが戻る", async (_label, fail) => {
  const d = deferredSend();
  render(<ChatScreen onSend={d.onSend} />);
  type("相談");
  fireEvent.click(getChatSend());
  await waitFor(() => expect(getChatInput()).toBeDisabled());
  await act(async () => {
    if (fail) d.reject(new ApiError(0, null, "切れました"));
    else d.resolve();
  });
  await waitFor(() => expect(getChatInput()).not.toBeDisabled());
  expect(document.activeElement).toBe(getChatInput());
});

it("タッチ端末（pointer: coarse）では、ソフトキーボードが開いて応答が隠れるので、フォーカスを戻さない", async () => {
  const original = window.matchMedia;
  window.matchMedia = (q: string) => ({ ...original(q), matches: q === "(pointer: coarse)" });
  try {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);
    type("相談");
    fireEvent.click(getChatSend());
    await waitFor(() => expect(getChatInput()).toBeDisabled());
    await act(async () => d.resolve());
    await waitFor(() => expect(getChatInput()).not.toBeDisabled());
    expect(document.activeElement).not.toBe(getChatInput());
  } finally {
    window.matchMedia = original;
  }
});

it.each([
  ["ja", "例：元滝まで何分？", "例：元滝伏流水までどれくらい歩く？"],
  ["en", "e.g. Mototaki walk?", "For example: How long is the walk to Mototaki Falls?"],
] as const)("狭い幅では、聞く入口の案内文も 1 行に収まる短い文にする（%s）", async (lang, short, long) => {
  setCurrentLang(lang);
  const original = window.matchMedia;
  const asNarrow = (narrow: boolean) => {
    window.matchMedia = (query: string) => ({ ...original(query), matches: narrow && query === "(max-width: 640px)" });
  };
  try {
    for (const [narrow, expected] of [
      [true, short],
      [false, long],
    ] as const) {
      asNarrow(narrow);
      const { unmount } = render(<ChatScreen onSend={vi.fn()} />);
      fireEvent.click(
        await screen.findByRole("button", { name: lang === "ja" ? /鳥海国定公園について聞く/ : /Ask about the park/ }),
      );
      await waitFor(() => expect(getChatInput()).toHaveAttribute("placeholder", expected));
      unmount();
    }
  } finally {
    window.matchMedia = original;
    setCurrentLang("ja");
  }
});

it.each(["ja", "en"] as const)("keeps the streamed no_plan reply instead of the first note (%s)", async (lang) => {
  setCurrentLang(lang);
  const send = deferredSend();
  render(<ChatScreen onSend={send.onSend} />);
  type(lang === "ja" ? "もっとがっつり歩きたい" : "I want a longer walk");
  fireEvent.click(getChatSend());
  const reply =
    lang === "ja"
      ? "山上は冬期閉鎖で組めません。遊佐なら組めます。"
      : "The mountain area is closed for winter. Yuza is available.";
  const plan = {
    ...structuredClone(okFixture),
    status: "no_plan",
    slots: [],
    notes: ["Winter closure note"],
    reply_message: reply,
    chips: [{ id: "other_area", label: "Try Yuza" }],
  } as PlanPayload;
  await act(async () => {
    send.handlers?.onPlan?.(plan);
    send.handlers?.onToken?.(reply);
    send.resolve();
  });
  expect(await screen.findByText(reply)).toBeInTheDocument();
  expect(screen.getByTestId("no-plan-details")).toHaveTextContent("Winter closure note");
  expect(screen.getByRole("button", { name: "Try Yuza" })).toBeInTheDocument();
  setCurrentLang("ja");
});

it.each(["settle", "stop", "reduce"] as const)("計画72: tokenを畳み終わるまで保留し一括表示する (%s)", async (mode) => {
  const d = deferredSend();
  render(<ChatScreen onSend={d.onSend} />);
  vi.useFakeTimers();
  if (mode === "reduce") vi.stubGlobal("matchMedia", () => ({ matches: true }));
  type("相談");
  fireEvent.click(getChatSend());
  act(() => {
    d.handlers?.onToolStart?.({ id: "weather", tool: "weather", label: "" });
    d.handlers?.onToken?.("受信済みの返事全文。");
  });
  if (mode !== "reduce") {
    expect(screen.queryByTestId("chat-streaming")).toBeNull();
    expect(screen.getByTestId("chat-thinking")).toBeInTheDocument();
    if (mode === "stop") await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
    else {
      void act(() => vi.advanceTimersByTime(800));
      expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(2);
      expect(screen.queryByTestId("chat-streaming")).toBeNull();
      void act(() => vi.advanceTimersByTime(1700));
    }
  }
  expect(screen.queryByTestId("chat-thinking")).toBeNull();
  expect(screen.getByTestId(mode === "stop" ? "chat-message-assistant" : "chat-streaming")).toHaveTextContent(
    "受信済みの返事全文。",
  );
  if (mode !== "stop") {
    act(() => d.handlers?.onToken?.("続き。"));
    void act(() => vi.advanceTimersByTime(300));
    expect(screen.getByTestId("chat-streaming")).toHaveTextContent("受信済みの返事全文。続き。");
    await act(async () => d.resolve());
  }
  vi.useRealTimers();
});

it.each([
  ["ja", "途中で止めたので、この返答は会話に残りません"],
  ["en", "You stopped this reply, so it won't be kept in the conversation."],
] as const)("止めて途中までの返答を画面に残すとき、会話に残らないことを注記する (%s)", async (lang, note) => {
  setCurrentLang(lang);
  const d = deferredSend();
  render(<ChatScreen onSend={d.onSend} />);
  vi.useFakeTimers();
  type("相談");
  fireEvent.click(getChatSend());
  act(() => {
    d.handlers?.onToolStart?.({ id: "weather", tool: "weather", label: "" });
    d.handlers?.onToken?.("受信済みの返事全文。");
  });
  await act(async () => fireEvent.click(screen.getByTestId("chat-stop")));
  expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent("受信済みの返事全文。");
  expect(screen.getByTestId("chat-stopped-note")).toHaveTextContent(note);
  vi.useRealTimers();
  setCurrentLang("ja");
});

it("計画72: /planの返事とプランの札を畳み終わるまで保留する", async () => {
  const payload = {
    ...okFixture,
    trace: ["read", "weather", "compose"].map((key) => ({ key })),
    reply_message: "組み直した返事。",
    thought: undefined,
  } as PlanPayload;
  render(
    <ChatScreen
      onSend={vi.fn()}
      postPlan={vi.fn().mockResolvedValue(payload)}
      loadLatest={async () => ({
        conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
        plan: okFixture as PlanPayload,
        snapshot_id: 1,
        messages: [{ id: 1, role: "assistant", content: "前の返事", created_at: "", meta: { plan: true } }],
      })}
    />,
  );
  await screen.findByTestId("condition-summary");
  vi.useFakeTimers();
  rebuildTomorrow();
  await act(async () => {});
  expect(screen.queryByText("組み直した返事。")).toBeNull();
  expect(screen.queryByTestId("plan-summary")).toBeNull();
  expect(screen.getByTestId("chat-thinking")).toBeInTheDocument();
  void act(() => vi.advanceTimersByTime(3400));
  expect(screen.queryByTestId("chat-thinking")).toBeNull();
  expect(screen.getByText("組み直した返事。")).toBeInTheDocument();
  expect(screen.getByTestId("plan-summary")).toBeInTheDocument();
  vi.useRealTimers();
});

it("queue イベントで待機人数を更新し、停止で AbortSignal を中断する", async () => {
  const d = deferredSend();
  render(<ChatScreen onSend={d.onSend} />);
  fireEvent.change(getChatInput(), { target: { value: "丸池様について" } });
  fireEvent.click(getChatSend());
  await waitFor(() => expect(d.handlers).toBeDefined());
  act(() => d.handlers!.onQueue?.(2));
  expect(screen.getByTestId("chat-queue")).toHaveTextContent("順番待ち：あと 2 人");
  act(() => d.handlers!.onQueue?.(1));
  expect(screen.getByTestId("chat-queue")).toHaveTextContent("順番待ち：あと 1 人");
  fireEvent.click(screen.getByTestId("chat-stop"));
  expect(d.handlers!.signal!.aborted).toBe(true);
  await act(async () => d.reject(new DOMException("Aborted", "AbortError")));
});

it.each([390, 1280])("%ipx: プランの入口は操作だけを送り、最初の問いを表示する", async (width) => {
  if (width === 1280) desktopLists();
  const fixture = (await import("./fixtures/plan_need_date.json")).default as unknown as PlanPayload;
  const postPlan = vi.fn().mockResolvedValue({ ...fixture, reply_message: "いつお出かけですか？" });
  const onSend = vi.fn();
  const newConversation = vi.fn().mockResolvedValue({ conversation: { id: 42, title: "" }, messages: [], plan: null });
  const { container } = render(<ChatScreen onSend={onSend} postPlan={postPlan} newConversation={newConversation} />);
  fireEvent.click(screen.getByRole("button", { name: /日帰りプランを組む/ }));
  expect(postPlan).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "おまかせで組む" }));
  expect(await screen.findByText("いつお出かけですか？")).toBeInTheDocument();
  expect(postPlan).toHaveBeenCalledWith(42, { kind: "chip", key: "start_plan" });
  expect(screen.queryByRole("button", { name: /日帰りプランを組む/ })).not.toBeInTheDocument();
  expect(onSend).not.toHaveBeenCalled();
  expect(container.querySelectorAll('[data-testid="chat-message-user"]')).toHaveLength(0);
});

it("新しい相談に戻ると質問モードを終えて2つの入口を表示する", async () => {
  desktopLists();
  render(<ChatScreen onSend={vi.fn()} newConversation={async () => detail({ messages: [] })} />);
  fireEvent.click(screen.getByRole("button", { name: /鳥海国定公園について聞く/ }));
  expect(screen.getByText("今の時期の見どころは？")).toBeInTheDocument();
  fireEvent.click(screen.getByTestId("sidebar-new"));
  await waitFor(() => expect(getChatInput()).toHaveAttribute("placeholder", "質問や、行きたい日の相談をどうぞ"));
  expect(screen.queryByText("今の時期の見どころは？")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /日帰りプランを組む/ })).toBeEnabled();
  expect(screen.getByRole("button", { name: /鳥海国定公園について聞く/ })).toBeEnabled();
});

it("ホームの地図から選んだエリアを開始の1回の操作で送る", async () => {
  const boundary = await import("../../chokai_knowledge/data/area_boundaries.geojson?raw");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => JSON.parse(boundary.default) }));
  const fixture = (await import("./fixtures/plan_need_date.json")).default as unknown as PlanPayload;
  const postPlan = vi.fn().mockResolvedValue(fixture);
  render(
    <ChatScreen
      onSend={vi.fn()}
      postPlan={postPlan}
      newConversation={async () => ({ conversation: { id: 42, title: "" }, messages: [], plan: null }) as never}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: /日帰りプランを組む/ }));
  fireEvent.click(await screen.findByRole("button", { name: /^遊佐.*を選ぶ$/ }));
  fireEvent.click(screen.getByRole("button", { name: "この範囲で組む" }));
  await waitFor(() => expect(postPlan).toHaveBeenCalledWith(42, { kind: "chip", key: "start_plan", areas: ["yuza"] }));
});

it("ホームのエリア地図を閉じてもプランを開始しない", () => {
  const postPlan = vi.fn();
  const newConversation = vi.fn();
  render(<ChatScreen onSend={vi.fn()} postPlan={postPlan} newConversation={newConversation} />);
  fireEvent.click(screen.getByRole("button", { name: /日帰りプランを組む/ }));
  fireEvent.click(screen.getByRole("button", { name: "閉じる" }));
  expect(postPlan).not.toHaveBeenCalled();
  expect(newConversation).not.toHaveBeenCalled();
});
