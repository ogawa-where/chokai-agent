import { getChatInput, getChatSend } from "./helpers/chat";
import { openConditionRow } from "./helpers/conditions";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ExperienceOptions } from "../src/app/components/ExperienceOptions";
import { ChatScreen } from "../src/app/components/ChatScreen";
import type { PlanPayload, Question } from "../src/app/lib/plan";
import type { ConversationDetail } from "../src/app/lib/conversations";
import fixture from "./fixtures/plan_ok.json";
const question: Question = {
  kind: "experience",
  key: "experience",
  text: "どれが気になりますか？",
  free_text: true,
  options: [
    {
      label: "土田牧場",
      activity_id: "ACT-0001",
      detail: "古い説明",
      reason: "食に関心のある方へ、牧場の乳製品を味わえます。",
      area: "仁賀保",
      duration: "約2時間",
      action: { kind: "set_condition", key: "focus", value: "ACT-0001" },
    },
    {
      label: "ほかの候補を見る",
      answer: "ほかの候補を見せてください",
      action: { kind: "chip", chip_id: "experience_more" },
    },
  ],
};
function plan(): PlanPayload {
  return {
    ...(structuredClone(fixture) as PlanPayload),
    status: "need_experience",
    slots: [],
    notes: [],
    question,
    can_undo: true,
  };
}
function detail(payload = plan()): ConversationDetail {
  return {
    conversation: { id: 12, title: "旅", started_at: "", last_at: "" },
    snapshot_id: 1,
    plan: payload,
    messages: [
      { id: 1, role: "user", content: "鳥海山に行きたい", meta: {}, created_at: "" },
      { id: 2, role: "assistant", content: question.text, meta: { plan: true }, created_at: "" },
    ],
  };
}
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
it("renders cards with image attribution and metadata and passes action and label", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ "ACT-0001": { alt: "牧場" } }) }));
  const onAction = vi.fn();
  render(<ExperienceOptions question={question} disabled={false} onAction={onAction} />);
  await vi.waitFor(() => expect(document.querySelector("img")).not.toBeNull());
  expect(document.querySelector("img")).toHaveAttribute("src", "/images/activities/ACT-0001.jpg");
  expect(screen.getByText("食に関心のある方へ、牧場の乳製品を味わえます。")).toBeInTheDocument();
  expect(screen.queryByText("古い説明")).toBeNull();
  expect(screen.getByText("仁賀保").closest(".experience-heading")).toHaveTextContent("土田牧場");
  expect(screen.getByText("所要時間 約2時間")).toBeInTheDocument();
  // 「写真はイメージ（AI 生成）」の注記は出さない
  expect(screen.queryByText("写真はイメージ（AI 生成）")).toBeNull();
  expect(screen.getByRole("button", { name: "ほかの候補を見る" })).toHaveClass("experience-pill");
  fireEvent.click(screen.getByRole("button", { name: /土田牧場/ }));
  expect(onAction).toHaveBeenCalledWith(question.options[0]!.action, "土田牧場");
});
it("shows no free-text button on experience cards even if free_text is set", () => {
  render(<ExperienceOptions question={{ ...question, free_text: true }} disabled={false} onAction={vi.fn()} />);
  expect(screen.queryByRole("button", { name: "自由に書く" })).toBeNull();
  expect(screen.getAllByRole("button")).toHaveLength(2);
});
it("renders interest pills without images or duplicate question", () => {
  const onAction = vi.fn();
  render(
    <ExperienceOptions
      question={{ ...question, kind: "interest", free_text: false }}
      disabled={false}
      onAction={onAction}
    />,
  );
  const button = screen.getByRole("button", { name: "土田牧場" });
  expect(button).toHaveClass("plan-chip");
  expect(document.querySelector("img")).toBeNull();
  expect(screen.queryByText(question.text)).toBeNull();
  fireEvent.click(button);
  expect(onAction).toHaveBeenCalledWith(question.options[0]!.action, "土田牧場");
});
it("places options after assistant, hides conditions and posts an optimistic answer", async () => {
  let resolve!: (v: Response) => void;
  const fetch = vi.fn((url: string, _init?: RequestInit) =>
    url.endsWith("/plan")
      ? new Promise<Response>((r) => {
          resolve = r;
        })
      : Promise.resolve(new Response("[]")),
  );
  vi.stubGlobal("fetch", fetch);
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail()} />);
  const options = await screen.findByTestId("experience-options");
  const assistant = screen.getByTestId("chat-message-assistant");
  expect(assistant).toHaveTextContent(question.text);
  expect(assistant.compareDocumentPosition(options) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  for (const id of ["condition-summary", "plan-chips", "chat-plan-notes"]) expect(screen.queryByTestId(id)).toBeNull();
  expect(screen.queryByRole("button", { name: "元に戻す" })).toBeNull();
  fireEvent.click(within(options).getByRole("button", { name: /土田牧場/ }));
  expect(screen.getAllByTestId("chat-message-user").slice(-1)[0]).toHaveTextContent("土田牧場");
  await waitFor(() => expect(fetch.mock.calls.some(([url]) => url.endsWith("/plan"))).toBe(true));
  const call = fetch.mock.calls.find(([url]) => url.endsWith("/plan"))!;
  expect(JSON.parse(call[1]!.body as string)).toEqual({
    conversation_id: 12,
    action: question.options[0]!.action,
    answer: "土田牧場",
  });
  resolve(
    new Response(
      JSON.stringify({ plan: { ...plan(), status: "need_date", question: null, notes: ["いつ行きますか？"] } }),
    ),
  );
  const next = await screen.findByTestId("inline-answer", {}, { timeout: 3000 });
  expect(
    screen.getAllByTestId("chat-message-user").slice(-1)[0]!.compareDocumentPosition(next) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});
