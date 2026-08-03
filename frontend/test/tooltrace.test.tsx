// ToolTrace の表示テスト（FR-1.4 / 06編 §4.3）。ツール名→日本語ラベルの変換が
// フロント側にあること（F6）と、結果要約・畳み表示を固定する。
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ToolTrace, type ToolTraceEntry } from "../src/app/components/ToolTrace";

const searchRunning: ToolTraceEntry = {
  id: "run-1",
  tool: "search_knowledge",
  label: "ナレッジを検索中: 丸池様の水が青い理由",
  queries: ["丸池様の水が青い理由"],
  status: "running",
};

const searchDone: ToolTraceEntry = {
  ...searchRunning,
  id: "run-2",
  status: "done",
  result: {
    id: "run-2",
    tool: "search_knowledge",
    hit_count: 5,
    no_hit: false,
    top_score: 0.91,
    docs: ["06_水環境と湧水.md"],
    elapsed_ms: 240,
  },
};

describe("ToolTrace", () => {
  it("エントリが無ければ何も描かない", () => {
    const { container } = render(<ToolTrace entries={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("search_knowledge は 🔍 とクエリを出す", () => {
    render(<ToolTrace entries={[searchRunning]} />);
    expect(screen.getByTestId("chat-tool-trace")).toHaveTextContent(
      "🔍ナレッジを検索中: 丸池様の水が青い理由",
    );
    expect(screen.getByTestId("tool-trace-entry")).toHaveAttribute(
      "data-status",
      "running",
    );
  });

  it("grep_knowledge は 📖 と pattern を出す", () => {
    render(
      <ToolTrace
        entries={[
          {
            id: "run-3",
            tool: "grep_knowledge",
            label: "表記で検索中: 丸池様",
            pattern: "丸池様",
            status: "running",
          },
        ]}
      />,
    );
    expect(screen.getByTestId("chat-tool-trace")).toHaveTextContent(
      "📖原文を確認中: 丸池様",
    );
  });

  it("完了した検索はヒット件数を、no_hit は「該当なし」を出す", () => {
    render(
      <ToolTrace
        entries={[
          searchDone,
          {
            ...searchRunning,
            id: "run-4",
            status: "done",
            result: {
              id: "run-4",
              tool: "search_knowledge",
              hit_count: 0,
              no_hit: true,
              docs: [],
              elapsed_ms: 100,
            },
          },
        ]}
      />,
    );
    const results = screen.getAllByTestId("tool-trace-result");
    expect(results.map((r) => r.textContent)).toEqual(["5件", "該当なし"]);
  });

  it("grep は total_matches を件数に使い、エイリアス展開を注記する", () => {
    render(
      <ToolTrace
        entries={[
          {
            id: "run-5",
            tool: "grep_knowledge",
            label: "表記で検索中: 滝ノ小屋",
            pattern: "滝ノ小屋",
            status: "done",
            result: {
              id: "run-5",
              tool: "grep_knowledge",
              hit_count: 2,
              no_hit: false,
              docs: ["05_登山.md"],
              total_matches: 7,
              expanded_from: { 入力: "滝ノ小屋", 展開: "滝の小屋" },
              elapsed_ms: 30,
            },
          },
        ]}
      />,
    );
    expect(screen.getByTestId("tool-trace-result")).toHaveTextContent("7件");
    expect(screen.getByTestId("chat-tool-trace")).toHaveTextContent(
      "別称「滝ノ小屋」→「滝の小屋」で再検索",
    );
  });

  it("未知のツールはバックエンドの label をそのまま出す", () => {
    render(
      <ToolTrace
        entries={[{ id: "run-6", tool: "future_tool", label: "調査中", status: "running" }]}
      />,
    );
    expect(screen.getByTestId("chat-tool-trace")).toHaveTextContent("調査中");
  });

  it("collapsed では <details> に畳み、回数をラベルにする", () => {
    render(<ToolTrace entries={[searchDone, searchRunning]} collapsed />);
    const trace = screen.getByTestId("chat-tool-trace");
    expect(trace.tagName).toBe("DETAILS");
    expect(trace.querySelector("summary")).toHaveTextContent("2回調べました");
    // 畳んでいても行は残す（事後に辿れることに価値がある）。
    expect(screen.getAllByTestId("tool-trace-entry")).toHaveLength(2);
  });
});
