// ChatScreen の単体テスト（oc2026 test/chatscreen.test.tsx の改修流用）。
// 残した describe: 挨拶／送信→応答／思考中表示／通信失敗の縮退／スクロール制御。
// 削った describe: 履歴復元・スレッド切替・縮退帯・プランカード・嗜好パネル。
// 新規: ツールトレース（FR-1.4）・履歴の全量送信・出典リスト。
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChatScreen } from "../src/app/components/ChatScreen";
import type {
  ChatMessageWire,
  ChatStreamHandlers,
  DonePayload,
} from "../src/app/lib/chat-stream";

const DONE: DonePayload = {
  finish_reason: "stop",
  citations: [],
  tool_calls: 0,
  context_chars_used: 0,
};

/** onSend を捕まえて、テスト側から token/tool_start/tool_end を流せるようにする。 */
function deferredSend() {
  let handlers: ChatStreamHandlers | undefined;
  let history: ChatMessageWire[] | undefined;
  let resolve: ((done: DonePayload) => void) | undefined;
  let reject: ((e: unknown) => void) | undefined;
  const onSend = vi.fn(
    (_text: string, nextHistory: ChatMessageWire[], nextHandlers: ChatStreamHandlers) => {
      handlers = nextHandlers;
      history = nextHistory;
      return new Promise<DonePayload>((res, rej) => {
        resolve = res;
        reject = rej;
      });
    },
  );
  return {
    onSend,
    get handlers() {
      return handlers;
    },
    get history() {
      return history;
    },
    resolve: (done: DonePayload = DONE) => resolve?.(done),
    reject: (e: unknown) => reject?.(e),
  };
}

function type(text: string) {
  fireEvent.change(screen.getByTestId("chat-input"), { target: { value: text } });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("挨拶と入力バー", () => {
  it("会話が無いときシステム名の挨拶とスターターと入力バーを出す", async () => {
    render(<ChatScreen onSend={vi.fn()} />);

    expect(
      await screen.findByText(/ナレッジをもとにお答えします/),
    ).toBeInTheDocument();
    expect(screen.getByText("丸池様ってどんなところ？")).toBeInTheDocument();
    expect(screen.getByTestId("chat-input")).toHaveAttribute(
      "placeholder",
      "鳥海国定公園について質問する",
    );
    // 送信ボタンは未入力では押せない。
    expect(screen.getByTestId("chat-send")).toBeDisabled();
  });
});

describe("送信と応答", () => {
  it("送信するとユーザー発話→思考中→アシスタント応答の順に並ぶ", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("丸池様ってどんなところ？");
    fireEvent.click(screen.getByTestId("chat-send"));

    expect(screen.getByTestId("chat-message-user")).toHaveTextContent(
      "丸池様ってどんなところ？",
    );
    expect(await screen.findByTestId("chat-thinking")).toBeInTheDocument();
    expect(d.onSend).toHaveBeenCalledWith(
      "丸池様ってどんなところ？",
      [],
      expect.any(Object),
      null, // まだプランが無いので plan_state は null
    );
    // 送信済みの入力は消える。挨拶も消える（会話が始まった）。
    expect(screen.getByTestId("chat-input")).toHaveValue("");
    expect(screen.queryByText(/ナレッジをもとにお答えします/)).not.toBeInTheDocument();

    act(() => d.handlers?.onToken?.("神秘的な湧水池です。"));
    act(() => d.resolve());

    expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent(
      "神秘的な湧水池です。",
    );
    await waitFor(() =>
      expect(screen.queryByTestId("chat-thinking")).not.toBeInTheDocument(),
    );
  });

  it("token の進行中バブルを done で確定バブルに差し替える", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("詳しく教えて");
    fireEvent.click(screen.getByTestId("chat-send"));

    act(() => d.handlers?.onToken?.("丸池様は"));
    await waitFor(() =>
      expect(screen.getByTestId("chat-streaming")).toHaveTextContent(/丸池/),
    );

    act(() => d.handlers?.onToken?.("神秘的な湧水池です。"));
    act(() => d.resolve());
    await waitFor(() =>
      expect(screen.queryByTestId("chat-streaming")).not.toBeInTheDocument(),
    );
    // 未表示分が飛ばない（finalize→吐き切りのハンドシェイク）。
    expect(screen.getByTestId("chat-message-assistant")).toHaveTextContent(
      "丸池様は神秘的な湧水池です。",
    );
  });

  it("会話が続くと、それまでの全履歴を送信する（Stage 1 はクライアントが全量送信）", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("丸池様ってどんなところ？");
    fireEvent.click(screen.getByTestId("chat-send"));
    act(() => d.handlers?.onToken?.("神秘的な湧水池です。"));
    act(() => d.resolve());
    await screen.findByTestId("chat-message-assistant");

    type("そこの水はなんで青いの？");
    fireEvent.click(screen.getByTestId("chat-send"));

    await waitFor(() => expect(d.onSend).toHaveBeenCalledTimes(2));
    expect(d.history).toEqual([
      { role: "user", content: "丸池様ってどんなところ？" },
      { role: "assistant", content: "神秘的な湧水池です。" },
    ]);
  });

  it("アシスタント応答の **強調** は <strong> として整形描画される（Md 経由）", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("おすすめは?");
    fireEvent.click(screen.getByTestId("chat-send"));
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
    fireEvent.keyDown(screen.getByTestId("chat-input"), { key: "Enter" });

    expect(onSend).not.toHaveBeenCalled();
  });

  it("IME 変換確定の Enter では送信しない（未変換のかなが飛ばない）", async () => {
    const onSend = vi.fn().mockResolvedValue(DONE);
    render(<ChatScreen onSend={onSend} />);

    const input = screen.getByTestId("chat-input");
    fireEvent.change(input, { target: { value: "まるいけ" } });
    fireEvent.keyDown(input, { key: "Enter", isComposing: true });
    expect(onSend).not.toHaveBeenCalled();

    // 変換が確定した後の Enter は送信する。
    fireEvent.change(input, { target: { value: "丸池様" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSend).toHaveBeenCalledExactlyOnceWith(
      "丸池様",
      [],
      expect.any(Object),
      null,
    );
  });

  it("通信失敗は会話の中に出し（トーストではない）、次の送信を妨げない", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("こんにちは");
    fireEvent.click(screen.getByTestId("chat-send"));
    act(() => d.reject(new Error("サーバに接続できませんでした。")));

    expect(await screen.findByText("サーバに接続できませんでした。")).toBeInTheDocument();
    expect(screen.getByTestId("chat-input")).not.toBeDisabled();
  });

  it("失敗バブルは次ターンの履歴に混ぜない（言っていない台詞にしない）", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("こんにちは");
    fireEvent.click(screen.getByTestId("chat-send"));
    act(() => d.reject(new Error("サーバに接続できませんでした。")));
    await screen.findByText("サーバに接続できませんでした。");

    type("もう一度");
    fireEvent.click(screen.getByTestId("chat-send"));
    await waitFor(() => expect(d.onSend).toHaveBeenCalledTimes(2));
    expect(d.history).toEqual([{ role: "user", content: "こんにちは" }]);
  });
});

