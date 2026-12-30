import { getChatInput, getChatSend } from "./helpers/chat";
import { openConditionRow } from "./helpers/conditions";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { QuestionCard } from "../src/app/components/QuestionCard";
import { ValuesQuestion } from "../src/app/components/ValuesQuestion";
import { ExperienceOptions } from "../src/app/components/ExperienceOptions";
import { InlineAnswer } from "../src/app/components/InlineAnswer";
import { LangProvider } from "../src/app/lib/i18n";
import { postPlan, type PlanPayload, type Question } from "../src/app/lib/plan";
import type { ConversationDetail } from "../src/app/lib/conversations";
import fixture from "./fixtures/plan_ok.json";
const plan = fixture as PlanPayload;
const request = "体力を「しっかり」にして組み直して";
const reply = "体力に合わせて組み直しました。";
const question: Question = {
  kind: "condition",
  key: "has_car",
  text: "車で行きますか？",
  free_text: true,
  options: [],
};
function detail(payload = plan): ConversationDetail {
  return {
    conversation: { id: 12, title: "相談", started_at: "", last_at: "" },
    snapshot_id: 1,
    plan: payload,
    messages: [{ id: 1, role: "assistant", content: "プラン", meta: { plan: true }, created_at: "" }],
  };
}
it("条件の組み直しを利用者・アシスタントの順で表示する", async () => {
  const action = vi
    .fn()
    .mockResolvedValue({ ...plan, request_message: request, reply_message: reply, change_note: "更新" });
  render(
    <LangProvider initial="ja">
      <ChatScreen onSend={vi.fn()} postPlan={action} loadLatest={async () => detail()} />
    </LangProvider>,
  );
  await screen.findByTestId("condition-summary");
  openConditionRow("effort");
  fireEvent.click(screen.getByRole("button", { name: "しっかり" }));
  fireEvent.click(screen.getByRole("button", { name: "決定" }));
  fireEvent.click(screen.getByTestId("conditions-rebuild"));
  await screen.findByText(reply, {}, { timeout: 4000 });
  expect(action).toHaveBeenCalledWith(12, { kind: "set_conditions", items: [{ key: "effort", value: "hard" }] });
  expect(
    screen
      .getAllByTestId(/chat-message-(user|assistant)/)
      .slice(-2)
      .map((b) => b.textContent),
  ).toEqual([request, reply]);
  expect(screen.queryByTestId("chat-plan-anchor")).toBeNull();
});
it("保存した組み直しも同じ順で復元する", async () => {
  const saved = detail();
  saved.messages.push(
    {
      id: 2,
      role: "user",
      content: "internal",
      meta: { kind: "plan_note", answer: request, request: true },
      created_at: "",
    },
    { id: 3, role: "assistant", content: reply, meta: { kind: "plan_reply" }, created_at: "" },
  );
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => saved} />);
  await screen.findByText(reply, {}, { timeout: 4000 });
  expect(
    screen
      .getAllByTestId(/chat-message-(user|assistant)/)
      .slice(-2)
      .map((b) => b.textContent),
  ).toEqual([request, reply]);
  expect(screen.queryByText("internal")).toBeNull();
});
it.each(["ja", "en"] as const)("%s: 自由回答は送らずフォーカスし、送信後は戻る", async (lang) => {
  const onSend = vi.fn(async () => ({
    finish_reason: "stop" as const,
    citations: [],
    tool_calls: 0,
    context_chars_used: 0,
  }));
  render(
    <LangProvider initial={lang}>
      <ChatScreen onSend={onSend} loadLatest={async () => detail({ ...plan, status: "need_question", question })} />
    </LangProvider>,
  );
  const input = await screen.findByTestId("chat-input");
  await screen.findByRole("button", { name: lang === "ja" ? "自由に書く" : "Write my own" });
  const original = input.getAttribute("placeholder");
  fireEvent.click(screen.getByRole("button", { name: lang === "ja" ? "自由に書く" : "Write my own" }));
  expect(input).toHaveFocus();
  expect(input).toHaveAttribute(
    "placeholder",
    lang === "ja" ? "この問いへの答え" : "Type your answer to this question",
  );
  expect(onSend).not.toHaveBeenCalled();
  fireEvent.change(input, { target: { value: "電車で行きます" } });
  fireEvent.click(getChatSend());
  await waitFor(() => expect(onSend).toHaveBeenCalled());
  expect(input).toHaveAttribute("placeholder", original);
});
it("すべての設問に自由回答チップがあり、edit には出ない", () => {
  const onFreeAnswer = vi.fn(),
    onAction = vi.fn();
  const { rerender } = render(
    <LangProvider initial="ja">
      <QuestionCard question={question} disabled={false} onAction={onAction} onFreeAnswer={onFreeAnswer} />
    </LangProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "自由に書く" }));
  expect(onFreeAnswer).toHaveBeenCalledOnce();
  rerender(<QuestionCard question={{ ...question, kind: "edit" }} disabled={false} onAction={onAction} />);
  expect(screen.queryByRole("button", { name: "自由に書く" })).toBeNull();
  rerender(<ValuesQuestion question={question} disabled={false} onAction={onAction} onFreeAnswer={onFreeAnswer} />);
  fireEvent.click(screen.getByRole("button", { name: "自由に書く" }));
  rerender(<ExperienceOptions question={question} disabled={false} onAction={onAction} onFreeAnswer={onFreeAnswer} />);
  fireEvent.click(screen.getByRole("button", { name: "自由に書く" }));
  for (const status of ["need_date", "need_time"] as const) {
    rerender(
      <InlineAnswer plan={{ ...plan, status }} disabled={false} onAction={onAction} onFreeAnswer={onFreeAnswer} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "自由に書く" }));
  }
  expect(onFreeAnswer).toHaveBeenCalledTimes(5);
  expect(onAction).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "決めずに進める" }));
  expect(onAction).toHaveBeenCalledWith({ kind: "skip_question", key: "start_time" }, "時間は決めずに進めます");
});
it("postPlan は request_message を受け取る", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response(JSON.stringify({ plan, request_message: request, reply_message: reply }))),
  );
  try {
    expect(await postPlan(12, { kind: "recompute" })).toMatchObject({ request_message: request, reply_message: reply });
  } finally {
    vi.unstubAllGlobals();
  }
});

