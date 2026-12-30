// 1 行の要約 → 条件の一覧 → 選び方。編集・確定・取消と API 操作を確認する。
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ConditionSummary } from "../src/app/components/ConditionList";
import { conditionRow, openConditionList } from "./helpers/conditions";
import { ConditionSheet } from "../src/app/components/ConditionSheet";
import { AREA_IDS } from "../src/app/lib/areas";
import { t } from "../src/app/lib/i18n";
import { Calendar } from "../src/app/components/Calendar";
import { LangProvider } from "../src/app/lib/i18n";
import { postPlan, type PlanPayload } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";

let plan: PlanPayload;
beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2026, 9, 20, 10));
  plan = structuredClone(fixture) as PlanPayload;
  plan.plan_state.conditions.visit_date.value = "2026-10-21";
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
function setup(lang: "ja" | "en" = "ja") {
  const action = vi.fn();
  render(
    <LangProvider initial={lang}>
      <ConditionSummary plan={plan} disabled={false} onAction={action} />
    </LangProvider>,
  );
  return action;
}
function setupWithRerender() {
  const action = vi.fn();
  const view = (p: PlanPayload) => (
    <LangProvider initial="ja">
      <ConditionSummary plan={p} disabled={false} onAction={action} />
    </LangProvider>
  );
  const { rerender } = render(view(plan));
  // 組み直しに成功すると、新しいプランが届く
  return { action, succeed: () => rerender(view({ ...plan })) };
}
function chip(kind: string) {
  openConditionList();
  return conditionRow(kind)!;
}
function open(kind: string) {
  fireEvent.click(chip(kind));
  return screen.getByRole("dialog");
}
function done() {
  fireEvent.click(screen.getByRole("button", { name: /^(決定|Done)$/ }));
}
function rebuild() {
  fireEvent.click(screen.getByTestId("conditions-rebuild"));
}
function apply() {
  done();
  if (screen.queryByTestId("conditions-rebuild")) rebuild();
}
it("一覧は日にち・時間・人数・車・体力・関心の行（出発地があれば出発・到着も）", () => {
  plan.status = "need_time";
  setup();
  const rows = () =>
    Array.from(openConditionList().querySelectorAll<HTMLButtonElement>("button[data-kind]")).map((b) => b.dataset.kind);
  expect(rows()).toEqual(["areas", "date", "time", "party", "car", "effort", "interest"]);
  cleanup();
  plan.plan_state.origin = {
    kind: "station",
    ref: "ORG-0001",
    label: "本荘キャンパス",
    lat: 39.4,
    lon: 140.0,
    status: "confirmed",
    return_trip: true,
  };
  setup();
  expect(rows()).toEqual(["areas", "date", "origin", "time", "party", "car", "effort", "interest"]);
  expect(conditionRow("origin")).toHaveTextContent("本荘キャンパス発着");
});
it("近道とカレンダーから10/25を選び、単一の条件を送る", () => {
  const action = setup();
  open("date");
  for (const name of ["今日", "明日", "今度の土曜", "今度の日曜"])
    expect(screen.getByRole("button", { name })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "10月25日" }));
  apply();
  expect(action).toHaveBeenCalledWith({
    kind: "set_conditions",
    items: [{ key: "visit_date", value: "2026-10-25" }],
  });
});
it("過去と61日目は選べず、月送りができる", () => {
  const select = vi.fn();
  render(<Calendar value="2026-10-21" min="2026-10-20" max="2026-12-19" onSelect={select} />);
  expect(screen.getByRole("button", { name: "10月19日" })).toHaveAttribute("aria-disabled", "true");
  fireEvent.click(screen.getByRole("button", { name: "10月19日" }));
  fireEvent.click(screen.getByRole("button", { name: "次の月" }));
  expect(screen.getByRole("button", { name: "11月1日" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "次の月" }));
  expect(screen.getByRole("button", { name: "12月19日" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "12月20日" })).toBeDisabled();
  expect(select).not.toHaveBeenCalled();
});
// 390px でも日付ボタンは幅・高さとも44px以上（7列×44px＋隙間2px×6＝320px、390pxの画面の余白が35px以内なら収まる）。
it("日付のボタンは各列44px以上・高さ44px以上で、隙間を詰める", () => {
  render(<Calendar value="2026-10-21" min="2026-10-20" max="2026-12-19" onSelect={vi.fn()} />);
  const grid = screen.getByTestId("calendar-grid");
  expect(grid.className).toContain("grid-cols-[repeat(7,minmax(44px,1fr))]");
  expect(grid.className).toContain("gap-0.5");
  const day = screen.getByRole("button", { name: "10月21日" });
  expect(day.className).toMatch(/min-h-11/);
  expect(day.className).toMatch(/min-w-11/);
  expect(7 * 44 + 6 * 2).toBeLessThanOrEqual(390 - 2 * 16);
});
it("出発と終了をまとめる", () => {
  const action = setup();
  open("time");
  fireEvent.click(screen.getByRole("button", { name: "13:00" }));
  fireEvent.click(screen.getByRole("button", { name: "16:00" }));
  apply();
  expect(action).toHaveBeenCalledWith({
    kind: "set_conditions",
    items: [
      { key: "start_time", value: 780 },
      { key: "end_time", value: 960 },
    ],
  });
});
it("4人・未就学・ペットを3件で送る", () => {
  const action = setup();
  open("party");
  fireEvent.click(screen.getByRole("button", { name: "人数を増やす" }));
  fireEvent.click(screen.getByRole("button", { name: "人数を増やす" }));
  fireEvent.click(screen.getByRole("button", { name: "未就学" }));
  fireEvent.click(screen.getByRole("button", { name: "ペット" }));
  apply();
  expect(action).toHaveBeenCalledWith({
    kind: "set_conditions",
    items: [
      { key: "party_size", value: 4 },
      { key: "youngest", value: "preschool" },
      { key: "pets", value: true },
    ],
  });
});
it("推定のままの人数・同行者も、確定すれば送る", () => {
  const action = setup();
  open("party");
  apply();
  expect(action).toHaveBeenCalledTimes(1);
  const items = action.mock.calls[0]![0].items as { key: string }[];
  expect(items.map((i) => i.key)).toEqual(["party_size", "youngest"]);
});
it("人数のチップは同行者の印を名前で出す", () => {
  plan.plan_state.conditions.pets.value = true;
  setup();
  const partyChip = chip("party");
  expect(partyChip).toHaveTextContent("ペット");
  expect(partyChip).not.toHaveTextContent("はい");
});
it.each([
  ["car", "なし", "has_car", false],
  ["effort", "らく", "effort", "easy"],
])("%s は1条件", (icon, choice, key, value) => {
  const action = setup();
  open(String(icon));
  fireEvent.click(screen.getByRole("button", { name: String(choice) }));
  apply();
  expect(action).toHaveBeenCalledWith({ kind: "set_conditions", items: [{ key, value }] });
});
it("関心の追加と中立への解除、苦手をふつうに戻す", () => {
  plan.plan_state.interests = {
    water: { mean: 1, n: 1, status: "confirmed", avoid: false },
    mountain: { mean: -1, n: 1, status: "confirmed", avoid: true },
  };
  const action = setup();
  open("interest");
  fireEvent.click(screen.getByRole("button", { name: /山歩き.*苦手/ }));
  expect(screen.getByRole("button", { name: "山歩き・登山" })).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(screen.getByRole("button", { name: "温泉・ひと休み" }));
  fireEvent.click(screen.getByRole("button", { name: "滝・湧水・海" }));
  apply();
  expect(action.mock.calls[0]![0]).toEqual({
    kind: "set_conditions",
    items: expect.arrayContaining([
      { key: "interest", value: "onsen" },
      { key: "interest", value: "water:neutral" },
      { key: "interest", value: "mountain:neutral" },
    ]),
  });
});
it("閉じる・背景・Esc：選び方の中なら一覧へ戻り、一覧なら閉じて要約へフォーカスを戻す", () => {
  const action = setup();
  const trigger = screen.getByTestId("condition-summary");
  trigger.focus();
  let dialog = open("date");
  expect(dialog).toHaveAttribute("aria-modal", "true");
  fireEvent.keyDown(document, { key: "Tab" });
  const close = screen.getByRole("button", { name: "閉じる" });
  expect(close).toHaveFocus();
  fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
  expect(screen.getByRole("button", { name: "決定" })).toHaveFocus();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByTestId("condition-list")).toBeInTheDocument();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(trigger).toHaveFocus();
  open("date");
  fireEvent.click(screen.getByRole("button", { name: "閉じる" }));
  fireEvent.click(screen.getByRole("button", { name: "閉じる" }));
  dialog = open("date");
  fireEvent.click(dialog.parentElement!);
  fireEvent.click(screen.getByRole("dialog").parentElement!);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(action).not.toHaveBeenCalled();
});
it("一覧で変えずに閉じれば何も送らず、変えて閉じれば下書きを捨てる", () => {
  const action = setup();
  open("car");
  fireEvent.click(screen.getByRole("button", { name: "なし" }));
  done();
  expect(screen.getByTestId("conditions-rebuild")).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "閉じる" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  openConditionList();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
  expect(action).not.toHaveBeenCalled();
});
it("英語のシート", () => {
  setup("en");
  open("party");
  expect(screen.getByRole("dialog", { name: "Party" })).toBeInTheDocument();
  expect(screen.getByRole("group", { name: "Who is coming?" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Done" })).toBeInTheDocument();
});
it("fetchはset_conditionsを一回の要求にする", async () => {
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ plan })));
  vi.stubGlobal("fetch", fetch);
  const action = {
    kind: "set_conditions" as const,
    items: [
      { key: "start_time", value: 780 },
      { key: "end_time", value: 960 },
    ],
  };
  await postPlan(12, action);
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(JSON.parse(fetch.mock.calls[0]![1].body)).toEqual({
    conversation_id: 12,
    action,
  });
});
it("人数の上下限と、無効中のチップ", () => {
  const action = setup();
  open("party");
  for (let n = 0; n < 20; n++) fireEvent.click(screen.getByRole("button", { name: "人数を増やす" }));
  expect(screen.getByRole("button", { name: "人数を増やす" })).toBeDisabled();
  for (let n = 0; n < 20; n++) fireEvent.click(screen.getByRole("button", { name: "人数を減らす" }));
  expect(screen.getByRole("button", { name: "人数を減らす" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "閉じる" }));
  expect(action).not.toHaveBeenCalled();
});
it("再構成後も条件の要約は会話末尾に1つだけ置き、更新の行を隠す", async () => {
  vi.useRealTimers();
  const { ChatScreen } = await import("../src/app/components/ChatScreen");
  const action = vi.fn().mockResolvedValue({ ...plan, change_note: "車なしにしました" });
  render(
    <LangProvider initial="ja">
      <ChatScreen
        onSend={vi.fn()}
        postPlan={action}
        loadLatest={async () => ({
          conversation: {
            id: 12,
            title: "相談",
            started_at: "2026-10-20",
            last_at: "2026-10-20",
          },
          snapshot_id: 1,
          plan,
          messages: [
            {
              id: 1,
              role: "assistant",
              content: "古いプラン",
              created_at: "2026-10-20",
              meta: { plan: true },
            },
            {
              id: 2,
              role: "assistant",
              content: "新しいプラン",
              created_at: "2026-10-20",
              meta: { plan: true },
            },
          ],
        })}
      />
    </LangProvider>,
  );
  await screen.findByTestId("condition-summary");
  expect(screen.getAllByTestId("condition-summary")).toHaveLength(1);
  const block = screen.getByTestId("chat-plan-block");
  expect(
    screen.getByText("新しいプラン").compareDocumentPosition(block) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  open("car");
  fireEvent.click(screen.getByRole("button", { name: "なし" }));
  done();
  expect(action).not.toHaveBeenCalled();
  expect(chip("car")).toHaveTextContent("なし");
  rebuild();
  expect(await screen.findByTestId("chat-plan-anchor")).toBeEmptyDOMElement();
  expect(screen.queryByText(/プランを更新しました/)).not.toBeInTheDocument();
  expect(screen.getAllByTestId("condition-summary")).toHaveLength(1);
  const moved = screen.getByTestId("chat-plan-block");
  expect(
    screen.getByTestId("chat-plan-anchor").compareDocumentPosition(moved) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(screen.getAllByTestId("chat-plan-block")).toHaveLength(1);
  expect(action).toHaveBeenCalledTimes(1);
});
it("処理中は条件の要約を押せない", () => {
  render(
    <LangProvider initial="ja">
      <ConditionSummary plan={plan} disabled onAction={vi.fn()} />
    </LangProvider>,
  );
  expect(screen.getByTestId("condition-summary")).toBeDisabled();
});
it("手入力の時刻と日の入りを送れる", () => {
  const action = setup();
  open("time");
  fireEvent.change(screen.getByLabelText("出発"), { target: { value: "10:30" } });
  fireEvent.click(screen.getByRole("button", { name: "日の入りまで" }));
  apply();
  expect(action).toHaveBeenCalledWith({
    kind: "set_conditions",
    items: [
      { key: "start_time", value: 630 },
      { key: "end_time", value: "sunset" },
    ],
  });
});
it("今日の今からは、確定時の時刻の分に変換する", () => {
  plan.plan_state.conditions.visit_date.value = "2026-10-20";
  const action = setup();
  open("time");
  fireEvent.click(screen.getByRole("button", { name: "今から" }));
  apply();
  expect(action).toHaveBeenCalledWith({
    kind: "set_conditions",
    items: [
      { key: "start_time", value: 600 },
      { key: "end_time", value: "sunset" },
    ],
  });
});
it("英語の行は人数に people、時間は – でつなぐ", () => {
  plan.assumptions = [
    ...plan.assumptions.filter((a) => a.key !== "party_size"),
    { key: "party_size", label: "Party", value_label: "2", inferred: false, options: [] },
    { key: "start_time", label: "Start", value_label: "10:00", inferred: false, options: [] },
    {
      key: "end_time",
      label: "End",
      value_label: "until 16:54 (sunset)",
      inferred: false,
      options: [],
    },
  ];
  setup("en");
  expect(chip("party")).toHaveTextContent("2 people");
  expect(chip("time")).toHaveTextContent(/^Time10:00–16:54$/);
});
it.each(["ja", "en"] as const)("%s: 推定のままの関心も確定すれば送る", (lang) => {
  plan.plan_state.interests = {
    water: { mean: 0.5, n: 1, status: "inferred", avoid: false },
    onsen: { mean: 1, n: 1, status: "confirmed", avoid: false },
  };
  const action = setup(lang);
  open("interest");
  fireEvent.click(screen.getByRole("button", { name: lang === "ja" ? "決定" : "Done" }));
  rebuild();
  expect(action).toHaveBeenCalledWith({
    kind: "set_conditions",
    items: [{ key: "interest", value: "water" }],
  });
});
it("組み直しのあいだは「組み直しています」を出し、終わると消える", async () => {
  vi.useRealTimers();
  const { ChatScreen } = await import("../src/app/components/ChatScreen");
  let finish: (v: PlanPayload) => void = () => {};
  const action = vi.fn().mockImplementation(() => new Promise<PlanPayload>((resolve) => (finish = resolve)));
  render(
    <LangProvider initial="ja">
      <ChatScreen
        onSend={vi.fn()}
        postPlan={action}
        loadLatest={async () => ({
          conversation: { id: 12, title: "相談", started_at: "2026-10-20", last_at: "2026-10-20" },
          snapshot_id: 1,
          plan,
          messages: [{ id: 1, role: "assistant", content: "プラン", created_at: "2026-10-20", meta: { plan: true } }],
        })}
      />
    </LangProvider>,
  );
  await screen.findByTestId("condition-summary");
  expect(screen.queryByTestId("chat-plan-busy")).toBeNull();
  open("car");
  fireEvent.click(screen.getByRole("button", { name: "なし" }));
  apply();
  // 0.3 秒までは出さない（普段の組み直しは 0.2 秒ほどで終わり、ちらつきになる）
  await new Promise((r) => setTimeout(r, 150));
  expect(screen.queryByTestId("chat-plan-busy")).toBeNull();
  expect(await screen.findByTestId("chat-plan-busy")).toHaveTextContent("プランを組み直しています…");
  expect(screen.getByTestId("chat-plan-busy")).toHaveClass("chat-progress");
  const scrolled = vi.spyOn(Element.prototype, "scrollIntoView");
  finish({ ...plan, change_note: "車なしにしました" });
  await screen.findByTestId("chat-plan-anchor");
  expect(screen.queryByText(/プランを更新しました/)).not.toBeInTheDocument();
  const block = screen.getByTestId("chat-plan-block");
  // 出した表示は最短 0.5 秒残してから消す
  expect(screen.getByTestId("chat-plan-busy")).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByTestId("chat-plan-busy")).toBeNull(), {
    timeout: 1500,
  });
  // 移動したプラン本体の先頭をヘッダー下へ送る。
  expect(scrolled).toHaveBeenCalledTimes(1);
  expect(scrolled.mock.instances[0]).toBe(block);
  expect(scrolled.mock.calls[0]![0]).toMatchObject({ behavior: "smooth", block: "start" });
  expect(block.style.scrollMarginTop).not.toBe("");
  expect(block.style.scrollMarginBottom).not.toBe("");
  scrolled.mockRestore();
});
it("en: 組み直し中の文", async () => {
  vi.useRealTimers();
  const { ChatScreen } = await import("../src/app/components/ChatScreen");
  const action = vi.fn().mockImplementation(() => new Promise<PlanPayload>(() => {}));
  render(
    <LangProvider initial="en">
      <ChatScreen
        onSend={vi.fn()}
        postPlan={action}
        loadLatest={async () => ({
          conversation: { id: 12, title: "Chat", started_at: "2026-10-20", last_at: "2026-10-20" },
          snapshot_id: 1,
          plan,
          messages: [{ id: 1, role: "assistant", content: "Plan", created_at: "2026-10-20", meta: { plan: true } }],
        })}
      />
    </LangProvider>,
  );
  await screen.findByTestId("condition-summary");
  open("car");
  fireEvent.click(screen.getByRole("button", { name: "No car" }));
  fireEvent.click(screen.getByRole("button", { name: "Done" }));
  rebuild();
  expect(await screen.findByTestId("chat-plan-busy")).toHaveTextContent("Rebuilding the plan…");
});
it("行の値は短く（日の入りの但し書きと体力の説明を外す）、直し方は条件と重ならないものだけ", async () => {
  setup();
  expect(chip("effort")).toHaveTextContent(/^体力ふつう$/);
  cleanup();
  plan.assumptions = plan.assumptions.map((a) =>
    a.key === "effort"
      ? { ...a, value_label: "Moderate (3–5 h on trails)" }
      : a.key === "end_time"
        ? { ...a, value_label: "16:49（日の入り）まで" }
        : a,
  );
  plan.assumptions.push({
    key: "end_time",
    label: "終了",
    value_label: "16:49（日の入り）まで",
    inferred: false,
    options: [],
  });
  setup();
  // サーバーが組んだ言語の語（Moderate）ではなく、条件の値から画面の言語の語を出す
  expect(chip("effort")).toHaveTextContent(/^体力ふつう$/);
  expect(chip("time")).toHaveTextContent(/16:49$/);
  expect(chip("time")).not.toHaveTextContent("日の入り");
  const { PlanChips } = await import("../src/app/components/PlanPanel");
  render(
    <LangProvider initial="ja">
      <PlanChips plan={plan} disabled={false} onAction={vi.fn()} />
    </LangProvider>,
  );
  const chips = within(screen.getByTestId("plan-chips")).getAllByRole("button");
  expect(chips.map((b) => b.textContent)).toEqual(["ほかの地域で"]);
});

