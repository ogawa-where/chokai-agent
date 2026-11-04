// 設計書 2026-10-20 計画11：シートの編集・確定・取消と API 操作を確認する。
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ConditionChips } from "../src/app/components/ConditionChips";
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
      <ConditionChips plan={plan} disabled={false} onAction={action} />
    </LangProvider>,
  );
  return action;
}
function setupWithRerender() {
  const action = vi.fn();
  const view = (p: PlanPayload) => <LangProvider initial="ja"><ConditionChips plan={p} disabled={false} onAction={action} /></LangProvider>;
  const { rerender } = render(view(plan));
  // 組み直しに成功すると、新しいプランが届く
  return { action, succeed: () => rerender(view({ ...plan })) };
}
function chip(kind: string) {
  return screen.getByTestId("condition-chips").querySelector<HTMLButtonElement>(`button[data-kind="${kind}"]`)!;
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
  if (!screen.queryByRole("dialog") && screen.queryByTestId("conditions-rebuild")) rebuild();
}
it("6つの条件を同じ見た目で表示し、need_time は先頭にする", () => {
  plan.status = "need_time";
  setup();
  const chips = within(screen.getByRole("group")).getAllByRole("button");
  expect(chips).toHaveLength(6);
  expect(chips[0]).toHaveAttribute("data-kind", "time");
  for (const button of chips) expect(button).not.toHaveAttribute("data-estimated");
});
it("need_date は日付を先頭で強調する", () => {
  plan.status = "need_date";
  setup();
  expect(within(screen.getByRole("group")).getAllByRole("button")[0]).toHaveAttribute(
    "data-kind", "date",
  );
  expect(chip("date")).toHaveClass("font-bold");
});
it("近道とカレンダーから10/25を選び、単一の条件を送る", () => {
  const action = setup();
  open("date");
  for (const name of ["今日", "明日", "今度の土曜", "今度の日曜"])
    expect(screen.getByRole("button", { name })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "2026-10-25" }));
  apply();
  expect(action).toHaveBeenCalledWith({
    kind: "set_conditions",
    items: [{ key: "visit_date", value: "2026-10-25" }],
  });
});
it("過去と61日目は選べず、月送りができる", () => {
  const select = vi.fn();
  render(
    <Calendar value="2026-10-21" min="2026-10-20" max="2026-12-19" onSelect={select} />,
  );
  expect(screen.getByRole("button", { name: "2026-10-19" })).toHaveAttribute(
    "aria-disabled",
    "true",
  );
  fireEvent.click(screen.getByRole("button", { name: "2026-10-19" }));
  fireEvent.click(screen.getByRole("button", { name: "次の月" }));
  expect(screen.getByRole("button", { name: "2026-11-01" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "次の月" }));
  expect(screen.getByRole("button", { name: "2026-12-19" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "2026-12-20" })).toBeDisabled();
  expect(select).not.toHaveBeenCalled();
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
  fireEvent.click(screen.getByRole("button", { name: "＋" }));
  fireEvent.click(screen.getByRole("button", { name: "＋" }));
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
  const items = action.mock.calls[0][0].items as { key: string }[];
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
it("関心の追加と中立への解除、苦手の無効化", () => {
  plan.plan_state.interests = {
    water: { mean: 1, n: 1, status: "confirmed", avoid: false },
    mountain: { mean: -1, n: 1, status: "confirmed", avoid: true },
  };
  const action = setup();
  open("interest");
  expect(screen.getByRole("button", { name: /山歩き.*苦手/ })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "温泉・ひと休み" }));
  fireEvent.click(screen.getByRole("button", { name: "滝・湧水・海" }));
  apply();
  expect(action.mock.calls[0][0]).toEqual({
    kind: "set_conditions",
    items: expect.arrayContaining([
      { key: "interest", value: "onsen" },
      { key: "interest", value: "water:neutral" },
    ]),
  });
});
it("閉じる・背景・Escで取消し、フォーカスを戻す", () => {
  const action = setup();
  const trigger = chip("date");
  trigger.focus();
  let dialog = open("date");
  expect(dialog).toHaveAttribute("aria-modal", "true");
  fireEvent.keyDown(document, { key: "Tab" });
  const close = screen.getByRole("button", { name: "閉じる" });
  expect(close).toHaveFocus();
  fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
  expect(screen.getByRole("button", { name: "決定" })).toHaveFocus();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(trigger).toHaveFocus();
  open("date");
  fireEvent.click(screen.getByRole("button", { name: "閉じる" }));
  dialog = open("date");
  fireEvent.click(dialog.parentElement!);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(action).not.toHaveBeenCalled();
});
it("英語のシート", () => {
  setup("en");
  open("party");
  expect(screen.getByRole("dialog", { name: "Who is coming?" })).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "Done" }),
  ).toBeInTheDocument();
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
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({
    conversation_id: 12,
    action,
  });
});
it("人数の上下限と、無効中のチップ", () => {
  const action = setup();
  open("party");
  for (let n = 0; n < 6; n++) fireEvent.click(screen.getByRole("button", { name: "＋" }));
  expect(screen.getByRole("button", { name: "＋" })).toBeDisabled();
  for (let n = 0; n < 6; n++) fireEvent.click(screen.getByRole("button", { name: "−" }));
  expect(screen.getByRole("button", { name: "−" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "閉じる" }));
  expect(action).not.toHaveBeenCalled();
});
it("再構成後も条件チップは会話末尾に1つだけ置き、更新の行を隠す", async () => {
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
  await screen.findByTestId("condition-chips");
  expect(screen.getAllByTestId("condition-chips")).toHaveLength(1);
  const block = screen.getByTestId("chat-plan-block");
  expect(screen.getByText("新しいプラン").compareDocumentPosition(block) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  open("car");
  fireEvent.click(screen.getByRole("button", { name: "なし" }));
  done();
  expect(action).not.toHaveBeenCalled();
  expect(chip("car")).toHaveTextContent("なし");
  rebuild();
  expect(await screen.findByTestId("chat-plan-anchor")).toBeEmptyDOMElement();
    expect(screen.queryByText(/プランを更新しました/)).not.toBeInTheDocument();
  expect(screen.getAllByTestId("condition-chips")).toHaveLength(1);
  const moved = screen.getByTestId("chat-plan-block");
  expect(screen.getByTestId("chat-plan-anchor").compareDocumentPosition(moved) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getAllByTestId("chat-plan-block")).toHaveLength(1);
  expect(action).toHaveBeenCalledTimes(1);
});
it("処理中は全ての条件チップを無効にする", () => {
  render(
    <LangProvider initial="ja">
      <ConditionChips plan={plan} disabled onAction={vi.fn()} />
    </LangProvider>,
  );
  for (const chip of within(screen.getByRole("group")).getAllByRole("button"))
    expect(chip).toBeDisabled();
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
it("英語のチップは人数に people、時間は – でつなぐ", () => {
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
  expect(chip("time")).toHaveTextContent(/^Time10:00 – 16:54$/);
});
it.each(["ja", "en"] as const)("%s: 推定のままの関心も確定すれば送る", (lang) => {
  plan.plan_state.interests = {
    water: { mean: 0.5, n: 1, status: "inferred", avoid: false },
    onsen: { mean: 1, n: 1, status: "confirmed", avoid: false },
  };
  const action = setup(lang);
  open("interest");
  fireEvent.click(
    screen.getByRole("button", { name: lang === "ja" ? "決定" : "Done" }),
  );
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
  const action = vi.fn().mockImplementation(
    () => new Promise<PlanPayload>((resolve) => (finish = resolve)),
  );
  render(
    <LangProvider initial="ja">
      <ChatScreen
        onSend={vi.fn()}
        postPlan={action}
        loadLatest={async () => ({
          conversation: { id: 12, title: "相談", started_at: "2026-10-20", last_at: "2026-10-20" },
          snapshot_id: 1,
          plan,
          messages: [
            { id: 1, role: "assistant", content: "プラン", created_at: "2026-10-20", meta: { plan: true } },
          ],
        })}
      />
    </LangProvider>,
  );
  await screen.findByTestId("condition-chips");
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
  expect(scrolled.mock.calls[0][0]).toMatchObject({ behavior: "smooth", block: "start" });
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
          messages: [
            { id: 1, role: "assistant", content: "Plan", created_at: "2026-10-20", meta: { plan: true } },
          ],
        })}
      />
    </LangProvider>,
  );
  await screen.findByTestId("condition-chips");
  open("car");
  fireEvent.click(screen.getByRole("button", { name: "No car" }));
  fireEvent.click(screen.getByRole("button", { name: "Done" }));
  rebuild();
  expect(await screen.findByTestId("chat-plan-busy")).toHaveTextContent("Rebuilding the plan…");
});
it("チップの値は短く（日の入りの但し書きと体力の説明を外す）、直し方は条件と重ならないものだけ", async () => {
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
  expect(chip("effort")).toHaveTextContent(/^体力Moderate$/);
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
    render(<LangProvider initial="ja"><ConditionChips plan={plan} disabled={false} onAction={action} /></LangProvider>);
    open("date");
  } else {
    const { InlineAnswer } = await import("../src/app/components/InlineAnswer");
    render(<LangProvider initial="ja"><InlineAnswer plan={plan} disabled={false} onAction={action} /></LangProvider>);
  }
  expect(screen.getByRole("button", { name: "今日" })).toHaveAttribute("aria-pressed", "false");
  expect(screen.queryAllByRole("button", { pressed: true })).toHaveLength(0);
  expect(screen.getByRole("button", { name: "決定" })).toBeDisabled();
  apply();
  expect(action).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "明日" }));
  expect(screen.getByRole("button", { name: "決定" })).toBeEnabled();
  apply();
  expect(action.mock.calls[0]).toEqual(mode === "inline" ? [{ kind: "set_condition", key: "visit_date", value: "2026-10-21" }, "10月21日（水）に行きます"] : [{ kind: "set_conditions", items: [{ key: "visit_date", value: "2026-10-21" }] }]);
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
    render(<LangProvider initial="ja">{mode === "sheet"
      ? <ConditionChips plan={plan} disabled={false} onAction={vi.fn()} />
      : <InlineAnswer plan={plan} disabled={false} onAction={vi.fn()} />}</LangProvider>);
    if (mode === "sheet") open("time");
    expect(Boolean(screen.queryByRole("button", { name: "今から" }))).toBe(visible);
    cleanup();
  }
});