it("問いが変わると自由回答の placeholder を戻す", async () => {
  const next = { ...question, key: "effort", text: "体力は？" };
  const action = vi.fn().mockResolvedValue({ ...plan, status: "need_question", question: next });
  const current = {
    ...question,
    options: [{ label: "車なし", action: { kind: "set_condition" as const, key: "has_car", value: false } }],
  };
  render(
    <LangProvider initial="ja">
      <ChatScreen
        onSend={vi.fn()}
        postPlan={action}
        loadLatest={async () => detail({ ...plan, status: "need_question", question: current })}
      />
    </LangProvider>,
  );
  await screen.findByRole("button", { name: "自由に書く" });
  const input = getChatInput(),
    original = input.getAttribute("placeholder");
  // 滑らかな動きは rAF で自前に行うため、回数の確認は「視差を減らす」設定（scrollIntoView の即時）で行う。
  vi.stubGlobal(
    "matchMedia",
    (query: string) =>
      ({
        matches: query === "(prefers-reduced-motion: reduce)",
        media: query,
        addEventListener() {},
        removeEventListener() {},
        addListener() {},
        removeListener() {},
      }) as unknown as MediaQueryList,
  );
  const scroll = vi.spyOn(Element.prototype, "scrollIntoView");
  fireEvent.click(screen.getByRole("button", { name: "自由に書く" }));
  expect(scroll).toHaveBeenCalledExactlyOnceWith({ block: "start", behavior: "auto" });
  fireEvent.click(screen.getByRole("button", { name: "車なし" }));
  await screen.findByText(next.text);
  expect(input).toHaveAttribute("placeholder", original);
  scroll.mockRestore();
  vi.unstubAllGlobals();
});