it("removes a failed optimistic answer", async () => {
  render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () => detail()}
      postPlan={vi.fn().mockRejectedValue(new Error("offline"))}
    />,
  );
  fireEvent.click(within(await screen.findByTestId("experience-options")).getByRole("button", { name: /土田牧場/ }));
  await screen.findByRole("alert");
  expect(screen.getAllByTestId("chat-message-user")).toHaveLength(1);
});
it("restores answer bubbles and keeps internal plan notes hidden", async () => {
  const saved = detail();
  saved.messages.push(
    {
      id: 3,
      role: "user",
      content: "internal answer",
      meta: { kind: "plan_note", answer: "土田牧場" },
      created_at: "",
    },
    { id: 4, role: "user", content: "internal update", meta: { kind: "plan_note" }, created_at: "" },
  );
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => saved} />);
  await screen.findByTestId("experience-options");
  expect(screen.getAllByTestId("chat-message-user").slice(-1)[0]).toHaveTextContent("土田牧場");
  expect(screen.queryByText(/internal/)).toBeNull();
  expect(screen.getByTestId("chat-plan-anchor")).not.toBeVisible();
});
it("question answers send labels while condition rebuilds omit answer", async () => {
  const payload = {
    ...plan(),
    status: "ok",
    question: {
      ...question,
      kind: "condition",
      options: [{ label: "車あり", action: { kind: "set_condition", key: "has_car", value: true } }],
    },
  } as PlanPayload;
  const postPlan = vi.fn().mockResolvedValue(payload);
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail(payload)} postPlan={postPlan} />);
  fireEvent.click(await screen.findByRole("button", { name: "車あり" }));
  await waitFor(() => expect(postPlan).toHaveBeenCalledWith(12, payload.question!.options[0]!.action, "車あり"));
  expect(screen.getAllByTestId("chat-message-user").slice(-1)[0]).toHaveTextContent("車あり");
  await waitFor(() => expect(screen.getByTestId("condition-summary")).toBeEnabled());
  openConditionRow("car");
  fireEvent.click(screen.getByRole("button", { name: "なし" }));
  fireEvent.click(screen.getByRole("button", { name: "決定" }));
  fireEvent.click(screen.getByTestId("conditions-rebuild"));
  await waitFor(() => expect(postPlan).toHaveBeenCalledTimes(2));
  expect(postPlan.mock.calls[1]).toHaveLength(2);
});
it.each(["ja", "en"] as const)("%s: inline date posts the displayed date label and creates a bubble", async (lang) => {
  const { setCurrentLang } = await import("../src/app/lib/i18n");
  setCurrentLang(lang);
  const payload = {
    ...plan(),
    status: "need_date",
    question: null,
    date_chips: [{ id: "date:2026-10-25", date: "2026-10-25", label: "10/25" }],
  } as PlanPayload;
  const fetch = vi.fn((_url: string, _init?: RequestInit) =>
    Promise.resolve(new Response(JSON.stringify({ plan: { ...payload, status: "need_time" } }))),
  );
  vi.stubGlobal("fetch", fetch);
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail(payload)} />);
  const inline = await screen.findByTestId("inline-answer");
  fireEvent.click(within(inline).getByRole("button", { name: "10/25" }));
  fireEvent.click(within(inline).getByRole("button", { name: lang === "ja" ? "決定" : "Done" }));
  const answer = lang === "ja" ? "10月25日（日）に行きます" : "On Sun, Oct 25";
  expect(screen.getAllByTestId("chat-message-user").slice(-1)[0]).toHaveTextContent(answer);
  await waitFor(() => expect(fetch.mock.calls.some(([url]) => url.endsWith("/plan"))).toBe(true));
  const call = fetch.mock.calls.find(([url]) => url.endsWith("/plan"))!;
  expect(JSON.parse(call[1]!.body as string)).toMatchObject({
    answer,
    action: { kind: "set_condition", key: "visit_date", value: "2026-10-25" },
  });
  await waitFor(() => expect(getChatInput()).toBeEnabled());
});
it.each(["ja", "en"] as const)("%s: inline now uses the localized answer label", async (lang) => {
  const { InlineAnswer } = await import("../src/app/components/InlineAnswer");
  const { setCurrentLang } = await import("../src/app/lib/i18n");
  setCurrentLang(lang);
  const payload = plan();
  payload.status = "need_time";
  const now = new Date();
  payload.plan_state.conditions.visit_date.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const onAction = vi.fn();
  render(<InlineAnswer plan={payload} disabled={false} onAction={onAction} />);
  const answer = lang === "ja" ? "今から" : "Now";
  fireEvent.click(screen.getByRole("button", { name: answer }));
  fireEvent.click(screen.getByRole("button", { name: lang === "ja" ? "決定" : "Done" }));
  expect(onAction).toHaveBeenCalledWith(
    expect.objectContaining({ kind: "set_conditions" }),
    lang === "ja" ? "今から出発して、日の入りごろまで" : "Leave now and stay until sunset",
  );
});