it.each(["sheet", "inline"])("%s: unset date has no selection and cannot be applied", async (mode) => {
  plan.status = "need_date";
  plan.plan_state.conditions.visit_date.value = null;
  const action = vi.fn();
  if (mode === "sheet") {
    render(
      <LangProvider initial="ja">
        <ConditionSummary plan={plan} disabled={false} onAction={action} />
      </LangProvider>,
    );
    open("date");
  } else {
    const { InlineAnswer } = await import("../src/app/components/InlineAnswer");
    render(
      <LangProvider initial="ja">
        <InlineAnswer plan={plan} disabled={false} onAction={action} />
      </LangProvider>,
    );
  }
  expect(screen.getByRole("button", { name: "今日" })).toHaveAttribute("aria-pressed", "false");
  expect(screen.queryAllByRole("button", { pressed: true })).toHaveLength(0);
  expect(screen.getByRole("button", { name: "決定" })).toBeDisabled();
  apply();
  expect(action).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "明日" }));
  expect(screen.getByRole("button", { name: "決定" })).toBeEnabled();
  apply();
  expect(action.mock.calls[0]).toEqual(
    mode === "inline"
      ? [{ kind: "set_condition", key: "visit_date", value: "2026-10-21" }, "10月21日（水）に行きます"]
      : [{ kind: "set_conditions", items: [{ key: "visit_date", value: "2026-10-21" }] }],
  );
});

