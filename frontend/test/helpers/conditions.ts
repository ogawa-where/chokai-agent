import { fireEvent, screen } from "@testing-library/react";

// 計画89：条件は 1 行の要約 → 一覧の行 → 選び方。一覧が開いていなければ最後の要約から開く。
export function openConditionList(scope: ParentNode = document) {
  if (screen.queryByTestId("condition-list")) return screen.getByTestId("condition-list");
  const summaries = Array.from(scope.querySelectorAll<HTMLButtonElement>('button[data-testid="condition-summary"]'));
  if (!summaries.length) throw new Error("condition summary not found");
  fireEvent.click(summaries.at(-1)!);
  return screen.getByTestId("condition-list");
}

export function openConditionRow(kind: string, scope: ParentNode = document) {
  const list = openConditionList(scope);
  const row = list.querySelector<HTMLButtonElement>(`button[data-kind="${kind}"]`);
  if (!row) throw new Error(`condition row ${kind} not found`);
  fireEvent.click(row);
}

export function conditionRow(kind: string) {
  return screen.getByTestId("condition-list").querySelector<HTMLButtonElement>(`button[data-kind="${kind}"]`);
}