it.each(["ja", "en"] as const)("条件チップの本文とラベルに絵文字を出さない (%s)", (lang) => {
  setup(lang);
  for (const button of within(screen.getByTestId("condition-chips")).getAllByRole("button")) {
    expect(button.textContent).not.toMatch(/[\u2600-\u27bf\u{1f300}-\u{1faff}]/u);
    expect((button.getAttribute("aria-label") ?? button.textContent)).not.toMatch(/[\u2600-\u27bf\u{1f300}-\u{1faff}]/u);
  }
});

it.each(["ja", "en"] as const)("%s: 条件は見出しと6つの項目名・値のチップ", (lang) => {
  plan.assumptions.push({ key: "start_time", label: "開始", value_label: "10:00", inferred: true, options: [] });
  setup(lang);
  const group = screen.getByRole("group");
  expect(group.tagName).toBe("DIV");
  expect(group).toHaveClass("condition-pills");
  const buttons = within(group).getAllByRole("button");
  expect(buttons.map(b => b.dataset.kind)).toEqual(["date", "time", "party", "car", "effort", "interest"]);
  expect(buttons).toHaveLength(6);
  for (const button of buttons) {
    expect(button).toHaveClass("condition-pill");
    expect(button.querySelector(".condition-pill-label")?.textContent).toBeTruthy();
    const value = button.querySelector(".condition-pill-value")?.textContent;
    expect(value).toBeTruthy();
    expect(button.getAttribute("aria-label")).toBeTruthy();
    expect(button).not.toHaveAttribute("data-estimated");
  }
  expect(group.querySelector(".condition-separator")).toBeNull();
  expect(group.querySelector(".condition-estimated")).toBeNull();
  expect(screen.getByText(lang === "ja" ? "このプランの条件" : "Conditions for this plan")).toHaveClass("conditions-heading");
  const labels = ["いつ行きますか？", "時間を選ぶ", "だれと行きますか？", "車", "体力", "関心"];
  if (lang === "ja") buttons.forEach((button, i) => expect(button).toHaveAttribute("aria-label", `${labels[i]}：${i === 3 ? plan.assumptions.find(a => a.key === "has_car")!.value_label : button.querySelector(".condition-pill-value")!.textContent}`));
});
it("空の値は項目名だけを表示する", () => {
  plan.assumptions = [];
  setup();
  expect(chip("date")).toHaveTextContent(/^日にち$/);
  expect(chip("date").querySelector(".condition-pill-value")).toBeNull();
  expect(chip("date")).toHaveAttribute("aria-label", "いつ行きますか？");
});