it.each(["sheet", "inline"])("%s: now is offered only for today's plan date", async (mode) => {
  const { InlineAnswer } = await import("../src/app/components/InlineAnswer");
  for (const [visitDate, planDate, visible] of [
    ["2026-10-21", "2026-10-21", false],
    [null, "2026-10-21", false],
    ["2026-10-20", "2026-10-21", true],
    [null, "2026-10-20", true],
  ] as const) {
    plan.status = "need_time";
    plan.date = planDate;
    plan.plan_state.conditions.visit_date.value = visitDate;
    render(
      <LangProvider initial="ja">
        {mode === "sheet" ? (
          <ConditionSummary plan={plan} disabled={false} onAction={vi.fn()} />
        ) : (
          <InlineAnswer plan={plan} disabled={false} onAction={vi.fn()} />
        )}
      </LangProvider>,
    );
    if (mode === "sheet") open("time");
    expect(Boolean(screen.queryByRole("button", { name: "今から" }))).toBe(visible);
    cleanup();
  }
});

it.each(["ja", "en"] as const)("条件の要約と一覧の行に絵文字を出さない (%s)", (lang) => {
  setup(lang);
  expect(screen.getByTestId("condition-summary").textContent).not.toMatch(/[\u2600-\u27bf\u{1f300}-\u{1faff}]/u);
  for (const button of within(openConditionList()).getAllByRole("button")) {
    expect(button.textContent).not.toMatch(/[\u2600-\u27bf\u{1f300}-\u{1faff}]/u);
    expect(button.getAttribute("aria-label") ?? button.textContent).not.toMatch(/[\u2600-\u27bf\u{1f300}-\u{1faff}]/u);
  }
});

