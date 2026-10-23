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
function chip(kind: string) {
  return screen.getByTestId("condition-chips").querySelector<HTMLButtonElement>(`button[data-kind="${kind}"]`)!;
}
function open(kind: string) {
  fireEvent.click(chip(kind));
  return screen.getByRole("dialog");
}
function apply() {
  fireEvent.click(screen.getByRole("button", { name: "これで組み直す" }));
}
it("6つの値と推定の文字を表示し、need_time は先頭にする", () => {
  plan.status = "need_time";
  setup();
  const chips = within(screen.getByRole("group")).getAllByRole("button");
  expect(chips).toHaveLength(6);
  expect(chips[0]).toHaveAttribute("data-kind", "time");
  expect(chips.find((b) => b.dataset.kind === "car")).toHaveAttribute(
    "data-estimated",
    "true",
  );
  expect(chips.find((b) => b.dataset.kind === "date")).toHaveAttribute(
    "data-estimated",
    "false",
  );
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
    kind: "set_condition",
    key: "visit_date",
    value: "2026-10-25",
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
  expect(action).toHaveBeenCalledWith({ kind: "set_condition", key, value });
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
  expect(screen.getByRole("button", { name: "これで組み直す" })).toHaveFocus();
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
    screen.getByRole("button", { name: "Rebuild with these conditions" }),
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
it("再構成後も条件チップは最新の返答だけに置き、更新の行を残す", async () => {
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
  expect(block.previousElementSibling).toHaveTextContent("新しいプラン");
  open("car");
  fireEvent.click(screen.getByRole("button", { name: "なし" }));
  apply();
  expect(await screen.findByTestId("chat-plan-note")).toHaveTextContent(
    "車なしにしました",
  );
  expect(screen.getAllByTestId("condition-chips")).toHaveLength(1);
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
  expect(chip("time")).toHaveTextContent(/^10:00 – 16:54$/);
});
it.each(["ja", "en"] as const)("%s: 推定のままの関心も確定すれば送る", (lang) => {
  plan.plan_state.interests = {
    water: { mean: 0.5, n: 1, status: "inferred", avoid: false },
    onsen: { mean: 1, n: 1, status: "confirmed", avoid: false },
  };
  const action = setup(lang);
  open("interest");
  fireEvent.click(
    screen.getByRole("button", { name: lang === "ja" ? "これで組み直す" : "Rebuild with these conditions" }),
  );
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
  expect(await screen.findByTestId("chat-plan-busy")).toHaveTextContent("組み直しています");
  const scrolled = vi.spyOn(Element.prototype, "scrollIntoView");
  finish({ ...plan, change_note: "車なしにしました" });
  const note = await screen.findByTestId("chat-plan-note");
  expect(note).toHaveTextContent("車なしにしました");
  // 出した表示は最短 0.5 秒残してから消す
  expect(screen.getByTestId("chat-plan-busy")).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByTestId("chat-plan-busy")).toBeNull(), {
    timeout: 1500,
  });
  // 更新の行だけを、見えていなければ最小限（nearest）送る。上下の余白はヘッダーと入力欄のぶん。
  expect(scrolled).toHaveBeenCalledTimes(1);
  expect(scrolled.mock.instances[0]).toBe(note);
  expect(scrolled.mock.calls[0][0]).toMatchObject({ block: "nearest" });
  expect(note.style.scrollMarginTop).not.toBe("");
  expect(note.style.scrollMarginBottom).not.toBe("");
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
  fireEvent.click(screen.getByRole("button", { name: "Rebuild with these conditions" }));
  expect(await screen.findByTestId("chat-plan-busy")).toHaveTextContent("Rebuilding the plan…");
});
it("チップの値は短く（日の入りの但し書きと体力の説明を外す）、直し方は条件と重ならないものだけ", async () => {
  setup();
  expect(chip("effort")).toHaveTextContent(/^ふつう$/);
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
  expect(chip("effort")).toHaveTextContent(/^Moderate$/);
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
  expect(screen.getByRole("button", { name: "これで組み直す" })).toBeDisabled();
  apply();
  expect(action).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "明日" }));
  expect(screen.getByRole("button", { name: "これで組み直す" })).toBeEnabled();
  apply();
  expect(action).toHaveBeenCalledWith({ kind: "set_condition", key: "visit_date", value: "2026-10-21" });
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
    expect(button.getAttribute("aria-label")).not.toMatch(/[\u2600-\u27bf\u{1f300}-\u{1faff}]/u);
  }
});

it("条件は区切りのある段落で、推定だけを値の直後に示す", () => {
  setup();
  const paragraph = screen.getByRole("group");
  expect(paragraph.tagName).toBe("P");
  expect(paragraph.textContent).toMatch(/^条件：/);
  const buttons = within(paragraph).getAllByRole("button");
  expect(buttons.map(b => b.dataset.kind)).toEqual(["date", "time", "party", "car", "effort", "interest"]);
  for (const button of buttons) {
    expect(button).toHaveClass("condition-link");
    expect(button.parentElement).toHaveClass("condition-item");
    const separator = button.parentElement?.querySelector(".condition-separator");
    if (separator) expect(button.parentElement?.lastChild).toBe(separator);
    expect(button).not.toHaveClass("plan-chip");
    expect(button.getAttribute("aria-label")).toBeTruthy();
    if (button.dataset.estimated === "true") {
      expect(button.nextSibling?.textContent).toBe("（推定）");
      expect(button.nextSibling).not.toHaveAttribute("aria-hidden");
    } else {
      expect(button.nextSibling?.textContent).not.toBe("（推定）");
    }
  }
  const expected = "条件：" + buttons.map(button => button.textContent + (button.dataset.estimated === "true" ? "（推定）" : "")).join("・");
  expect(paragraph.textContent).toBe(expected);
  const labels = ["いつ行きますか？", "時間を選ぶ", "だれと行きますか？", "車", "体力", "関心"];
  buttons.forEach((button, index) => expect(button).toHaveAttribute("aria-label", labels[index] + (button.textContent === labels[index] ? "" : `：${button.textContent}`)));
  expect(chip("car")).toHaveAttribute("aria-label", "車：車あり");
});

it("英語の条件文と推定の表記を表示する", () => {
  setup("en");
  const paragraph = screen.getByRole("group");
  expect(paragraph.textContent).toMatch(/^Conditions: /);
  expect(paragraph.textContent).toContain(" (estimated)");
  expect(paragraph.textContent).toContain(", ");
});