it("inserts persisted question before a tapped answer and reply before the plan", async () => {
  const before = {
    ...plan(),
    status: "ok",
    question: {
      ...question,
      kind: "condition",
      text: "何人ですか？",
      options: [{ label: "2人", action: { kind: "set_condition", key: "party_size", value: 2 } }],
    },
  } as PlanPayload;
  const next = { ...before, question: null, question_message: "何人ですか？", reply_message: "2件組みました。" };
  render(
    <ChatScreen onSend={vi.fn()} loadLatest={async () => detail(before)} postPlan={vi.fn().mockResolvedValue(next)} />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "2人" }));
  await screen.findByText("2件組みました。", {}, { timeout: 3000 });
  const bubbles = screen.getAllByTestId(/chat-message-(user|assistant)/);
  expect(bubbles.slice(-3).map((b) => b.textContent)).toEqual(["何人ですか？", "2人", "2件組みました。"]);
  expect(screen.getAllByText("何人ですか？")).toHaveLength(1);
  expect(
    bubbles.at(-1)!.compareDocumentPosition(screen.getByTestId("chat-plan-block")) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

it("inserts a turn question before the typed user bubble", async () => {
  const onSend = vi.fn(async (_text, handlers) => {
    handlers.onTurn?.({ user_message_id: 8, question_message: "行く日を教えてください。" });
    handlers.onPlan?.({ ...fixture, question: null });
    handlers.onToken?.("組みました。");
    return { finish_reason: "stop" as const, citations: [], tool_calls: 0, context_chars_used: 0 };
  });
  render(<ChatScreen onSend={onSend} loadLatest={async () => detail()} />);
  await screen.findByTestId("experience-options");
  fireEvent.change(getChatInput(), { target: { value: "明日10時" } });
  fireEvent.click(getChatSend());
  await screen.findByText("組みました。");
  const bubbles = screen.getAllByTestId(/chat-message-(user|assistant)/);
  expect(bubbles.slice(-3).map((b) => b.textContent)).toEqual(["行く日を教えてください。", "明日10時", "組みました。"]);
});

it("restores plan questions and replies as ordinary assistant bubbles", async () => {
  const saved = detail({ ...fixture, question: null } as PlanPayload);
  saved.messages.push(
    { id: 3, role: "assistant", content: "行く日を教えてください。", meta: { kind: "plan_question" }, created_at: "" },
    { id: 4, role: "user", content: "internal", meta: { kind: "plan_note", answer: "明日" }, created_at: "" },
    { id: 5, role: "assistant", content: "2件組みました。", meta: { kind: "plan_reply" }, created_at: "" },
  );
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => saved} />);
  await screen.findByText("2件組みました。", {}, { timeout: 3000 });
  expect(
    screen
      .getAllByTestId(/chat-message-(user|assistant)/)
      .slice(-3)
      .map((b) => b.textContent),
  ).toEqual(["行く日を教えてください。", "明日", "2件組みました。"]);
  expect(screen.queryByTestId("tool-trace")).toBeNull();
});