it.each(["ja", "en"] as const)("%s: 一覧は見出しと項目名・値の行", (lang) => {
  plan.assumptions.push({ key: "start_time", label: "開始", value_label: "10:00", inferred: true, options: [] });
  setup(lang);
  const list = openConditionList();
  expect(list.tagName).toBe("UL");
  expect(
    screen.getByRole("dialog", { name: lang === "ja" ? "このプランの条件" : "Conditions for this plan" }),
  ).toBeInTheDocument();
  const buttons = within(list).getAllByRole("button");
  expect(buttons.map((b) => b.dataset.kind)).toEqual(["areas", "date", "time", "party", "car", "effort", "interest"]);
  for (const button of buttons) {
    expect(button).toHaveClass("condition-row");
    expect(button.querySelector(".condition-row-label")?.textContent).toBeTruthy();
    expect(button.querySelector(".condition-row-value")?.textContent).toBeTruthy();
    expect(button.getAttribute("aria-label")).toBeTruthy();
  }
  const labels = ["エリア", "日にち", "時間", "人数", "車", "体力", "関心"];
  if (lang === "ja")
    buttons.forEach((button, i) =>
      expect(button).toHaveAttribute(
        "aria-label",
        `${labels[i]}：${i === 4 ? plan.assumptions.find((a) => a.key === "has_car")!.value_label : button.querySelector(".condition-row-value")!.textContent}`,
      ),
    );
  // 移動手段の行はプラン画面（経路あり）だけ
  expect(screen.queryByRole("radiogroup")).toBeNull();
});
it("空の値は —", () => {
  plan.assumptions = [];
  setup();
  expect(chip("date").querySelector(".condition-row-value")).toHaveTextContent(/^—$/);
  expect(chip("date")).toHaveAttribute("aria-label", "日にち：—");
});