it.each([
  ["ja", "車あり", "あり"], ["ja", "車なし", "なし"],
  ["en", "Car available", "available"], ["en", "Car unavailable", "unavailable"],
  ["ja", "車", "車"], ["en", "Car", "Car"],
  ["ja", "あり（車）", "あり（車）"], ["en", "No car", "No car"],
  ["ja", "車   ", "車   "],
] as const)("%s: チップの先頭の項目名だけ省き、読み上げは元の値を保つ (%s)", (lang, original, visible) => {
  plan.assumptions = [{ key: "has_car", label: "車", value_label: original, inferred: false, options: [] }];
  setup(lang);
  expect(chip("car").querySelector(".condition-pill-value")?.textContent).toBe(visible);
  expect(chip("car")).toHaveAttribute("aria-label", `${lang === "ja" ? "車" : "Car"}：${original}`);
});

it("drafts date and time, reopens with draft, and rebuilds once in order", () => {
  const { action, succeed } = setupWithRerender();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
  open("date");
  fireEvent.click(screen.getByRole("button", { name: "2026-10-25" }));
  done();
  expect(action).not.toHaveBeenCalled();
  expect(chip("date")).toHaveTextContent("10月25日（日）");
  expect(chip("date")).toHaveAttribute("aria-label", expect.stringContaining("（未反映）"));
  expect(chip("date")).toHaveClass("condition-pill-pending");
  expect(screen.getByTestId("conditions-rebuild")).toBeEnabled();
  open("date");
  expect(screen.getByRole("button", { name: "2026-10-25" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "2026-10-26" }));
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
  expect(action).toHaveBeenCalledExactlyOnceWith({ kind: "set_conditions", items: [
    { key: "visit_date", value: "2026-10-26" },
    { key: "start_time", value: 780 }, { key: "end_time", value: 960 },
  ] });
  expect(screen.getByTestId("conditions-rebuild")).toBeEnabled();
  succeed();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
  expect(chip("date")).not.toHaveClass("condition-pill-pending");
});
it("組み直しに失敗しても下書きと「この条件で組み直す」を残す", () => {
  const { action, succeed } = setupWithRerender();
  open("car");
  fireEvent.click(screen.getByRole("button", { name: "なし" }));
  done();
  rebuild();
  expect(action).toHaveBeenCalledTimes(1);
  // 新しいプランが届かない（失敗）あいだは残り、押し直せる
  expect(chip("car")).toHaveClass("condition-pill-pending");
  expect(screen.getByTestId("conditions-rebuild")).toBeEnabled();
  rebuild();
  expect(action).toHaveBeenCalledTimes(2);
  succeed();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
});

