// 本物の LLM での通し確認で見つかった画面の粗。
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";

import { ChatHeader } from "../src/app/components/chat/ChatHeader";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { PlanPanel, type PlanControls } from "../src/app/components/PlanPanel";
import { LangProvider } from "../src/app/lib/i18n";
import type { ConversationDetail } from "../src/app/lib/conversations";
import type { PlanAction, PlanPayload } from "../src/app/lib/plan";
import { planTraceEntries } from "../src/app/lib/toolTrace";
import { openConditionRow } from "./helpers/conditions";
import okFixture from "./fixtures/plan_ok.json";
import needDate from "./fixtures/plan_need_date.json";

beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(vi.fn(() => null) as never);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("1. 登録しました（幅の狭い画面）", () => {
  const controls = (plan: PlanPayload) => ({ plan, busy: false }) as unknown as PlanControls;
  it.each([
    ["ja", "登録しました"],
    ["en", "Saved"],
  ] as const)("%s: 先頭の語を 1 つの塊にして、補足は次の行へ回す", (lang, word) => {
    render(
      <LangProvider initial={lang}>
        <PlanPanel
          controls={controls({ ...okFixture, snapshot_id: 5 } as PlanPayload)}
          onClose={vi.fn()}
          onSave={vi.fn()}
          saveState="saved"
        />
      </LangProvider>,
    );
    const note = screen.getByTestId("plan-save").querySelector("p")!;
    const head = screen.getByText(word);
    expect(head).not.toBe(note);
    expect(head).toHaveClass("whitespace-nowrap");
    expect(note).toHaveClass("flex-wrap");
  });
});

describe("2. 長い呼び名（ヘッダー）", () => {
  const user = {
    login_id: "u",
    display_name: "長い呼び名のテスト🍎🍣ああああああああああああああああああああああああ",
  };
  it("呼び名のボタンは列の幅の中で省略され、右の欄にはみ出さない", () => {
    render(
      <ChatHeader
        desktop
        menuRef={{ current: null }}
        drawerOpen={false}
        onOpenDrawer={vi.fn()}
        conversationTitle="丸池様"
        showPlanReopen={false}
        onReopenPlan={vi.fn()}
        user={user}
        onChangeLang={vi.fn()}
      />,
    );
    const button = screen.getByTestId("chat-user-menu");
    expect(button.className).toContain("truncate");
    // 画面（vw）ではなく列に収める。vw の上限だけだと、右にプランの欄があるとき列より広くなる
    expect(button.className).toMatch(/max-w-\[min\(30vw,\d+rem\)\]/);
    // 操作の領域は縮まない（題が縮む）ので、呼び名の上限が列より狭いことが収まる条件
    expect(screen.getByTestId("chat-header-actions")).toHaveClass("shrink-0");
  });
});

describe("4. ボタンの直後の進行の文", () => {
  const rows = ["weather", "availability", "travel", "lunch", "plan", "compose"].map((key) => ({ key }));
  const text = (action?: PlanAction) => planTraceEntries(rows, action).map((e) => e.planKey ?? e.tool);
  it("昼と関係ない操作（外す・日付・ピン止め）の行は、お昼の段を中立の段にする", () => {
    for (const action of [
      { kind: "remove", activity_id: "ACT-1", reason: "none" },
      { kind: "set_conditions", items: [{ key: "visit_date", value: "2026-12-26" }] },
      { kind: "pin", slot: "morning" },
      { kind: "chip", chip_id: "easier" },
    ] as PlanAction[]) {
      expect(text(action)).not.toContain("lunch");
      expect(text(action)).toContain("edit_plan");
    }
  });
  it("昼の操作と、中身の分からない自由文の直しは、そのまま", () => {
    expect(text({ kind: "set_condition", key: "lunch_position", value: "morning" })).toContain("lunch");
    expect(text({ kind: "edit", value: "お昼を軽くして" })).toContain("lunch");
    expect(text()).toContain("lunch");
  });
  it("画面でボタンを押したあと、進行の文に「お昼の場所を選んでいます」を出さない", async () => {
    const payload = { ...okFixture, trace: rows, reply_message: "組み直した返事。", thought: undefined } as PlanPayload;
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
    const seen = new Set<string>();
    for (let i = 0; i < 160; i++) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(100);
      });
      for (const line of screen.queryAllByTestId("chat-thinking-line")) seen.add(line.textContent ?? "");
    }
    expect(seen.size).toBeGreaterThan(0);
    expect([...seen].join("|")).not.toContain("お昼の場所を選んでいます");
  });
});

describe("3. 送信中の再読み込み", () => {
  const user = { id: 1, role: "user" as const, content: "ご飯はどこで食べる？", created_at: "", meta: {} };
  const conv = (generating: boolean): ConversationDetail => ({
    conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
    messages: [user],
    plan: null,
    snapshot_id: null,
    generating,
  });
  it("生成中として戻り、サーバが生成を止めた（generating が false）と分かったら、中断の表示と再送を出す", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const loadConversation = vi.fn().mockResolvedValueOnce(conv(true)).mockResolvedValue(conv(false));
    render(<ChatScreen onSend={vi.fn()} initialConversationId={12} loadConversation={loadConversation} />);
    expect(await screen.findByText("返答を作っています")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100);
    });
    expect(screen.queryByText("返答を作っています")).toBeNull();
    expect(
      screen.getByText("答えを受け取れませんでした。通信が不安定な可能性があります。もう一度送れます。"),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "もう一度送る" })).toBeInTheDocument();
  });
});

describe("5. slots が空のプラン（日付の確認で need_date になったあと）", () => {
  const card = { ...okFixture, snapshot_id: 5, proposal_no: 1 } as unknown as PlanPayload;
  const history = [
    { id: 1, role: "user" as const, content: "12月26日に丸池様へ", created_at: "", meta: {} },
    {
      id: 2,
      role: "assistant" as const,
      content: "プランを組みました。",
      created_at: "",
      meta: { plan: true, kind: "plan_reply", plan_payload: card },
    },
  ];
  const load = (plan: PlanPayload) => async () => ({
    conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
    plan,
    snapshot_id: 6,
    messages: history,
  });
  it("need_date で slots が空でも崩れず、新しい案のカードを足さず、空のプランの欄も出さない", async () => {
    const empty = { ...needDate, status: "need_date", snapshot_id: 6, slots: [] } as unknown as PlanPayload;
    render(<ChatScreen onSend={vi.fn()} loadLatest={load(empty)} />);
    await screen.findByText("プランを組みました。");
    // 履歴の案 1 のカードだけ（空のプランを案 2 として足さない）
    expect(screen.getAllByTestId("plan-summary")).toHaveLength(1);
    expect(screen.queryByTestId("plan-panel")).toBeNull();
    expect(screen.queryByText(/この部分を表示できませんでした/)).toBeNull();
  });
});

describe("6. 見た目の方針", () => {
  it("px ではなく rem（今回足した指定）", () => {
    const header = readFileSync("src/app/components/chat/ChatHeader.tsx", "utf8");
    expect(header).not.toMatch(/max-w-\[[^\]]*\dpx/);
  });
});

function rebuildTomorrow() {
  openConditionRow("date");
  fireEvent.click(screen.getByRole("button", { name: "明日" }));
  fireEvent.click(screen.getByRole("button", { name: "決定" }));
  fireEvent.click(screen.getByTestId("conditions-rebuild"));
}
