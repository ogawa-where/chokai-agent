import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { WeatherCardView } from "../src/app/components/AnswerCards";
import { parseCards, type ActivityCard, type ChatStreamHandlers, type WeatherCard } from "../src/app/lib/chat-stream";
import { LangProvider } from "../src/app/lib/i18n";
import type { PlanPayload } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";

vi.mock("../src/app/components/PlanMap", () => ({ default: () => <div /> }));
vi.mock("../src/app/components/BeechThinking", () => ({ BeechThinking: () => <div /> }));
afterEach(() => vi.unstubAllGlobals());

const weather: WeatherCard = {
  kind: "weather",
  date: "2026-11-07",
  area: "秋田県沿岸",
  weather: "晴れ時々くもり",
  weather_code: "101",
  pops: [
    { from: 0, to: 6, pop: 10 },
    { from: 6, to: 12, pop: 20 },
    { from: 12, to: 18, pop: 30 },
    { from: 18, to: 24, pop: 10 },
  ],
  pop: 30,
  temp_max: 15,
  temp_min: 7,
  warnings: [],
  issued_at: "2026-11-05T11:00:00+09:00",
};
const place: ActivityCard = {
  kind: "activity",
  activity_id: "ACT-0106",
  title: "元滝伏流水 散策",
  line: "遊歩道を歩いて元滝伏流水へ向かいます。",
  season: null,
  area: "象潟・中島台",
  duration_label: "約40分",
  interest_label: "水辺",
  maps_url: "https://www.google.com/maps/search/?api=1&query=39.1,140.0",
  links: [],
  action: { kind: "edit", value: '{"o":"add","t":"ACT-0106"}' },
};
const detail = (plan: PlanPayload | null, cards: unknown[]) => ({
  conversation: { id: 10, title: "天気", started_at: "2026-11-05", last_at: "2026-11-05" },
  messages: [
    { id: 1, role: "user" as const, content: "元滝はどんなところ？", created_at: "2026-11-05", meta: {} },
    {
      id: 2,
      role: "assistant" as const,
      content: "元滝伏流水は苔の岩から水が湧きます。",
      created_at: "2026-11-05",
      meta: { cards },
    },
  ],
  plan,
  snapshot_id: plan?.snapshot_id ?? null,
});

it("天気カードは日付・地域・天気・時間帯の降水確率・気温・出典を出す", () => {
  render(
    <LangProvider initial="ja">
      <WeatherCardView card={weather} />
    </LangProvider>,
  );
  const card = screen.getByTestId("answer-weather-card");
  expect(card).toHaveTextContent("11月7日（土）");
  expect(card).toHaveTextContent("秋田県沿岸");
  expect(card).toHaveTextContent("晴れ時々くもり");
  expect(card).toHaveTextContent("最高 15° / 最低 7°");
  expect(within(card).getByText("6–12時")).toBeInTheDocument();
  expect(within(card).getAllByText(/\d+%/)).toHaveLength(4);
  expect(card).toHaveTextContent("気象庁 11月5日11時発表");
});

it("形の崩れたカードは捨て、天気3枚・場所2枚まで", () => {
  const cards = parseCards([
    { kind: "weather" },
    { kind: "x" },
    weather,
    weather,
    weather,
    weather,
    place,
    place,
    place,
  ]);
  expect(cards.filter((c) => c.kind === "weather")).toHaveLength(3);
  expect(cards.filter((c) => c.kind === "activity")).toHaveLength(2);
  expect(parseCards(null)).toEqual([]);
});

it("保存された返答のカードを復元する。プランが無ければ「プランに入れる」は出さない", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("[]", { status: 200 })),
  );
  render(<ChatScreen onSend={vi.fn()} loadLatest={async () => detail(null, [weather, place])} />);
  expect(await screen.findByTestId("answer-weather-card")).toBeInTheDocument();
  const card = screen.getByTestId("answer-activity-card");
  expect(card).toHaveTextContent("元滝伏流水 散策");
  expect(card).toHaveTextContent("象潟・中島台");
  expect(within(card).queryByRole("button", { name: /プランに入れる/ })).toBeNull();
  fireEvent.click(within(card).getByRole("button", { name: /詳しく見る/ }));
  expect(await screen.findByRole("dialog")).toHaveTextContent("Google マップで開く");
});

it("プランが表示中なら「プランに入れる」で add の操作を送る", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("[]", { status: 200 })),
  );
  const plan = { ...fixture, snapshot_id: 5 } as PlanPayload;
  const postPlan = vi.fn(async () => plan);
  render(
    <ChatScreen
      onSend={vi.fn()}
      loadLatest={async () =>
        detail(plan, [place, { ...place, activity_id: plan.slots[0]!.activity_id!, title: "入っている体験" }])
      }
      postPlan={postPlan}
    />,
  );
  const cards = await screen.findAllByTestId("answer-activity-card");
  // プランに入っている体験には「プランに入れる」を出さない
  expect(within(cards[1]!).queryByRole("button", { name: /プランに入れる/ })).toBeNull();
  fireEvent.click(within(cards[0]!).getByRole("button", { name: "元滝伏流水 散策をプランに入れる" }));
  await waitFor(() => expect(postPlan).toHaveBeenCalledWith(10, place.action));
}, 15000);

it("done で届いたカードを返答の下に置く", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("[]", { status: 200 })),
  );
  const onSend = vi.fn(async (_text: string, handlers: ChatStreamHandlers) => {
    handlers.onConversation?.(10);
    handlers.onToken?.("土曜は晴れ時々くもりの予報です。");
    return { finish_reason: "stop" as const, citations: [], tool_calls: 1, context_chars_used: 0, cards: [weather] };
  });
  render(<ChatScreen onSend={onSend} loadLatest={async () => null} />);
  const input = await screen.findByTestId("chat-input");
  fireEvent.change(input, { target: { value: "土曜の天気は？" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(await screen.findByTestId("answer-weather-card", {}, { timeout: 5000 })).toHaveTextContent("秋田県沿岸");
});
