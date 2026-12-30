// 日英の行程と詳細、安全の入口を確認する。
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { PlanItinerary } from "../src/app/components/PlanItinerary";
import { LangProvider } from "../src/app/lib/i18n";
import type { PlanPayload } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";
const plan = fixture as unknown as PlanPayload;
describe("行程だけのプラン", () => {
  it.each(["ja", "en"] as const)("%s: カードから詳細を開き、理由を選んで外す", (lang) => {
    const onAction = vi.fn();
    render(
      <LangProvider initial={lang}>
        <PlanItinerary plan={plan} onAction={onAction} />
      </LangProvider>,
    );
    expect(screen.queryByTestId("plan-assumptions")).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
    const card = screen.getAllByTestId("plan-slot-card")[2]!;
    expect(card).toHaveTextContent(plan.slots[2]!.title);
    expect(card.closest('[data-testid="timeline-row"]')).toHaveTextContent(plan.slots[2]!.start);
    expect(card).toHaveTextContent(plan.slots[2]!.reason!.clauses![0]!);
    expect(within(card).getByTestId("plan-verdict")).toBeInTheDocument();
    expect(within(card).queryByTestId("plan-notice")).toBeNull();
    fireEvent.click(within(card).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: /詳しく見る|View details/ }));
    const sheet = screen.getByRole("dialog", { name: plan.slots[2]!.title });
    expect(within(sheet).getAllByTestId("plan-notice").length).toBeGreaterThan(0);
    expect(within(sheet).getAllByRole("link").length).toBeGreaterThan(0);
    fireEvent.click(within(sheet).getByRole("button", { name: lang === "ja" ? /を外す$/ : /Remove/ }));
    const reasons = screen.getByTestId("plan-remove-reasons");
    fireEvent.click(within(reasons).getAllByRole("button")[0]!);
    expect(onAction).toHaveBeenCalledWith({
      kind: "remove",
      activity_id: plan.slots[2]!.activity_id,
      reason: "not_interested",
    });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("中止を強調し、件数の行から全文を読む", () => {
    const p = {
      ...plan,
      day_checks: [{ ...plan.day_checks[0]!, level: "stop" as const }],
    };
    render(
      <LangProvider initial="ja">
        <PlanItinerary plan={p} onAction={vi.fn()} />
      </LangProvider>,
    );
    const line = screen.getByTestId("plan-notices-line");
    expect(line).toHaveTextContent("当日の注意 1 件");
    expect(line).not.toHaveTextContent("入れなかった体験");
    expect(line).toHaveAttribute("data-level", "stop");
    fireEvent.click(line);
    expect(screen.getByRole("dialog")).toHaveTextContent(p.day_checks[0]!.what);
    // 入れなかった体験は画面に出さない（データは残し、聞かれたら答える）
    expect(screen.queryByTestId("plan-excluded")).toBeNull();
    expect(screen.getByRole("dialog")).not.toHaveTextContent(p.excluded[0]!.title);
  });
  it("入れなかった体験の中止だけでは赤くせず、当日の注意だけを開いて出す", () => {
    const p = {
      ...plan,
      day_checks: [{ ...plan.day_checks[0]!, level: "check" as const }],
      excluded: plan.excluded.map((x) => ({
        ...x,
        reason: { ...x.reason, level: "stop" as const },
      })),
    };
    render(
      <LangProvider initial="ja">
        <PlanItinerary plan={p} onAction={vi.fn()} />
      </LangProvider>,
    );
    const line = screen.getByTestId("plan-notices-line");
    expect(line).not.toHaveAttribute("data-level");
    fireEvent.click(line);
    expect(screen.getByTestId("plan-day-checks")).toBeVisible();
    expect(screen.queryByTestId("plan-excluded")).toBeNull();
  });
  it("個別の注意が0件でも当日の確認を残し、昼食は時刻付きの行", () => {
    const lunch = {
      ...plan.slots[0]!,
      no: 0,
      kind: "lunch_placeholder" as const,
      activity_id: null,
      title: "昼食・休憩",
    };
    render(<PlanItinerary plan={{ ...plan, day_checks: [], excluded: [], slots: [lunch] }} onAction={vi.fn()} />);
    expect(screen.getByTestId("plan-notices-line")).toHaveTextContent("当日の注意 1 件");
    fireEvent.click(screen.getByTestId("plan-notices-line"));
    expect(screen.getByTestId("plan-day-checks")).toHaveTextContent(
      "通行止め・季節閉鎖・クマの出没は当日に確認してください。",
    );
    expect(screen.getByTestId("timeline-row")).toHaveTextContent(`${lunch.start}昼食・休憩`);
    expect(within(screen.getByTestId("plan-slot-card")).queryByRole("button")).toBeNull();
  });
  it.each(["ja", "en"] as const)("%s: 雨の予報と読み取り専用の詳細", (lang) => {
    render(
      <LangProvider initial={lang}>
        <PlanItinerary
          plan={{ ...plan, mode: "rain", weather: { ...plan.weather, text: "雨" } }}
          readOnly
          onAction={vi.fn()}
        />
      </LangProvider>,
    );
    expect(screen.getByTestId("plan-weather")).toHaveAttribute(
      "aria-label",
      expect.stringContaining(lang === "ja" ? "雨" : "Rain"),
    );
    fireEvent.click(within(screen.getAllByTestId("plan-slot-card")[2]!).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: /詳しく見る|View details/ }));
    const sheet = screen.getByRole("dialog");
    expect(within(sheet).getAllByRole("link").length).toBeGreaterThan(0);
    expect(within(sheet).queryByRole("button", { name: lang === "ja" ? /を外す$/ : /Remove/ })).toBeNull();
  });
});

