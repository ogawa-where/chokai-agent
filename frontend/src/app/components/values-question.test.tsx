import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { LangProvider } from "../lib/i18n";
import type { PlanPayload, Question, ValueId } from "../lib/plan";
import { QuestionCard } from "./QuestionCard";
import { ExperienceOptions } from "./ExperienceOptions";
import { ChatScreen } from "./ChatScreen";
import { PlanItinerary } from "./PlanItinerary";
import { PlanSummaryCard } from "./PlanPanel";
import fixture from "../../../test/fixtures/plan_ok.json";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
const ids: ValueId[] = ["view", "learn", "move", "rest", "local", "unique"];
function question(lang: "ja" | "en"): Question {
  const labels =
    lang === "ja"
      ? ["景色", "知る", "動く", "休む", "暮らし", "ここだけ"]
      : ["Scenery", "Learn", "Move", "Rest", "Local", "Unique"];
  return {
    kind: "values",
    key: "values",
    text: lang === "ja" ? "どんな時間に？" : "How would you like to spend your day?",
    max_choices: 2,
    free_text: true,
    options: [
      ...ids.map((value_id, i) => ({
        value_id,
        label: labels[i]!,
        action: { kind: "set_condition" as const, key: "values", value: value_id },
      })),
      {
        label: lang === "ja" ? "おまかせ" : "Leave it to you",
        action: { kind: "set_condition", key: "values", value: "omakase" },
        answer: lang === "ja" ? "おまかせします" : "I'll leave it to you",
      },
    ],
  };
}
it.each(["ja", "en"] as const)("limits selection and sends ordered ids and localized bubbles (%s)", (lang) => {
  const q = question(lang),
    onAction = vi.fn();
  const { container } = render(
    <LangProvider initial={lang}>
      <QuestionCard question={q} disabled={false} onAction={onAction} />
    </LangProvider>,
  );
  const done = screen.getByRole("button", { name: lang === "ja" ? "決定" : "Done" });
  const pill = (i: number) => screen.getByRole("button", { name: q.options[i]!.label });
  expect(screen.getAllByRole("button")).toHaveLength(9);
  expect(done).toBeDisabled();
  fireEvent.click(pill(3));
  expect(pill(3)).toHaveAttribute("aria-pressed", "true");
  expect(done).toBeEnabled();
  fireEvent.click(done);
  expect(onAction).toHaveBeenLastCalledWith(
    { kind: "set_condition", key: "values", value: "rest" },
    lang === "ja" ? "「休む」がいいです" : '"Rest", please',
  );
  fireEvent.click(pill(0));
  expect(pill(1)).toBeDisabled();
  fireEvent.click(pill(1));
  fireEvent.click(done);
  expect(onAction).toHaveBeenLastCalledWith(
    { kind: "set_condition", key: "values", value: "view,rest" },
    lang === "ja" ? "「景色」と「休む」がいいです" : '"Scenery" and "Rest", please',
  );
  fireEvent.click(pill(3));
  expect(pill(1)).toBeEnabled();
  fireEvent.click(pill(6));
  expect(onAction).toHaveBeenLastCalledWith(q.options[6]!.action, q.options[6]!.answer);
  if (lang === "en") expect(container.textContent).not.toMatch(/[ぁ-ヺ一-龯]/);
  else expect(container.textContent).not.toMatch(/[A-Za-z]/);
});
it.each([QuestionCard, ExperienceOptions])(
  "routes max_choices questions and disables every action while busy",
  (Component) => {
    const q = { ...question("en"), kind: "condition" as const };
    render(
      <LangProvider initial="en">
        <Component question={q} disabled onAction={vi.fn()} />
      </LangProvider>,
    );
    expect(screen.getAllByRole("button").every((button) => button.hasAttribute("disabled"))).toBe(true);
  },
);
it("restores pending values without condition pills or duplicate assistant text", async () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  const q = question("ja");
  render(
    <LangProvider initial="ja">
      <ChatScreen
        onSend={vi.fn()}
        loadLatest={async () => ({
          conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
          plan: { ...fixture, status: "need_question", slots: [], question: q } as PlanPayload,
          snapshot_id: 1,
          messages: [{ id: 1, role: "assistant", content: q.text, meta: { plan: true }, created_at: "" }],
        })}
      />
    </LangProvider>,
  );
  expect(await screen.findByRole("button", { name: "景色" })).toBeEnabled();
  expect(screen.getAllByText(q.text)).toHaveLength(1);
  expect(screen.queryByTestId("condition-summary")).toBeNull();
});
it("shows theme and experience while preserving value reasons, fits and notices", () => {
  const plan = structuredClone(fixture) as PlanPayload;
  plan.theme = { kind: "values", text: "A quiet day by the water." };
  const slot = plan.slots.find((s) => s.kind === "activity")!;
  slot.experience = "Watch the spring. Notice the clear water.";
  slot.reason = { code: "value", text: "Time to slow down.", fits: [{ key: "value:rest", label: "Taking it easy" }] };
  render(
    <LangProvider initial="en">
      <PlanItinerary plan={plan} onAction={vi.fn()} />
    </LangProvider>,
  );
  expect(screen.getByText(plan.theme.text)).toBeInTheDocument();
  expect(screen.getByText(slot.experience)).toBeInTheDocument();
  expect(screen.getByText(slot.reason.text)).toBeInTheDocument();
  if (plan.day_checks.length || plan.excluded.length)
    expect(screen.getByTestId("plan-notices-line")).toBeInTheDocument();
  fireEvent.click(screen.getByText(slot.title));
  fireEvent.click(screen.getByRole("button", { name: "View details" }));
  expect(screen.getByText(/Taking it easy/)).toHaveAttribute("data-key", "value:rest");
  cleanup();
  render(
    <LangProvider initial="en">
      <PlanSummaryCard plan={plan} onOpen={vi.fn()} />
    </LangProvider>,
  );
  expect(screen.queryByText(plan.theme.text)).toBeNull();
  // チャットの一覧にも「すること・気づくこと」
  expect(screen.getByTestId("slot-experience")).toHaveTextContent("Watch the spring.");
  expect(screen.getByTestId("plan-summary")).not.toHaveTextContent("Notice the clear water.");
  cleanup();
  render(
    <LangProvider initial="en">
      <PlanItinerary plan={fixture as PlanPayload} onAction={vi.fn()} />
    </LangProvider>,
  );
  expect(screen.queryByTestId("plan-theme")).toBeNull();
  expect(screen.queryByTestId("slot-experience")).toBeNull();
});