it.each([
  ["ja", "車あり", "あり"],
  ["ja", "車なし", "なし"],
  ["en", "Car available", "available"],
  ["en", "Car unavailable", "unavailable"],
  ["ja", "車", "車"],
  ["en", "Car", "Car"],
  ["ja", "あり（車）", "あり（車）"],
  ["en", "No car", "No car"],
  ["ja", "車   ", "車   "],
] as const)("%s: 行の値の先頭の項目名だけ省き、読み上げは元の値を保つ (%s)", (lang, original, visible) => {
  plan.assumptions = [{ key: "has_car", label: "車", value_label: original, inferred: false, options: [] }];
  setup(lang);
  expect(chip("car").querySelector(".condition-row-value")?.textContent).toBe(visible);
  expect(chip("car")).toHaveAttribute("aria-label", `${lang === "ja" ? "車" : "Car"}：${original}`);
});

it("drafts date and time, reopens with draft, and rebuilds once in order", () => {
  const { action, succeed } = setupWithRerender();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
  open("date");
  fireEvent.click(screen.getByRole("button", { name: "10月25日" }));
  done();
  expect(action).not.toHaveBeenCalled();
  expect(chip("date")).toHaveTextContent("10月25日（日）");
  expect(chip("date")).toHaveAttribute("aria-label", expect.stringContaining("（未反映）"));
  expect(chip("date").querySelector(".condition-row-pending")).not.toBeNull();
  expect(screen.getByTestId("conditions-rebuild")).toBeEnabled();
  open("date");
  expect(screen.getByRole("button", { name: "10月25日" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "10月26日" }));
  done();
  open("time");
  fireEvent.click(screen.getByRole("button", { name: "13:00" }));
  fireEvent.click(screen.getByRole("button", { name: "16:00" }));
  done();
  expect(action).not.toHaveBeenCalled();
  open("time");
  expect(screen.getByLabelText("出発")).toHaveValue("13:00");
  fireEvent.click(screen.getByRole("button", { name: "閉じる" }));
  rebuild();
  expect(action).toHaveBeenCalledExactlyOnceWith({
    kind: "set_conditions",
    items: [
      { key: "visit_date", value: "2026-10-26" },
      { key: "start_time", value: 780 },
      { key: "end_time", value: 960 },
    ],
  });
  // 組み直すとシートは閉じる。開き直すと、結果が届くまで下書きが残っている
  expect(screen.queryByRole("dialog")).toBeNull();
  openConditionList();
  expect(screen.getByTestId("conditions-rebuild")).toBeEnabled();
  succeed();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
  expect(chip("date").querySelector(".condition-row-pending")).toBeNull();
});
it("組み直しに失敗しても下書きと「この条件で組み直す」を残す", () => {
  const { action, succeed } = setupWithRerender();
  open("car");
  fireEvent.click(screen.getByRole("button", { name: "なし" }));
  done();
  rebuild();
  expect(action).toHaveBeenCalledTimes(1);
  // 新しいプランが届かない（失敗）あいだは残り、開き直して押し直せる
  expect(chip("car").querySelector(".condition-row-pending")).not.toBeNull();
  expect(screen.getByTestId("conditions-rebuild")).toBeEnabled();
  rebuild();
  expect(action).toHaveBeenCalledTimes(2);
  succeed();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
});