it("地図の注記以外の注意（冬の通行止めなど）は行程に残す", () => {
  const plan = structuredClone(fixture) as unknown as PlanPayload;
  plan.notes = [...plan.notes, "冬期は鳥海ブルーラインが通行止めのため、山の体験は入れていません。"];
  render(
    <LangProvider initial="ja">
      <PlanItinerary plan={plan} onAction={vi.fn()} />
    </LangProvider>,
  );
  expect(screen.getByTestId("plan-notes")).toHaveTextContent("冬期は鳥海ブルーライン");
});
it("要確認の判定は、詳細にも理由の1行を出す", () => {
  const plan = structuredClone(fixture) as unknown as PlanPayload;
  const i = plan.slots.findIndex((s) => s.kind === "activity");
  plan.slots[i] = { ...plan.slots[i]!, verdict: "check", notices: [], access_notes: [] };
  render(
    <LangProvider initial="ja">
      <PlanItinerary plan={plan} onAction={vi.fn()} />
    </LangProvider>,
  );
  const card = screen.getAllByTestId("plan-slot-card")[i]!;
  fireEvent.click(within(card).getByRole("button"));
  fireEvent.click(screen.getByRole("button", { name: /詳しく見る|View details/ }));
  expect(screen.getByTestId("plan-verdict-detail")).toHaveTextContent("当日の確認が必要です");
});
it("英語の要確認の理由はコロンを半角にする", () => {
  const plan = structuredClone(fixture) as unknown as PlanPayload;
  const i = plan.slots.findIndex((s) => s.kind === "activity");
  plan.slots[i] = { ...plan.slots[i]!, verdict: "check", notices: [], access_notes: [] };
  render(
    <LangProvider initial="en">
      <PlanItinerary plan={plan} onAction={vi.fn()} />
    </LangProvider>,
  );
  fireEvent.click(within(screen.getAllByTestId("plan-slot-card")[i]!).getByRole("button"));
  fireEvent.click(screen.getByRole("button", { name: /詳しく見る|View details/ }));
  expect(screen.getByTestId("plan-verdict-detail")).toHaveTextContent("Check: Needs checking on the day");
});