describe("ツール実行トレース (FR-1.4)", () => {
  it("tool_start で行が出て、tool_end で完了状態になり、done 後は畳まれて残る", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("丸池様の水はなぜ青いの？");
    fireEvent.click(screen.getByTestId("chat-send"));

    act(() =>
      d.handlers?.onToolStart?.({
        id: "run-1",
        tool: "search_knowledge",
        label: "ナレッジを検索中: 丸池様の水が青い理由",
        queries: ["丸池様の水が青い理由"],
      }),
    );
    const trace = await screen.findByTestId("chat-tool-trace");
    expect(trace).toHaveTextContent("ナレッジを検索中: 丸池様の水が青い理由");
    expect(screen.getByTestId("tool-trace-entry")).toHaveAttribute(
      "data-status",
      "running",
    );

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
    await waitFor(() =>
      expect(screen.getByTestId("tool-trace-entry")).toHaveAttribute(
        "data-status",
        "done",
      ),
    );
    expect(screen.getByTestId("tool-trace-result")).toHaveTextContent("5件");

    // 本文が流れてもトレースは消えない（試行錯誤の可視化）。
    act(() => d.handlers?.onToken?.("水が青いのは"));
    await waitFor(() => expect(screen.getByTestId("chat-streaming")).toBeInTheDocument());
    expect(screen.getByTestId("chat-tool-trace")).toBeInTheDocument();

    // 確定後は <details> で畳んで、そのターンの中に残す。
    act(() => d.resolve());
    await screen.findByTestId("chat-message-assistant");
    const collapsed = screen.getByTestId("chat-tool-trace");
    expect(collapsed.tagName).toBe("DETAILS");
    expect(collapsed).toHaveTextContent("1回調べました");
  });

  it("複数回のツール呼び出しは行として積み上がる（1行上書きにしない）", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("祓川ヒュッテは予約が要りますか？");
    fireEvent.click(screen.getByTestId("chat-send"));

    act(() =>
      d.handlers?.onToolStart?.({
        id: "run-1",
        tool: "search_knowledge",
        label: "ナレッジを検索中: 祓川ヒュッテ 予約",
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

    const entries = await screen.findAllByTestId("tool-trace-entry");
    expect(entries).toHaveLength(2);
    expect(entries[0]).toHaveTextContent("該当なし");
    expect(entries[1]).toHaveTextContent("原文を確認中: 祓川ヒュッテ");
    expect(entries[1]).toHaveAttribute("data-status", "running");
  });
});

describe("出典と予算の注記", () => {
  it("done.citations を折りたたみの出典リストにする", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("丸池様ってどんなところ？");
    fireEvent.click(screen.getByTestId("chat-send"));
    act(() => d.handlers?.onToken?.("（出典: 06編 4.3 丸池様）"));
    act(() =>
      d.resolve({
        ...DONE,
        citations: [
          { doc: "06_水環境と湧水.md", heading_path: ["4. 主要湧水地", "4.3 丸池様"] },
        ],
      }),
    );

    const citations = await screen.findByTestId("chat-citations");
    expect(citations).toHaveTextContent("出典 1件");
    expect(screen.getByTestId("chat-citation")).toHaveTextContent(
      "06編 水環境と湧水 / 4. 主要湧水地 > 4.3 丸池様",
    );
  });

  it("finish_reason=budget のときだけ控えめな注記を出す", async () => {
    const d = deferredSend();
    render(<ChatScreen onSend={d.onSend} />);

    type("鳥海山の全部を教えて");
    fireEvent.click(screen.getByTestId("chat-send"));
    act(() => d.handlers?.onToken?.("ここまでで分かった範囲では"));
    act(() => d.resolve({ ...DONE, finish_reason: "budget" }));

    expect(await screen.findByTestId("chat-budget-note")).toHaveTextContent(
      "検索の上限に達したため",
    );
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
    return vi
      .spyOn(HTMLElement.prototype, "offsetTop", "get")
      .mockImplementation(function (this: HTMLElement) {
        if (this.dataset.testid === "chat-message-user") return 240;
        if (this.dataset.testid === "chat-tail-marker") return 360;
        return 0;
      });
  }

  it("送信時は自分の発話を上端へアンカーし、応答到着では強制スクロールしない", async () => {
    const d = deferredSend();
    const scrollIntoView = vi
      .spyOn(Element.prototype, "scrollIntoView")
      .mockImplementation(() => {});
    render(<ChatScreen onSend={d.onSend} />);
    const offsetTop = stubLayout();

    type("続きを相談したい");
    fireEvent.click(screen.getByTestId("chat-send"));

    // 500(領域) - 68(ヘッダー) - 128(composer 既定) - 120(最終ターン) = 184。
    expect(screen.getByTestId("chat-tail-spacer")).toHaveStyle({ height: "184px" });
    expect(scrollIntoView).toHaveBeenCalledExactlyOnceWith({
      behavior: "smooth",
      block: "start",
    });
    // アンカー先はいま送った発話そのもの（scroll-margin-top でヘッダー分ずらす）。
    expect(scrollIntoView.mock.instances[0]).toBe(
      screen.getByTestId("chat-message-user"),
    );
    expect(screen.getByTestId("chat-message-user")).toHaveStyle({
      scrollMarginTop: "68px",
    });

    // 応答が流れてもスクロールし直さない（発話は上端に留まり、応答が下へ伸びる）。
    act(() => d.handlers?.onToken?.("続きを案内します"));
    act(() => d.resolve());
    await screen.findByText("続きを案内します");
    expect(scrollIntoView).toHaveBeenCalledTimes(1);
    offsetTop.mockRestore();
    scrollIntoView.mockRestore();
  });

  it("prefers-reduced-motion ではアンカーを即時に飛ばす", async () => {
    const d = deferredSend();
    const scrollIntoView = vi
      .spyOn(Element.prototype, "scrollIntoView")
      .mockImplementation(() => {});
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
    fireEvent.click(screen.getByTestId("chat-send"));

    expect(scrollIntoView).toHaveBeenCalledExactlyOnceWith({
      behavior: "auto",
      block: "start",
    });
    offsetTop.mockRestore();
    scrollIntoView.mockRestore();
  });

  it("重なる composer の実高さぶんを下端余白として空け、その分スペーサーを詰める", async () => {
    const d = deferredSend();
    const offsetHeight = vi
      .spyOn(HTMLElement.prototype, "offsetHeight", "get")
      .mockImplementation(function (this: HTMLElement) {
        return this.dataset.testid === "chat-composer-bar" ? 160 : 0;
      });
    render(<ChatScreen onSend={d.onSend} />);
    const offsetTop = stubLayout();

    // 実測 160px ＋ 余白 16px。固定 padding では伸びた入力欄に最終行が隠れる。
    expect(screen.getByTestId("chat-scroll-container")).toHaveStyle({
      paddingBottom: "176px",
    });

    type("入力欄が伸びても隠れない");
    fireEvent.click(screen.getByTestId("chat-send"));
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
    render(<ChatScreen onSend={vi.fn()} />);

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