it("clears pending edits for a new payload, conversation, or undo reset", () => {
  const action = vi.fn();
  const view = (payload: PlanPayload, resetKey: string) => <LangProvider initial="ja"><ConditionChips plan={payload} resetKey={resetKey} disabled={false} onAction={action} /></LangProvider>;
  const { rerender } = render(view(plan, "12:0"));
  for (const [payload, resetKey] of [[{ ...plan }, "12:0"], [plan, "13:0"], [plan, "13:1"]] as const) {
    open("car");
    fireEvent.click(screen.getByRole("button", { name: "なし" }));
    done();
    expect(screen.getByTestId("conditions-rebuild")).toBeEnabled();
    rerender(view(payload, resetKey));
    expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
    expect(chip("car")).not.toHaveClass("condition-pill-pending");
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
  expect(action).toHaveBeenCalledExactlyOnceWith({ kind: "set_conditions", items: [
    { key: "interest", value: "onsen" }, { key: "interest", value: "water:neutral" },
  ] });
  succeed();
  open("interest");
  fireEvent.click(screen.getByRole("button", { name: "温泉・ひと休み" }));
  done();
  open("interest");
  fireEvent.click(screen.getByRole("button", { name: "温泉・ひと休み" }));
  done();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
});

it.each(["ja", "en"] as const)("%s: 畳んだ条件は要約から開き、見出しで畳む。組み直すボタンは変えたときだけ", (lang) => {
  plan.assumptions = [
    { key: "visit_date", label: "", value_label: lang === "ja" ? "10月29日（木）" : "Thu, Oct 29", inferred: false, options: [] },
    { key: "start_time", label: "", value_label: "13:00", inferred: false, options: [] },
    { key: "end_time", label: "", value_label: lang === "ja" ? "16:44（日の入り）まで" : "until 16:44 (sunset)", inferred: false, options: [] },
    { key: "party_size", label: "", value_label: lang === "ja" ? "3人" : "3", inferred: false, options: [] },
  ];
  plan.plan_state.conditions.has_car.value = true;
  render(<LangProvider initial={lang}><ConditionChips collapsed plan={plan} disabled={false} onAction={vi.fn()} /></LangProvider>);
  const summaryName = lang === "ja"
    ? "条件：10月29日（木）・13:00〜16:44・3人・車"
    : "Conditions: Thu, Oct 29 · 13:00–16:44 · 3 people · car";
  const headingName = lang === "ja" ? "このプランの条件" : "Conditions for this plan";
  const summary = screen.getByRole("button", { name: summaryName });
  expect(summary).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("group")).toBeNull();
  expect(screen.queryByRole("button", { name: headingName })).toBeNull();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
  fireEvent.click(summary);
  // 開いたら要約は消え、見出しの1行だけ（2つ同時には出さない）
  expect(screen.queryByRole("button", { name: summaryName })).toBeNull();
  const heading = screen.getByRole("button", { name: headingName });
  expect(heading).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("group")).toBeVisible();
  expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
  open("car");
  fireEvent.click(screen.getByRole("button", { name: lang === "ja" ? "閉じる" : "Close" }));
  fireEvent.click(heading);
  expect(screen.getByRole("button", { name: summaryName })).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("group")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: summaryName }));
  open("car");
  fireEvent.click(screen.getByRole("button", { name: lang === "ja" ? "なし" : "No car" }));
  done();
  // 変えたら組み直すボタンが出て、反映するまで畳めない
  expect(screen.getByTestId("conditions-rebuild")).toBeEnabled();
  expect(screen.getByRole("button", { name: headingName })).toBeDisabled();
  expect(chip("car")).toHaveClass("condition-pill-pending");
});

