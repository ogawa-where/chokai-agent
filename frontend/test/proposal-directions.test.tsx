import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { QuestionCard } from "../src/app/components/QuestionCard";
import { setCurrentLang } from "../src/app/lib/i18n";
import type { PlanPayload, Question } from "../src/app/lib/plan";
import type { ConversationDetail } from "../src/app/lib/conversations";
import fixture from "./fixtures/plan_ok.json";

const question: Question = {
  kind: "condition",
  key: "proposal_direction",
  text: "どんな案にしましょう？",
  max_choices: 1,
  free_text: true,
  options: [
    { label: "もっとゆったり", action: { kind: "chip", chip_id: "direction:relaxed" } },
    { label: "雨でも楽しめる", action: { kind: "chip", chip_id: "direction:rain" } },
    { label: "おまかせで別の組み合わせ", action: { kind: "chip", chip_id: "direction:surprise" } },
  ],
};
afterEach(() => {
  setCurrentLang("ja");
  vi.restoreAllMocks();
});

it("shows one direction per row and allows a free answer", () => {
  const onAction = vi.fn();
  const onFreeAnswer = vi.fn();
  render(<QuestionCard question={question} disabled={false} onAction={onAction} onFreeAnswer={onFreeAnswer} />);
  expect(screen.getByText(question.text)).toBeInTheDocument();
  const button = screen.getByRole("button", { name: "もっとゆったり" });
  expect(button.parentElement).toHaveClass("flex-col");
  fireEvent.click(button);
  expect(onAction).toHaveBeenCalledWith(question.options[0]!.action, "もっとゆったり");
  fireEvent.click(screen.getByRole("button", { name: "自由に書く" }));
  expect(onFreeAnswer).toHaveBeenCalledOnce();
});

it("posts the direction and keeps the selected label in the conversation", async () => {
  const payload = { ...structuredClone(fixture), status: "need_question", question, notes: [] } as PlanPayload;
  const detail: ConversationDetail = {
    conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
    snapshot_id: 1,
    plan: payload,
    messages: [
      { id: 1, role: "user", content: "別の案", meta: {}, created_at: "" },
      { id: 2, role: "assistant", content: question.text, meta: { plan: true }, created_at: "" },
    ],
  };
  const postPlan = vi.fn().mockResolvedValue({ ...payload, status: "ok", question: null });
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail} postPlan={postPlan} />);
  fireEvent.click(await screen.findByRole("button", { name: "雨でも楽しめる" }));
  await waitFor(() => expect(postPlan).toHaveBeenCalledWith(12, question.options[1]!.action, "雨でも楽しめる"));
  expect(screen.getAllByTestId("chat-message-user").at(-1)).toHaveTextContent("雨でも楽しめる");
});

it("uses the English labels as the answer and prevents clicks while disabled", () => {
  setCurrentLang("en");
  const onAction = vi.fn();
  render(
    <QuestionCard
      question={{
        ...question,
        text: "What kind of plan would you like?",
        options: [{ label: "More relaxed", action: question.options[0]!.action }],
      }}
      disabled
      onAction={onAction}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "More relaxed" }));
  expect(onAction).not.toHaveBeenCalled();
});
