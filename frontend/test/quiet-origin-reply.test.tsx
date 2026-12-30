// 地図からの単独操作も依頼文があれば会話に出す。
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { LangProvider } from "../src/app/lib/i18n";
import type { PlanAction, PlanPayload } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";
vi.mock("../src/app/components/PlanPanel", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/app/components/PlanPanel")>()),
  PlanSummaryCard: ({ onAction }: { onAction: (a: PlanAction) => void }) => (
    <button onClick={() => onAction({ kind: "set_condition", key: "origin", value: "ORG-0006" })}>
      地図の出発地変更
    </button>
  ),
}));
it("quiet の出発地操作でも request_message と返事を表示する", async () => {
  const plan = { ...fixture, snapshot_id: 1 } as PlanPayload;
  const request = "出発地を「道の駅おおうち」にして組み直して";
  const reply = "出発地を道の駅おおうちにしました。行程も時刻もそのままです。";
  const action = vi.fn().mockResolvedValue({ ...plan, request_message: request, reply_message: reply });
  render(
    <LangProvider initial="ja">
      <ChatScreen
        onSend={vi.fn()}
        postPlan={action}
        loadLatest={async () => ({
          conversation: { id: 12, title: "相談", started_at: "", last_at: "" },
          snapshot_id: 1,
          plan,
          messages: [{ id: 1, role: "assistant", content: "プラン", meta: { plan: true }, created_at: "" }],
        })}
      />
    </LangProvider>,
  );
  const buttons = await screen.findAllByText("地図の出発地変更");
  fireEvent.click(buttons[0]!);
  await screen.findByText(reply, {}, { timeout: 4000 });
  expect(
    screen
      .getAllByTestId(/chat-message-(user|assistant)/)
      .slice(-2)
      .map((b) => b.textContent),
  ).toEqual([request, reply]);
});