it("このプランの条件：最初のプランで見出しを押すと畳まれ、要約の1行から開き直せる（研究者 2026-11-01）", () => {
    setup();
    const heading = screen.getByRole("button", { name: /このプランの条件/ });
    expect(heading).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(heading);
    expect(screen.queryByRole("button", { name: /このプランの条件/ })).toBeNull();
    const summary = screen.getByRole("button", { expanded: false });
    fireEvent.click(summary);
    expect(screen.getByRole("button", { name: /このプランの条件/ })).toBeInTheDocument();
});

it("出発地の候補は 登山口 → 道の駅 → その他 の順（中島台は登山口に入れない）（研究者 2026-11-01）", async () => {
  const { sortOrigins } = await import("../src/app/components/ConditionForm");
  const list = [
    { id: "ORG-0006", kind: "michinoeki" }, { id: "ORG-0003", kind: "facility" }, { id: "ORG-0013", kind: "trailhead" },
    { id: "ORG-0009", kind: "office" }, { id: "ORG-0017", kind: "trailhead" }, { id: "ORG-0014", kind: "trailhead" },
    { id: "ORG-0018", kind: "station" }, { id: "ORG-0001", kind: "michinoeki" },
  ];
  expect(sortOrigins(list).map(o => o.id)).toEqual(["ORG-0013", "ORG-0014", "ORG-0006", "ORG-0001", "ORG-0003", "ORG-0017", "ORG-0009", "ORG-0018"]);
});