it("新しいプランが届くと下書きを消す", () => {
  const action = vi.fn();
  const view = (payload: PlanPayload) => (
    <LangProvider initial="ja">
      <ConditionSummary plan={payload} disabled={false} onAction={action} />
    </LangProvider>
  );
  const { rerender } = render(view(plan));
  for (const payload of [{ ...plan }, { ...plan }]) {
    open("car");
    fireEvent.click(screen.getByRole("button", { name: "なし" }));
    done();
    expect(screen.getByTestId("conditions-rebuild")).toBeEnabled();
    rerender(view(payload));
    expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
    expect(chip("car").querySelector(".condition-row-pending")).toBeNull();
  }
  expect(action).not.toHaveBeenCalled();
});

it("interest drafts preserve multiple item semantics and can be reverted", () => {
  plan.plan_state.interests = { water: { mean: 1, n: 1, status: "confirmed", avoid: false } };
  const { action, succeed } = setupWithRerender();
  open("interest");
  fireEvent.click(screen.getByRole("button", { name: "温泉・ひと休み" }));
  fireEvent.click(screen.getByRole("button", { name: "滝・湧水・海" }));
  done();
  expect(chip("interest")).toHaveTextContent("温泉・ひと休み");
  expect(chip("interest")).not.toHaveTextContent("滝・湧水・海");
  open("interest");
  expect(screen.getByRole("button", { name: "温泉・ひと休み" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "滝・湧水・海" })).toHaveAttribute("aria-pressed", "false");
  done();
  rebuild();
  expect(action).toHaveBeenCalledExactlyOnceWith({
    kind: "set_conditions",
    items: [
      { key: "interest", value: "onsen" },
      { key: "interest", value: "water:neutral" },
    ],
  });
  succeed();
  open("interest");
  fireEvent.click(screen.getByRole("button", { name: "温泉・ひと休み" }));
  done();
  open("interest");
  fireEvent.click(screen.getByRole("button", { name: "温泉・ひと休み" }));
  done();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
});