it.each(["ja", "en"] as const)("confirms last time in one tap above the pills (%s)", (lang) => {
  const q = question(lang),
    onAction = vi.fn();
  const same = {
    label: lang === "ja" ? "同じで" : "Same as last time",
    answer: lang === "ja" ? "前回と同じでお願いします" : "Same as last time, please",
    action: { kind: "set_condition" as const, key: "values", value: "view,rest" },
  };
  q.options.unshift(same);
  const { rerender } = render(
    <LangProvider initial={lang}>
      <QuestionCard question={q} disabled={false} onAction={onAction} />
    </LangProvider>,
  );
  const button = screen.getByRole("button", { name: same.label });
  expect(screen.getAllByRole("button")[0]).toBe(button);
  expect(button).toHaveClass("plan-chip", "values-done");
  expect(screen.getByRole("button", { name: lang === "ja" ? "決定" : "Done" })).toBeDisabled();
  fireEvent.click(button);
  expect(onAction).toHaveBeenCalledExactlyOnceWith(same.action, same.answer);
  rerender(
    <LangProvider initial={lang}>
      <QuestionCard question={q} disabled={true} onAction={onAction} />
    </LangProvider>,
  );
  expect(button).toBeDisabled();
  fireEvent.click(button);
  expect(onAction).toHaveBeenCalledTimes(1);
  expect(screen.getAllByRole("button")).toHaveLength(10);
});

it("2つまでは質問文に書いてあるので、チップの下に同じ補足を出さない", () => {
  const { container } = render(
    <LangProvider initial="en">
      <QuestionCard question={question("en")} disabled={false} onAction={vi.fn()} />
    </LangProvider>,
  );
  expect(container.textContent).not.toContain("up to two");
});