it.each(["need_date", "need_time", "need_experience", "day_over", "ok"] as const)(
  "condition controls only appear for ok: %s",
  async (status) => {
    const payload = { ...plan(), status, question: status === "need_experience" ? question : null };
    render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail(payload)} />);
    await screen.findByTestId("chat-plan-block");
    if (status === "ok") expect(screen.getByTestId("condition-summary")).toBeInTheDocument();
    else {
      expect(screen.queryByTestId("condition-summary")).toBeNull();
      expect(screen.queryByTestId("conditions-rebuild")).toBeNull();
    }
  },
);

it.each(["ja", "en"] as const)(
  "%s origin question locates before dispatch and keeps answer localized",
  async (lang) => {
    const { setCurrentLang } = await import("../src/app/lib/i18n");
    setCurrentLang(lang);
    let success!: PositionCallback;
    vi.stubGlobal("navigator", {
      geolocation: {
        getCurrentPosition: (callback: PositionCallback) => {
          success = callback;
        },
      },
    });
    const originQuestion: Question = {
      key: "origin",
      text: lang === "ja" ? "どこから出発しますか？" : "Where will you start?",
      free_text: true,
      options: [
        { label: lang === "ja" ? "現在地" : "Your location", action: { kind: "chip", chip_id: "origin:here" } },
      ],
    };
    const payload = {
      ...plan(),
      status: "need_question" as const,
      question: originQuestion,
      travel_note: "Hidden travel note",
      notes: ["Plan fact"],
    };
    const postPlan = vi.fn().mockResolvedValue({ ...payload, status: "need_time", question: null });
    render(<ChatScreen onSend={vi.fn()} postPlan={postPlan} loadLatest={async () => detail(payload)} />);
    const button = await screen.findByRole("button", { name: lang === "ja" ? "現在地" : "Your location" });
    fireEvent.click(button);
    expect(button).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent(
      lang === "ja" ? "現在地を確かめています…" : "Finding your location…",
    );
    expect(postPlan).not.toHaveBeenCalled();
    success({ coords: { latitude: 39.126, longitude: 140.124 } } as GeolocationPosition);
    await waitFor(() =>
      expect(postPlan).toHaveBeenCalledWith(
        12,
        { kind: "set_condition", key: "origin", value: "here:39.13,140.12" },
        lang === "ja" ? "現在地から" : "From my current location",
      ),
    );
    expect(await screen.findByTestId("chat-plan-notes", {}, { timeout: 5000 })).toHaveTextContent("Plan fact");
    expect(screen.getByTestId("chat-plan-notes")).not.toHaveTextContent("Hidden travel note");
  },
);

it("shows no photo credit even with multiple cards", async () => {
  const { setCurrentLang } = await import("../src/app/lib/i18n");
  setCurrentLang("ja");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ "ACT-0001": {} }) }));
  render(
    <ExperienceOptions
      question={{ ...question, options: [question.options[0]!, { ...question.options[0]!, label: "別の体験" }] }}
      disabled={false}
      onAction={vi.fn()}
    />,
  );
  await vi.waitFor(() => expect(document.querySelectorAll("img")).toHaveLength(2));
  expect(screen.queryByText("写真はイメージ（AI 生成）")).toBeNull();
});