it.each(["ja", "en"] as const)("%s: 1 行の要約は出発地・時間・人数・車・体力（日付は見出しにあるので省く）", (lang) => {
  plan.assumptions = [
    {
      key: "visit_date",
      label: "",
      value_label: lang === "ja" ? "10月29日（木）" : "Thu, Oct 29",
      inferred: false,
      options: [],
    },
    { key: "start_time", label: "", value_label: "9:00", inferred: false, options: [] },
    {
      key: "end_time",
      label: "",
      value_label: lang === "ja" ? "16:34（日の入り）まで" : "until 16:34 (sunset)",
      inferred: false,
      options: [],
    },
    { key: "party_size", label: "", value_label: lang === "ja" ? "1人" : "1", inferred: false, options: [] },
    {
      key: "youngest",
      label: "",
      value_label: lang === "ja" ? "大人だけ" : "Adults only",
      inferred: false,
      options: [],
    },
    {
      key: "effort",
      label: "",
      value_label: lang === "ja" ? "ふつう（山道を3〜5時間）" : "Normal (3–5 h on trails)",
      inferred: false,
      options: [],
    },
  ];
  plan.plan_state.origin = {
    kind: "station",
    ref: "ORG-0001",
    label: "本荘キャンパス",
    lat: 39.4,
    lon: 140.0,
    status: "confirmed",
    return_trip: true,
  };
  plan.plan_state.conditions.has_car.value = true;
  setup(lang);
  const summary = screen.getByTestId("condition-summary");
  expect(summary).toHaveTextContent(
    lang === "ja"
      ? /^本荘キャンパス発・9:00〜16:34・1人・車あり・体力ふつう$/
      : /^From 本荘キャンパス · 9:00–16:34 · 1 person · car · effort: Normal$/,
  );
  expect(summary).toHaveClass("condition-line");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
  fireEvent.click(summary);
  expect(screen.getByTestId("condition-list")).toBeVisible();
  // 変えるまで組み直すボタンは出さない
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
});

it.each([
  ["en", "4人", "4 people"],
  ["ja", "4 people", "4人"],
  ["en", "1人", "1 person"],
] as const)("%s: 別の言語で組んだプランの人数「%s」も画面の言語で出す（%s）", (lang, label, shown) => {
  plan.assumptions = [{ key: "party_size", label: "", value_label: label, inferred: false, options: [] }];
  setup(lang);
  expect(screen.getByTestId("condition-summary")).toHaveTextContent(shown);
  expect(screen.getByTestId("condition-summary")).not.toHaveTextContent(
    label === "4人" || label === "1人" ? "人" : "people",
  );
});

it("onAction が無ければ（過去の案）要約は文だけで押せない", () => {
  render(
    <LangProvider initial="ja">
      <ConditionSummary plan={plan} disabled={false} />
    </LangProvider>,
  );
  expect(screen.getByTestId("condition-summary").tagName).toBe("P");
});

it("出発地の候補は 登山口 → 道の駅 → その他 の順（中島台は登山口に入れない）（研究者 2026-11-01）", async () => {
  const { sortOrigins } = await import("../src/app/lib/sortOrigins");
  const list = [
    { id: "ORG-0006", kind: "michinoeki" },
    { id: "ORG-0003", kind: "facility" },
    { id: "ORG-0013", kind: "trailhead" },
    { id: "ORG-0009", kind: "office" },
    { id: "ORG-0017", kind: "trailhead" },
    { id: "ORG-0014", kind: "trailhead" },
    { id: "ORG-0018", kind: "station" },
    { id: "ORG-0001", kind: "michinoeki" },
  ];
  expect(sortOrigins(list).map((o) => o.id)).toEqual([
    "ORG-0013",
    "ORG-0014",
    "ORG-0006",
    "ORG-0001",
    "ORG-0003",
    "ORG-0017",
    "ORG-0009",
    "ORG-0018",
  ]);
});

it("英語でも人数の増減を操作名で選べる", () => {
  setup("en");
  open("party");
  const increase = screen.getByRole("button", { name: "Increase party size" });
  const decrease = screen.getByRole("button", { name: "Decrease party size" });
  fireEvent.click(increase);
  expect(screen.getAllByText("3 people").length).toBeGreaterThan(0);
  fireEvent.click(decrease);
  // 一覧の行（ja で組んだ「2人」も画面の言語で出す）と数の表示の両方
  expect(screen.getAllByText("2 people").length).toBeGreaterThan(0);
});

it("選択可能な日がない月へは移動できない", () => {
  render(<Calendar value="2026-10-21" min="2026-10-20" max="2027-01-03" onSelect={vi.fn()} />);
  const previous = screen.getByRole("button", { name: "前の月" });
  const next = screen.getByRole("button", { name: "次の月" });
  expect(previous).toBeDisabled();
  fireEvent.click(previous);
  expect(screen.getByRole("button", { name: "10月21日" })).toBeEnabled();
  for (let i = 0; i < 3; i++) fireEvent.click(next);
  expect(screen.getByRole("button", { name: "1月3日" })).toBeEnabled();
  expect(next).toBeDisabled();
  fireEvent.click(next);
  expect(screen.getByRole("button", { name: "1月3日" })).toBeEnabled();
  expect(previous).toBeEnabled();
});

it("エリアは複数選択を下書きに保存し、組み直しで送る", () => {
  plan.areas = [
    { id: "yuza", name: "遊佐" },
    { id: "nikaho_north", name: "仁賀保・金浦" },
  ];
  plan.plan_state.conditions.areas = { value: ["yuza"], status: "confirmed" };
  const action = setup();
  expect(screen.getByTestId("condition-summary")).toHaveTextContent("遊佐");
  open("areas");
  expect(screen.getByRole("button", { name: "遊佐（吹浦・丸池様）" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "仁賀保・金浦" }));
  done();
  expect(action).not.toHaveBeenCalled();
  expect(conditionRow("areas")).toHaveTextContent("仁賀保・金浦");
  rebuild();
  expect(action).toHaveBeenCalledWith({
    kind: "set_conditions",
    items: [{ key: "areas", value: ["yuza", "nikaho_north"] }],
  });
});
it("エリアをおまかせへ戻せる", () => {
  plan.areas = [{ id: "yuza", name: "遊佐" }];
  plan.plan_state.conditions.areas = { value: ["yuza"], status: "confirmed" };
  const action = setup();
  open("areas");
  fireEvent.click(screen.getByRole("button", { name: "おまかせに戻す" }));
  done();
  expect(conditionRow("areas")).toHaveTextContent("おまかせ");
  rebuild();
  expect(action).toHaveBeenCalledWith({ kind: "set_conditions", items: [{ key: "areas", value: [] }] });
});

