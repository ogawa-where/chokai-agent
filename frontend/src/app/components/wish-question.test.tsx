import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { LangProvider } from "../lib/i18n";
import type { Question } from "../lib/plan";
import { QuestionCard } from "./QuestionCard";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

// 「どれを入れますか？」（backend の key="wish"）：既存の edit の問いと同じ形で、候補のボタンだけを出し、押すと edit の操作を送る
const wish: Question = {
  kind: "edit",
  key: "wish",
  text: "",
  free_text: false,
  options: [
    { label: "ポニー乗馬を入れる", action: { kind: "edit", value: '{"op":"add","target":"ACT-0702"}' } },
    { label: "乗馬体験を入れる", action: { kind: "edit", value: '{"op":"add","target":"ACT-0703"}' } },
  ],
};

it("shows one button per candidate and sends the edit action of the one pressed", () => {
  const onAction = vi.fn();
  render(
    <LangProvider initial="ja">
      <QuestionCard question={wish} disabled={false} onAction={onAction} />
    </LangProvider>,
  );
  expect(screen.getAllByRole("button")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "乗馬体験を入れる" }));
  expect(onAction).toHaveBeenCalledWith(wish.options[1]!.action, "乗馬体験を入れる");
});

it("disables the candidates while busy", () => {
  render(
    <LangProvider initial="ja">
      <QuestionCard question={wish} disabled onAction={vi.fn()} />
    </LangProvider>,
  );
  expect(screen.getAllByRole("button").every((b) => b.hasAttribute("disabled"))).toBe(true);
});