describe("嗜好に結びついた理由", () => {
  it.each(["ja", "en"] as const)("%s: カードは最初の句、詳細は全文と条件の印", (lang) => {
    const p = structuredClone(plan);
    const clauses =
      lang === "ja"
        ? ["滝・湧水がお好きとのことなので", "体力『らく』に合わせて平らな道です"]
        : ["You like waterfalls and springs", "A flat path matches your easy pace"];
    const fits =
      lang === "ja"
        ? [
            { key: "interest", label: "滝・湧水" },
            { key: "effort", label: "らく" },
          ]
        : [
            { key: "interest", label: "Waterfalls & springs" },
            { key: "effort", label: "Easy" },
          ];
    const text = clauses.join(lang === "ja" ? "。" : ". ");
    p.slots[0]!.reason = { code: "interest", text, clauses, fits, codes: ["interest", "effort"] };
    render(
      <LangProvider initial={lang}>
        <PlanItinerary plan={p} onAction={vi.fn()} />
      </LangProvider>,
    );
    const card = screen.getAllByTestId("plan-slot-card")[0]!;
    expect(within(card).getByText(clauses[0]!)).toHaveClass("line-clamp-2");
    expect(card).not.toHaveTextContent(clauses[1]!);
    expect(within(card).queryByTestId("plan-reason-fits")).toBeNull();
    fireEvent.click(within(card).getByRole("button"));
    fireEvent.click(screen.getByRole("button", { name: /詳しく見る|View details/ }));
    const sheet = within(screen.getByRole("dialog"));
    expect(sheet.getByText(text)).toBeInTheDocument();
    expect(sheet.getByText(lang === "ja" ? "合っている条件" : "Matches")).toBeInTheDocument();
    const row = sheet.getByTestId("plan-reason-fits");
    for (const fit of fits) {
      expect(within(row).getByText(`✓ ${fit.label}`)).toHaveAttribute("data-key", fit.key);
    }
  });

  it.each(["ja", "en"] as const)("%s: 古い理由と空の句・条件でも表示できる", (lang) => {
    const p = structuredClone(plan);
    const text = lang === "ja" ? "所要時間が行程に収まるので" : "Fits the time available";
    p.slots[0]!.reason = { code: "none", text };
    p.slots[1]!.reason = { code: "none", text, clauses: [], fits: [], codes: [] };
    render(
      <LangProvider initial={lang}>
        <PlanItinerary plan={p} onAction={vi.fn()} />
      </LangProvider>,
    );
    for (const card of screen.getAllByTestId("plan-slot-card").slice(0, 2)) {
      expect(card).toHaveTextContent(text);
      fireEvent.click(within(card).getByRole("button"));
      fireEvent.click(screen.getByRole("button", { name: /詳しく見る|View details/ }));
      const sheet = within(screen.getByRole("dialog"));
      expect(sheet.getByText(text)).toBeInTheDocument();
      expect(sheet.queryByTestId("plan-reason-fits")).toBeNull();
      expect(sheet.queryByText(lang === "ja" ? "合っている条件" : "Matches")).toBeNull();
      fireEvent.keyDown(document, { key: "Escape" });
    }
  });
});

// 森と湧水：活動・昼食とも時間帯の帯を表示する。
it("各行に午前・昼・午後の時間帯を付ける", () => {
  render(<PlanItinerary plan={plan} onAction={vi.fn()} />);
  const rows = screen.getAllByTestId("plan-slot-card");
  expect(rows).toHaveLength(plan.slots.length);
  for (const row of rows) {
    const slot = plan.slots.find((s) => String(s.no) === row.dataset.no)!;
    expect(row).toHaveAttribute("data-slot", slot.slot);
  }
  expect(new Set(rows.map((row) => row.dataset.slot))).toEqual(new Set(["morning", "lunch", "afternoon"]));
});

it("活動・移動・昼食の全行に開始時刻の列がある", () => {
  render(
    <LangProvider initial="ja">
      <PlanItinerary plan={plan} onAction={vi.fn()} />
    </LangProvider>,
  );
  const rows = screen.getAllByTestId("plan-slot-card");
  expect(rows).toHaveLength(plan.slots.length);
  rows.forEach((row, i) => {
    expect(row.closest('[data-testid="timeline-row"]')?.querySelector("time")?.textContent).toBe(plan.slots[i]!.start);
    expect(row).toHaveTextContent(plan.slots[i]!.title);
    const no = row.querySelector(".slot-no");
    if (no) expect(no).toHaveAttribute("aria-hidden", "true");
  });
});

it("長い題名も全文を残し、注意札とは別の行に置く", () => {
  render(
    <LangProvider initial="ja">
      <PlanItinerary plan={plan} onAction={vi.fn()} />
    </LangProvider>,
  );
  const title = screen.getByText(plan.slots[0]!.title, { selector: ".slot-title" });
  expect(title.textContent).toBe(plan.slots[0]!.title);
  expect(title.parentElement).toHaveClass("slot-title-row");
  expect(title.className).not.toMatch(/line-clamp|truncate/);
});

it("移動がある行程でも移動時間の注記は常設しない", () => {
  const movingPlan = { ...plan, slots: plan.slots.map((s) => ({ ...s, travel_minutes: 10 })) };
  const { rerender } = render(
    <LangProvider initial="ja">
      <PlanItinerary plan={movingPlan} onAction={vi.fn()} showHeading={false} />
    </LangProvider>,
  );
  expect(screen.getAllByTestId("timeline-leg").length).toBeGreaterThan(1);
  expect(screen.queryByTestId("plan-travel-note")).toBeNull();
  rerender(
    <LangProvider initial="ja">
      <PlanItinerary plan={plan} onAction={vi.fn()} />
    </LangProvider>,
  );
  expect(screen.queryByTestId("plan-travel-note")).toBeNull();
});
