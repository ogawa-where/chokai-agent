import { getChatSend } from "./helpers/chat";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { PlanSummaryCard } from "../src/app/components/PlanPanel";
import type { ChatStreamHandlers } from "../src/app/lib/chat-stream";
import type { PlanPayload } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";

vi.mock("../src/app/components/PlanMap", () => ({ default: () => <div /> }));
vi.mock("../src/app/components/BeechThinking", () => ({ BeechThinking: () => <div /> }));
vi.mock("../src/app/lib/conversations", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/app/lib/conversations")>()),
  getProposals: async () => {
    if (failProposals > 0) {
      failProposals--;
      throw new Error("network");
    }
    return [first, second].map((payload, i) => ({ proposal_no: i + 1, snapshot_id: payload.snapshot_id, payload }));
  },
}));
let failProposals = 0;
const first = { ...fixture, proposal_no: 1, proposal_note: "", snapshot_id: 101 } as PlanPayload;
const second = { ...fixture, proposal_no: 2, proposal_note: "車なし", snapshot_id: 102 } as PlanPayload;
afterEach(() => vi.unstubAllGlobals());

it("要約カードに案の番号と短い違いを表示する", () => {
  const open = vi.fn();
  render(<PlanSummaryCard plan={second} onOpen={open} />);
  expect(screen.getByText(/案2 — 車なし/)).toBeInTheDocument();
  fireEvent.click(screen.getByTestId("plan-summary-open"));
  expect(open).toHaveBeenCalledOnce();
});

it("復元した各返答の案を残し、切り替えと過去の案の登録ができる", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("[]", { status: 200 })),
  );
  const save = vi.fn(async () => ({ duplicate: false, id: 1 }));
  const detail = {
    conversation: { id: 10, title: "案の相談", started_at: "2026-11-03", last_at: "2026-11-03" },
    messages: [first, second].map((p, i) => ({
      id: i + 1,
      role: "assistant" as const,
      content: `提案${i + 1}`,
      created_at: "2026-11-03",
      meta: { kind: "plan_reply", plan_payload: p },
    })),
    plan: second,
    snapshot_id: 102,
  };
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail} savePlan={save} />);
  await waitFor(() => expect(screen.getAllByTestId("plan-summary")).toHaveLength(2));
  fireEvent.click(screen.getAllByTestId("plan-summary-open")[0]!);
  const nav = await screen.findByTestId("proposal-navigation");
  // 見出しの右に小さく「案1 ‹ › 比べる 最新へ」（丸いボタンは使わない）
  expect(nav.closest('[data-testid="plan-sheet-header"]')).not.toBeNull();
  expect(within(nav).getByText("案1")).toBeInTheDocument();
  expect(within(nav).getByRole("button", { name: "比べる" })).toHaveClass("plan-text-button");
  expect(within(nav).getByRole("button", { name: "最新へ" })).toHaveClass("plan-text-button");
  expect(nav.querySelector(".plan-chip")).toBeNull();
  // 過去の案には行程の編集メニューがないが登録はできる。
  const overlay = screen.getByTestId("plan-overlay");
  expect(within(overlay).getByTestId("condition-summary").tagName).toBe("P");
  expect(screen.queryByRole("button", { name: "ルートを変更" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "このプランを登録" }));
  await waitFor(() => expect(save).toHaveBeenCalledWith(10, 101));
  fireEvent.click(screen.getByRole("button", { name: "次の案" }));
  expect(within(nav).getByText("案2")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "最新へ" })).toBeNull();
  expect(within(overlay).getByTestId("condition-summary").tagName).toBe("BUTTON");
  fireEvent.click(screen.getByRole("button", { name: "前の案" }));
  fireEvent.click(screen.getByRole("button", { name: "最新へ" }));
  expect(within(nav).getByText("案2")).toBeInTheDocument();
});

it("最新のプランが不成立でも過去の案のカードを開ける", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("[]", { status: 200 })),
  );
  const latest = { ...second, status: "no_plan" as const, snapshot_id: 103, slots: [] };
  render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () => ({
        conversation: { id: 10, title: "案の相談", started_at: "2026-11-03", last_at: "2026-11-03" },
        messages: [
          {
            id: 1,
            role: "assistant",
            content: "最初の案です",
            created_at: "2026-11-03",
            meta: { plan: true, plan_payload: first },
          },
        ],
        plan: latest,
        snapshot_id: 103,
      })}
    />,
  );
  fireEvent.click(await screen.findByTestId("plan-summary-open"));
  expect(await screen.findByTestId("proposal-navigation")).toHaveTextContent("案1");
  expect(screen.getByRole("button", { name: "このプランを登録" })).toBeInTheDocument();
});

it("会話で次の案を受け取っても前のカードを上書きしない", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("[]", { status: 200 })),
  );
  let turn = 0;
  const onSend = vi.fn(async (_text: string, handlers: ChatStreamHandlers) => {
    handlers.onConversation?.(10);
    handlers.onPlan?.([first, second][turn++]!);
    handlers.onToken?.("提案しました");
    return { finish_reason: "stop" as const, citations: [], tool_calls: 0, context_chars_used: 0 };
  });
  render(<ChatScreen onSend={onSend} loadLatest={async () => null} />);
  const input = await screen.findByTestId("chat-input");
  await waitFor(() => expect(input).toBeEnabled());
  for (const text of ["プランを作って", "別の案も見たい"]) {
    fireEvent.change(input, { target: { value: text } });
    fireEvent.click(getChatSend());
    await waitFor(() => expect(input).toBeEnabled());
  }
  await waitFor(() => expect(screen.getAllByTestId("plan-summary")).toHaveLength(2));
  const cards = screen.getAllByTestId("plan-summary");
  expect(cards[0]).toHaveTextContent("案1");
  expect(cards[0]).not.toHaveTextContent("車なし");
  expect(cards[1]).toHaveTextContent("案2 — 車なし");
});

// 案の一覧の取得に失敗したら、黙って「比べる」を消さず、1行と「もう一度」を出す。
it("案の一覧を取れなかったら失敗の1行と「もう一度」を出し、押すと取り直して「比べる」が出る", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("[]", { status: 200 })),
  );
  failProposals = 1;
  render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () => ({
        conversation: { id: 10, title: "案の相談", started_at: "2026-11-03", last_at: "2026-11-03" },
        messages: [first, second].map((p, i) => ({
          id: i + 1,
          role: "assistant" as const,
          content: `提案${i + 1}`,
          created_at: "2026-11-03",
          meta: { kind: "plan_reply", plan_payload: p },
        })),
        plan: second,
        snapshot_id: 102,
      })}
    />,
  );
  fireEvent.click((await screen.findAllByTestId("plan-summary-open"))[0]!);
  const nav = await screen.findByTestId("proposal-navigation");
  expect(await within(nav).findByRole("status")).toHaveTextContent("案の一覧を読み込めませんでした");
  expect(within(nav).queryByRole("button", { name: "比べる" })).toBeNull();
  fireEvent.click(within(nav).getByRole("button", { name: "もう一度" }));
  expect(await within(nav).findByRole("button", { name: "比べる" })).toBeInTheDocument();
  expect(within(nav).queryByRole("status")).toBeNull();
});