it("エリア未選択で payload.areas がなくても8チップを表示し、最初の2エリアを送れる", () => {
  delete plan.areas;
  plan.plan_state.conditions.areas = { value: [], status: "default" };
  const action = vi.fn();
  render(
    <LangProvider initial="ja">
      <ConditionSheet kind="areas" plan={plan} disabled={false} onClose={vi.fn()} onAction={action} />
    </LangProvider>,
  );
  const chips = screen.getAllByRole("button", { pressed: false });
  expect(chips.map((chip) => chip.textContent)).toEqual(AREA_IDS.map((id) => t(`area.${id}`)));
  expect(chips).toHaveLength(8);
  fireEvent.click(chips[0]!);
  fireEvent.click(chips[1]!);
  expect(screen.getAllByRole("button", { pressed: true })).toHaveLength(2);
  done();
  expect(action).toHaveBeenCalledWith({
    kind: "set_condition",
    key: "areas",
    value: ["kisakata_nakajimadai", "nikaho_north"],
  });
});

it("payload.areas がない状態から2エリアを選んで組み直せる", () => {
  delete plan.areas;
  delete plan.plan_state.conditions.areas;
  const action = setup();
  open("areas");
  expect(screen.getAllByRole("button", { pressed: false })).toHaveLength(8);
  fireEvent.click(screen.getByRole("button", { name: "象潟・中島台" }));
  fireEvent.click(screen.getByRole("button", { name: "仁賀保・金浦" }));
  done();
  expect(conditionRow("areas")).toHaveTextContent("象潟・中島台");
  expect(conditionRow("areas")).toHaveTextContent("仁賀保・金浦");
  expect(action).not.toHaveBeenCalled();
  rebuild();
  expect(action).toHaveBeenCalledWith({
    kind: "set_conditions",
    items: [{ key: "areas", value: ["kisakata_nakajimadai", "nikaho_north"] }],
  });
});

it("エリアの地図で決めた範囲は下書きになり組み直すと送る", async () => {
  vi.useRealTimers();
  const boundary = await import("../../chokai_knowledge/data/area_boundaries.geojson?raw");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => JSON.parse(boundary.default) }));
  const action = setup();
  open("areas");
  fireEvent.click(screen.getByRole("button", { name: "地図で選ぶ" }));
  fireEvent.click(await screen.findByRole("button", { name: "飛島を選ぶ" }));
  fireEvent.click(screen.getByRole("button", { name: "この範囲で組む" }));
  expect(action).not.toHaveBeenCalled();
  done();
  rebuild();
  expect(action).toHaveBeenCalledWith({ kind: "set_conditions", items: [{ key: "areas", value: ["tobishima"] }] });
});

it.each(["ja", "en"] as const)("伝えた好みの行 (%s)", (lang) => {
  plan.plan_state.preferences = ["quiet", "less_walking"];
  setup(lang);
  openConditionList();
  const row = screen.getByTestId("condition-preferences");
  expect(row.textContent).toContain(lang === "ja" ? "伝えた好み" : "Your preferences");
  expect(row.textContent).toContain(lang === "ja" ? "静かに過ごしたい" : "A quieter day");
  expect(row.textContent).toContain(lang === "ja" ? "歩きは少なめ" : "Less walking");
});

it("好みが空なら行を出さない", () => {
  setup();
  openConditionList();
  expect(screen.queryByTestId("condition-preferences")).toBeNull();
});

it("英語の出発・到着の行は、読み上げに項目名を二重に付けない", () => {
  plan.plan_state.origin = {
    kind: "station",
    ref: "ORG-0001",
    label: "本荘キャンパス",
    lat: 39.4,
    lon: 140.0,
    status: "confirmed",
    return_trip: true,
  };
  setup("en");
  openConditionList();
  const label = conditionRow("origin")!.getAttribute("aria-label")!;
  expect(label.startsWith("Start & finish：")).toBe(true);
  expect(label.match(/Start & finish/g)).toHaveLength(1);
});

it("カレンダーの日付ボタンの読み上げは画面の言語の日付（ISO 形式にしない）", () => {
  for (const [lang, name] of [
    ["ja", "12月1日"],
    ["en", "December 1"],
  ] as const) {
    const { unmount } = render(
      <LangProvider initial={lang}>
        <Calendar value="2026-12-01" min="2026-11-20" max="2026-12-20" onSelect={() => {}} />
      </LangProvider>,
    );
    expect(screen.getByRole("button", { name })).toBeInTheDocument();
    unmount();
  }
});
