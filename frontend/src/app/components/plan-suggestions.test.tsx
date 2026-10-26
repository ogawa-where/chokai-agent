import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatScreen } from "./ChatScreen";
import { PlanSuggestions } from "./PlanSuggestions";
import type { PlanPayload } from "../lib/plan";
import { postPlan as sendPlan } from "../lib/plan";
import { setCurrentLang } from "../lib/i18n";
import fixture from "../../../test/fixtures/plan_ok.json";

const suggestion = { kind: "focus", label: "滝を中心にしたい", action: { kind: "edit", value: "water" } as const };
const plan = { ...fixture, question: null, suggestions: [suggestion, { ...suggestion, label: "もう少しゆっくり" }, { ...suggestion, label: "3つめ" }] } as PlanPayload;
afterEach(() => { vi.unstubAllGlobals(); setCurrentLang("ja"); });
function setup(payload = plan, postPlan = vi.fn().mockResolvedValue({ ...plan, suggestions: [], reply_message: "滝を中心にしました。", thought: "無理のない移動順を考えました。", elapsed_ms: 12000 })) {
  render(<ChatScreen onSend={vi.fn()} postPlan={postPlan} loadLatest={async () => ({
    conversation: { id: 12, title: "旅", started_at: "", last_at: "" }, plan: payload, snapshot_id: 1,
    messages: [{ id: 1, role: "assistant", content: "プランです。", created_at: "", meta: { plan: true } }],
  })} />);
  return postPlan;
}
it("最大2つ、見出しなし、輪郭の候補をプランの末尾に置く", async () => {
  setup();
  const group = await screen.findByTestId("plan-suggestions");
  expect(group).toHaveAttribute("aria-label", "次に送る言葉の候補");
  expect(within(group).getAllByRole("button")).toHaveLength(2);
  expect(group.querySelector("h2,h3,h4")).toBeNull();
  const block = screen.getByTestId("chat-plan-block");
  expect(block).toContainElement(group);
  expect(screen.getByTestId("condition-chips").compareDocumentPosition(group) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByTestId("plan-chips")).toBeNull();
});
it("押すと利用者の言葉・action・answer・via を送り、新しい候補と返答に替える", async () => {
  const post = setup();
  fireEvent.click(await screen.findByText(suggestion.label));
  expect(screen.getByTestId("chat-message-user")).toHaveTextContent(suggestion.label);
  expect(post).toHaveBeenCalledWith(12, suggestion.action, suggestion.label, "suggestion");
  await waitFor(() => expect(screen.queryByTestId("plan-suggestions")).toBeNull());
  await screen.findByText("滝を中心にしました。", {}, { timeout: 4000 });
  expect(screen.getByTestId("chat-thought-summary")).toHaveTextContent("12秒考えました");
});
it("候補はbusyで押せず、使用後は消え、新payloadで入れ替わる", () => {
  const onAction = vi.fn();
  const { rerender } = render(<PlanSuggestions plan={plan} disabled onAction={onAction} />);
  expect(screen.getAllByTestId("plan-suggestion").every(button => button.hasAttribute("disabled"))).toBe(true);
  rerender(<PlanSuggestions plan={plan} disabled={false} onAction={onAction} />);
  fireEvent.click(screen.getAllByTestId("plan-suggestion")[0]);
  expect(screen.queryByTestId("plan-suggestions")).toBeNull();
  rerender(<PlanSuggestions plan={{ ...plan, suggestions: [{ ...suggestion, label: "新しい候補" }] }} disabled={false} onAction={onAction} />);
  expect(screen.getByText("新しい候補")).toBeVisible();
});
it("editの問いの間は候補を出さない", async () => {
  setup({ ...plan, question: { kind: "edit", key: "edit", text: "", free_text: true, options: [{ label: "このままで", action: { kind: "skip_question", key: "edit" } }] } });
  await screen.findByTestId("chat-state");
  expect(screen.queryByTestId("plan-suggestions")).toBeNull();
  expect(screen.getByRole("button", { name: "このままで" })).toBeVisible();
});
it("入力欄の上の質問リンクはask中やめるになり、候補を隠す", async () => {
  setup();
  const link = await screen.findByTestId("ask-only-chip");
  expect(screen.getByTestId("chat-state")).toContainElement(link);
  expect(link.compareDocumentPosition(screen.getByTestId("chat-input")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(link).toHaveTextContent("プランはそのままで質問する");
  fireEvent.click(link);
  expect(link).toHaveAttribute("aria-pressed", "true");
  expect(link).toHaveTextContent("やめる");
  expect(screen.queryByTestId("plan-suggestions")).toBeNull();
  fireEvent.click(link);
  expect(screen.getByTestId("plan-suggestions")).toBeVisible();
});
it("英語の候補の枠に日本語を混ぜない", () => {
  setCurrentLang("en");
  render(<PlanSuggestions plan={{ ...plan, suggestions: [{ ...suggestion, label: "Focus on waterfalls" }] }} disabled={false} onAction={vi.fn()} />);
  expect(screen.getByRole("group", { name: "Suggested replies" })).not.toHaveTextContent(/[ぁ-ヺ一-龯]/u);
});
it("実際の /plan 要求にも via と answer を含める", async () => {
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ plan, thought: "考えました。", elapsed_ms: 12000 })));
  vi.stubGlobal("fetch", fetcher);
  const result = await sendPlan(12, suggestion.action, undefined, suggestion.label, "suggestion");
  expect(JSON.parse(fetcher.mock.calls[0][1].body)).toMatchObject({ conversation_id: 12, action: suggestion.action, answer: suggestion.label, via: "suggestion" });
  expect(result).toMatchObject({ thought: "考えました。", elapsed_ms: 12000 });
});
