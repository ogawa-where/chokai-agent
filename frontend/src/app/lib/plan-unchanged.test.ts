import { expect, it } from "vitest";
import { isNewProposal, type PlanPayload } from "./plan";

const plan = (extra: Partial<PlanPayload>) => ({ status: "ok", proposal_no: 1, ...extra }) as PlanPayload;

it("変えていない返答（edit_result.changed が偽）の plan は、新しい案のカードにしない", () => {
  expect(isNewProposal(plan({ edit_result: { changed: false } }))).toBe(false);
});

it("変えた直し・直しの記録が無いプランは、案のカードにする", () => {
  expect(isNewProposal(plan({ edit_result: { changed: true } }))).toBe(true);
  expect(isNewProposal(plan({}))).toBe(true);
  expect(isNewProposal(plan({ edit_result: null }))).toBe(true);
});

it("日付の聞き返し（表示中のプランに問いを添えただけ）の plan は、新しい案のカードにしない", () => {
  const asked = plan({
    edit_result: { status: "unchanged", applied: [], not_applied: [], changed: false },
    question: { kind: "edit", key: "visit_date", text: "", free_text: false, options: [] },
  } as unknown as Partial<PlanPayload>);
  expect(isNewProposal(asked)).toBe(false);
});
