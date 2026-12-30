import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ProposalComparison } from "../src/app/components/ProposalComparison";
import type { Proposal } from "../src/app/lib/conversations";
import type { PlanPayload } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";

it("表示中と前の案を選び、別の組も比べ、各案を開いて登録できる", async () => {
  const proposals = [1, 2, 3].map((n) => ({
    proposal_no: n,
    snapshot_id: 100 + n,
    saved: n === 1,
    payload: { ...fixture, proposal_no: n, snapshot_id: 100 + n } as PlanPayload,
  })) as Proposal[];
  const open = vi.fn(),
    save = vi.fn(async () => {}),
    back = vi.fn();
  render(<ProposalComparison proposals={proposals} current={2} onOpen={open} onSave={save} onBack={back} />);
  const chips = screen.getAllByRole("button", { name: /^案[123]$/ });
  expect(chips[0]).toHaveAttribute("aria-pressed", "true");
  expect(chips[1]).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(chips[2]!);
  expect(chips[0]).toHaveAttribute("aria-pressed", "false");
  const table = screen.getByRole("table");
  fireEvent.click(within(table).getAllByRole("button", { name: "この案を開く" })[0]!);
  expect(open).toHaveBeenCalledWith(proposals[1]!.payload);
  fireEvent.click(within(table).getAllByRole("button", { name: "この案を登録" })[1]!);
  await waitFor(() => expect(save).toHaveBeenCalledWith(proposals[2]));
  await waitFor(() => expect(within(table).getByText("登録済み")).toBeInTheDocument());
  fireEvent.click(screen.getByRole("button", { name: "行程に戻る" }));
  expect(back).toHaveBeenCalledOnce();
});
