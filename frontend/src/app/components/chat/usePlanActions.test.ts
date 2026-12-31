import { expect, it } from "vitest";
import type { PlanAction, PlanPayload } from "../../lib/plan";
import { replyMessage } from "./usePlanActions";

const action = { kind: "skip_question", key: "edit" } as PlanAction;
const plan = (extra: Partial<PlanPayload>) => ({ status: "ok", proposal_no: 1, ...extra }) as PlanPayload;

it("「このままで」など変えていない返答（edit_result.changed が偽）の返事に、案のカードを付けない", () => {
  const unchanged = plan({
    edit_result: { status: "unchanged", applied: [], not_applied: [], changed: false } as PlanPayload["edit_result"],
  });
  expect(replyMessage(unchanged, "では、このままにします。", "r1", action).proposalPlan).toBeUndefined();
});

it("変えた返事・直しの記録が無い最初のプランには、案のカードを付ける", () => {
  const changed = plan({
    edit_result: {
      status: "applied",
      applied: ["set_start"],
      not_applied: [],
      changed: true,
    } as PlanPayload["edit_result"],
  });
  expect(replyMessage(changed, "", "r2", action).proposalPlan).toBe(changed);
  const first = plan({});
  expect(replyMessage(first, "", "r3", action).proposalPlan).toBe(first);
});
