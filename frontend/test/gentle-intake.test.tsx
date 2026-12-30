import { getChatInput, getChatSend } from "./helpers/chat";
import { configure } from "@testing-library/react";
configure({ asyncUtilTimeout: 5000 });
import { waitFor, act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useReveal } from "../src/app/lib/useReveal";
import { dateAnswer, timeAnswer } from "../src/app/lib/intakeAnswer";
import { InlineAnswer } from "../src/app/components/InlineAnswer";
import { QuestionCard } from "../src/app/components/QuestionCard";
import { ExperienceOptions } from "../src/app/components/ExperienceOptions";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { LangProvider } from "../src/app/lib/i18n";
import type { PlanPayload, Question } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
it("paces only live responses with an 800ms beat and at most 1200ms of text", () => {
  vi.useFakeTimers();
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  const { result, rerender } = renderHook(({ request }) => useReveal(request), {
    initialProps: { request: null as { text: string } | null },
  });
  expect(result.current.done).toBe(true);
  rerender({ request: { text: "長い文".repeat(300) } });
  expect(result.current.phase).toBe("beat");
  void act(() => vi.advanceTimersByTime(799));
  expect(result.current.text).toBe("");
  void act(() => vi.advanceTimersByTime(1));
  expect(result.current.phase).toBe("text");
  void act(() => vi.advanceTimersByTime(1160));
  expect(result.current.done).toBe(false);
  void act(() => vi.advanceTimersByTime(40));
  expect(result.current.done).toBe(true);
});
it("shows reduced motion immediately", () => {
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  const { result } = renderHook(() => useReveal({ text: "Hello" }));
  expect(result.current).toEqual({ phase: "done", text: "Hello", done: true });
});
it("composes natural dates and time answers in both languages", () => {
  expect(dateAnswer("2026-10-26", "ja")).toBe("10月26日（月）に行きます");
  expect(dateAnswer("2026-10-26", "en")).toBe("On Mon, Oct 26");
  expect(timeAnswer(540, "sunset", "16:48", "ja")).toBe("9時に出発して、日の入り（16:48）ごろまで");
  expect(timeAnswer(570, 900, null, "ja")).toBe("9時半から15時まで");
  expect(timeAnswer(540, "sunset", null, "ja")).toBe("9時に出発して、日の入りごろまで");
  expect(timeAnswer("now", "sunset", "16:48", "ja")).toBe("今から出発して、日の入り（16:48）ごろまで");
  expect(timeAnswer(540, "sunset", "16:48", "en")).toBe("Leave at 9:00 and stay until sunset (16:48)");
  expect(timeAnswer(540, 900, null, "en")).toBe("From 9:00 to 15:00");
  expect(timeAnswer("now", "sunset", "16:48", "en")).toBe("Leave now and stay until sunset (16:48)");
});
it.each(["ja", "en"] as const)("inline time skip sends a natural %s bubble", (lang) => {
  const onAction = vi.fn();
  render(
    <LangProvider initial={lang}>
      <InlineAnswer plan={{ ...fixture, status: "need_time" } as PlanPayload} disabled={false} onAction={onAction} />
    </LangProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: lang === "ja" ? "決めずに進める" : "Skip for now" }));
  expect(onAction).toHaveBeenCalledWith(
    { kind: "skip_question", key: "start_time" },
    lang === "ja" ? "時間は決めずに進めます" : "Skip the time for now.",
  );
});
it.each([QuestionCard, ExperienceOptions])("uses option answer with a legacy label fallback", (Component) => {
  const onAction = vi.fn();
  const question: Question = {
    kind: "condition",
    key: "party",
    text: "Who?",
    free_text: true,
    options: [
      { label: "Two", answer: "Two adults", action: { kind: "chip", chip_id: "two" } },
      { label: "One", answer: null, action: { kind: "chip", chip_id: "one" } },
    ],
  };
  render(<Component question={question} disabled={false} onAction={onAction} />);
  fireEvent.click(screen.getByRole("button", { name: "Two" }));
  expect(onAction).toHaveBeenLastCalledWith(question.options[0]!.action, "Two adults");
  fireEvent.click(screen.getByRole("button", { name: "One" }));
  expect(onAction).toHaveBeenLastCalledWith(question.options[1]!.action, "One");
});
it("restores a condition question once, immediately, without plan controls or undo", async () => {
  const text = "何人で行きますか？";
  const plan = {
    ...fixture,
    status: "need_question",
    notes: [text],
    slots: [],
    can_undo: true,
    question: {
      kind: "condition",
      key: "party",
      text,
      free_text: true,
      options: [{ label: "大人2人", action: { kind: "chip", chip_id: "party:2" } }],
    },
  } as PlanPayload;
  render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () => ({
        conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
        plan,
        snapshot_id: 1,
        messages: [{ id: 1, role: "assistant", content: text, meta: { plan: true }, created_at: "" }],
      })}
    />,
  );
  expect(await screen.findByRole("button", { name: "大人2人" })).toBeEnabled();
  expect(screen.getAllByText(text)).toHaveLength(1);
  for (const id of ["condition-summary", "plan-chips", "chat-plan-notes", "chat-thinking"])
    expect(screen.queryByTestId(id)).toBeNull();
  expect(screen.queryByRole("button", { name: "元に戻す" })).toBeNull();
});
it("keeps live questions, answers and the first plan reply in chronological order", async () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  const first = {
    ...fixture,
    status: "need_question",
    slots: [],
    notes: [],
    question: {
      kind: "condition",
      key: "has_car",
      text: "車で行きますか？",
      free_text: true,
      options: [
        { label: "車あり", answer: "車で行きます", action: { kind: "set_condition", key: "has_car", value: true } },
      ],
    },
  } as PlanPayload;
  const second = {
    ...first,
    trace: [{ key: "read" }, { key: "next_question" }, { key: "compose" }],
    question_message: first.question!.text,
    question: {
      kind: "condition",
      key: "effort",
      text: "どのくらい歩きますか？",
      free_text: true,
      options: [
        {
          label: "決めずに進める",
          answer: "おまかせします",
          skip: true,
          action: { kind: "skip_question", key: "effort" },
        },
      ],
    },
  } as PlanPayload;
  const final = {
    ...fixture,
    trace: ["read", "weather", "availability", "plan", "compose"].map((key) => ({ key })),
    question: null,
    question_message: second.question!.text,
    reply_message: "滝を中心に組みました。",
  } as PlanPayload;
  const postPlan = vi.fn().mockResolvedValueOnce(second).mockResolvedValueOnce(final);
  render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () => ({
        conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
        plan: first,
        snapshot_id: 1,
        messages: [{ id: 1, role: "assistant", content: first.question!.text, meta: { plan: true }, created_at: "" }],
      })}
      postPlan={postPlan}
    />,
  );
  await screen.findByRole("button", { name: "車あり" });
  vi.useFakeTimers();
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "車あり" }));
  });
  expect(screen.getByTestId("chat-thinking")).toBeInTheDocument();
  expect(screen.getByTestId("chat-thinking-line")).toHaveTextContent("ご要望を読んでいます…");
  expect(screen.getAllByTestId("chat-thinking-line")).toHaveLength(1);
  expect(screen.queryByRole("button", { name: "決めずに進める" })).toBeNull();
  void act(() => vi.advanceTimersByTime(3400));
  expect(screen.getByTestId("chat-thought").tagName).toBe("DETAILS");
  expect(screen.queryByTestId("chat-thinking-line")).toBeNull();
  expect(screen.getByTestId("chat-thought-text")).toHaveTextContent("次に伺うことを決めました");
  expect(screen.getByRole("button", { name: "決めずに進める" })).toBeEnabled();
  void act(() => vi.advanceTimersByTime(500));
  expect(screen.getAllByText(second.question!.text)).toHaveLength(1);
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "決めずに進める" }));
  });
  expect(screen.queryByText(final.reply_message!)).toBeNull();
  expect(screen.queryByTestId("condition-summary")).toBeNull();
  expect(screen.getByTestId("chat-thinking")).toBeInTheDocument();
  expect(screen.getAllByTestId("chat-thinking-line").at(-1)).toHaveTextContent("ご要望を読んでいます…");
  // 段は 0.8 秒ずつ。段が多いときは最後の 3 段だけを 1 行から積み上げる
  void act(() => vi.advanceTimersByTime(800));
  expect(screen.getAllByTestId("chat-thinking-line").length).toBeGreaterThanOrEqual(1);
  void act(() => vi.advanceTimersByTime(1000));
  expect(screen.queryByTestId("plan-summary")).toBeNull();
  void act(() => vi.advanceTimersByTime(4000));
  const animatedRows = screen.getByTestId("plan-summary").querySelectorAll(".plan-row-in");
  expect(animatedRows.length).toBeGreaterThan(1);
  expect((animatedRows[0] as HTMLElement).style.getPropertyValue("--i")).toBe("0");
  const bubbles = screen.getAllByTestId(/chat-message-(user|assistant)/);
  expect(bubbles.map((b) => b.textContent)).toEqual([
    first.question!.text,
    "車で行きます",
    second.question!.text,
    "おまかせします",
    final.reply_message,
  ]);
  expect(
    bubbles.at(-1)!.compareDocumentPosition(screen.getByTestId("chat-plan-block")) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(screen.getAllByText(first.question!.text)).toHaveLength(1);
  expect(screen.getAllByText(second.question!.text)).toHaveLength(1);
  vi.restoreAllMocks();
});
it.each(["need_date", "need_time"] as const)(
  "hides undo for %s even if an older server says it is available",
  async (status) => {
    const plan = { ...fixture, status, notes: ["Please tell me when."], slots: [], can_undo: true } as PlanPayload;
    render(
      <ChatScreen
        onSend={vi.fn()}
        loadLatest={async () => ({
          conversation: { id: 12, title: "Trip", started_at: "", last_at: "" },
          plan,
          snapshot_id: 1,
          messages: [{ id: 1, role: "assistant", content: plan.notes[0]!, meta: { plan: true }, created_at: "" }],
        })}
      />,
    );
    await screen.findByTestId("inline-answer");
    expect(screen.queryByTestId("plan-undo")).toBeNull();
    expect(screen.queryByRole("button", { name: /元に戻す|Undo/ })).toBeNull();
  },
);
it("typed condition answers keep a single question and stream the next question without pacing", async () => {
  const text = "車で行きますか？";
  const nextText = "どのくらい歩きますか？";
  const initial = {
    ...fixture,
    status: "need_question",
    notes: [],
    slots: [],
    question: {
      key: "has_car",
      kind: "condition",
      text,
      free_text: true,
      options: [],
    },
  } as PlanPayload;
  const onSend = vi.fn(async (_text, handlers) => {
    handlers.onTurn?.({ user_message_id: 3, question_message: text });
    handlers.onPlan?.({ ...initial, question: { ...initial.question!, text: nextText, key: "effort" } });
    handlers.onToken?.(nextText);
    return { finish_reason: "stop" as const, citations: [], tool_calls: 0, context_chars_used: 0 };
  });
  render(
    <ChatScreen
      onSend={onSend}
      loadLatest={async () => ({
        conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
        plan: initial,
        snapshot_id: 1,
        messages: [{ id: 1, role: "assistant", content: text, meta: { plan: true }, created_at: "" }],
      })}
    />,
  );
  await screen.findByTestId("chat-question");
  fireEvent.change(getChatInput(), { target: { value: "車で行きます" } });
  fireEvent.click(getChatSend());
  await screen.findByText(nextText);
  expect(screen.getAllByText(text)).toHaveLength(1);
  expect(screen.getAllByText(nextText)).toHaveLength(1);
  await waitFor(() => expect(screen.queryByTestId("chat-thinking")).toBeNull());
  const bubbles = screen.getAllByTestId(/chat-message-(user|assistant)/);
  expect(bubbles.map((b) => b.textContent)).toEqual([text, "車で行きます"]);
  expect(
    bubbles.at(-1)!.compareDocumentPosition(screen.getByTestId("chat-question")) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});
it("restores the complete question and answer transcript before the plan immediately", async () => {
  const texts = [
    "車で行きますか？",
    "車で行きます",
    "どのくらい歩きますか？",
    "おまかせします",
    "滝を中心に組みました。",
  ];
  render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () => ({
        conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
        plan: { ...fixture, question: null } as PlanPayload,
        snapshot_id: 1,
        messages: texts.map((content, i) => ({
          id: i + 1,
          role: i % 2 ? ("user" as const) : ("assistant" as const),
          content: i % 2 ? "internal" : content,
          meta: i % 2 ? { kind: "plan_note", answer: content } : { kind: i === 4 ? "plan_reply" : "plan_question" },
          created_at: "",
        })),
      })}
    />,
  );
  await screen.findByTestId("condition-summary");
  const bubbles = screen.getAllByTestId(/chat-message-(user|assistant)/);
  expect(bubbles.map((b) => b.textContent)).toEqual(texts);
  expect(
    bubbles.at(-1)!.compareDocumentPosition(screen.getByTestId("chat-plan-block")) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(screen.queryByTestId("chat-thinking")).toBeNull();
});

