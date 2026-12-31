import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ActivityCardView } from "./AnswerCards";
import type { ActivityCard } from "../lib/chat-stream";

const base: ActivityCard = {
  kind: "activity",
  activity_id: "ACT-0101",
  title: "象潟口から日帰り登山",
  line: "鉾立から往復します。",
  season: "7月1日〜10月10日",
  area: "鉾立",
  links: [],
  action: { kind: "edit", value: '{"o":"add","t":"ACT-0101"}' },
};

it("shows the add button only when the card carries an add action", () => {
  const { rerender } = render(<ActivityCardView card={base} canAdd busy={false} onAdd={vi.fn()} />);
  expect(screen.queryByRole("button", { name: /プランに入れる|Add/ })).not.toBeNull();
  // 訪問日に入れられない体験（action が null）は、カードだけでボタンは出ない
  rerender(<ActivityCardView card={{ ...base, action: null }} canAdd busy={false} onAdd={vi.fn()} />);
  expect(screen.queryByRole("button", { name: /プランに入れる|Add/ })).toBeNull();
  expect(screen.getByTestId("answer-activity-card")).toHaveTextContent("象潟口から日帰り登山");
});