it.each(["need_question", "need_experience", "need_date", "need_time", "day_over", "ok"] as const)(
  "keeps %s at the appropriate reply after a text-only response, live and restored",
  async (status) => {
    const questionText = "希望を教えてください。";
    const reply = "希望とは、今回やってみたいことです。";
    const plan = {
      ...fixture,
      status,
      slots: [],
      notes: [questionText],
      question: {
        kind: "condition",
        key: "party",
        text: questionText,
        free_text: true,
        options: [{ label: "おまかせ", action: { kind: "skip_question", key: "party" } }],
      },
    } as PlanPayload;
    const initialMessages = [
      { id: 1, role: "assistant" as const, content: questionText, meta: { plan: true }, created_at: "" },
    ];
    const load = (restored: boolean) => async () => ({
      conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
      plan,
      snapshot_id: 1,
      messages: restored
        ? [
            ...initialMessages,
            { id: 2, role: "user" as const, content: "希望？？", meta: {}, created_at: "" },
            { id: 3, role: "assistant" as const, content: reply, meta: {}, created_at: "" },
          ]
        : initialMessages,
    });
    const onSend = vi.fn(async (_text, handlers) => {
      handlers.onToken?.(reply);
      return { finish_reason: "stop" as const, citations: [], tool_calls: 0, context_chars_used: 0 };
    });
    for (const restored of [false, true]) {
      const view = render(<ChatScreen onSend={onSend} loadLatest={load(restored)} />);
      await screen.findByTestId("chat-plan-block");
      if (!restored) {
        fireEvent.change(getChatInput(), { target: { value: "希望？？" } });
        fireEvent.click(getChatSend());
      }
      const latest = await screen.findByText(reply);
      await waitFor(() => expect(screen.queryByTestId("chat-thinking")).toBeNull());
      const blocks = screen.getAllByTestId("chat-plan-block");
      expect(blocks).toHaveLength(1);
      expect(
        latest.compareDocumentPosition(blocks[0]!) &
          (status === "ok" ? Node.DOCUMENT_POSITION_PRECEDING : Node.DOCUMENT_POSITION_FOLLOWING),
      ).toBeTruthy();
      const cardId =
        status === "need_experience"
          ? "experience-options"
          : status === "need_date" || status === "need_time"
            ? "inline-answer"
            : "chat-question";
      if (status === "ok") {
        expect(screen.getByTestId("plan-summary")).toBeInTheDocument();
        expect(screen.queryByTestId("chat-question")).toBeNull();
      } else if (status !== "day_over") {
        const cards = screen.getAllByTestId(cardId);
        expect(cards).toHaveLength(1);
        expect(latest.compareDocumentPosition(cards[0]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      }
      view.unmount();
    }
  },
);
