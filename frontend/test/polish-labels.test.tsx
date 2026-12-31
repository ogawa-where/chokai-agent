// 英語の条件シートの「出発・到着」の値に余分なコロンが出ない／案カードの小見出しが受け答えで途切れない。
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConditionSummary } from "../src/app/components/ConditionList";
import { PlanSummaryCard } from "../src/app/components/PlanPanel";
import { LangProvider, setCurrentLang } from "../src/app/lib/i18n";
import type { PlanPayload } from "../src/app/lib/plan";
import { conditionRow, openConditionList } from "./helpers/conditions";
import fixture from "./fixtures/plan_ok.json";

vi.mock("../src/app/lib/route", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/app/lib/route")>()),
  getOrigins: async () => [{ id: "ORG-0001", label: "道の駅象潟", name_en: "Roadside Station Kisakata Nemu-no-Oka" }],
}));
vi.mock("../src/app/components/PlanMap", () => ({ default: () => <div /> }));
afterEach(() => {
  cleanup();
  setCurrentLang("ja");
});

async function withOrigin(lang: "ja" | "en") {
  setCurrentLang(lang);
  const plan = structuredClone(fixture) as PlanPayload;
  plan.plan_state.origin = {
    kind: "station",
    ref: "ORG-0001",
    label: "道の駅象潟",
    name_en: "Roadside Station Kisakata Nemu-no-Oka",
    lat: 39.2,
    lon: 139.9,
    status: "confirmed",
    return_trip: true,
  } as never;
  render(
    <LangProvider initial={lang}>
      <ConditionSummary plan={plan} disabled={false} onAction={vi.fn()} />
    </LangProvider>,
  );
  openConditionList();
  if (lang === "en") await waitFor(() => expect(conditionRow("origin")!.textContent).toContain("Roadside"));
  return conditionRow("origin")!.querySelector(".condition-row-value")?.textContent ?? "";
}
it("英語の出発・到着の値は場所の名前だけ（先頭にコロンを付けない）", async () => {
  expect(await withOrigin("en")).toBe("Roadside Station Kisakata Nemu-no-Oka");
});
it("日本語の出発・到着の値は今のまま", async () => {
  expect(await withOrigin("ja")).toBe("道の駅象潟発着");
});

function card(lang: "ja" | "en", note: string, preferences: string[]) {
  const plan = structuredClone(fixture) as PlanPayload;
  Object.assign(plan, { proposal_no: 2, proposal_note: note });
  plan.plan_state.preferences = preferences as never;
  render(
    <LangProvider initial={lang}>
      <PlanSummaryCard plan={plan} onOpen={vi.fn()} />
    </LangProvider>,
  );
  return screen.getByTestId("plan-proposal-label");
}
it("好みの受け答えは取り込んだ好みの名前にし、二行まで折り返す", () => {
  const el = card("en", "Got it — you prefer a qu", ["quiet"]);
  expect(el.textContent).toBe("Proposal 2 — A quieter day");
  expect(el.className).toContain("line-clamp-2");
});
it("日本語も受け答えを好みの名前に置き換える", () => {
  expect(card("ja", "静かに過ごしたいのですね", ["quiet"]).textContent).toBe("案2 — 静かに過ごしたい");
});
it("ほかの変更の一言はそのまま", () => {
  expect(card("en", "Added Mototaki Spring Wa", ["quiet"]).textContent).toBe("Proposal 2 — Added Mototaki Spring Wa…");
});

function cardWith(lang: "ja" | "en", note: string, changeNote?: string) {
  cleanup();
  const plan = structuredClone(fixture) as PlanPayload;
  Object.assign(plan, { proposal_no: 3, proposal_note: note, change_note: changeNote });
  plan.plan_state.preferences = [];
  render(
    <LangProvider initial={lang}>
      <PlanSummaryCard plan={plan} onOpen={vi.fn()} />
    </LangProvider>,
  );
  return screen.getByTestId("plan-proposal-label").textContent;
}
it("change_note があれば先頭文を使い、括弧書きと句点を落とす（英語）", () => {
  expect(
    cardWith(
      "en",
      "Added Mototaki Spring Wa",
      "Added Mototaki Spring Water Walk in the afternoon (back at 16:05). Lunch moved.",
    ),
  ).toBe("Proposal 3 — Added Mototaki Spring Water Walk in the afternoon");
});
it("change_note があれば先頭文を使い、括弧書きと句点を落とす（日本語）", () => {
  expect(
    cardWith("ja", "午後に元滝伏流水を入れました（帰着 16", "午後に元滝伏流水を入れました（帰着 16:05）。次の文。"),
  ).toBe("案3 — 午後に元滝伏流水を入れました");
});
it("change_note が無く24字で切れているときは「…」を足す", () => {
  expect(cardWith("en", "Added Mototaki Spring Wa")).toBe("Proposal 3 — Added Mototaki Spring Wa…");
  expect(cardWith("en", "Dropped the lunch stop")).toBe("Proposal 3 — Dropped the lunch stop");
});

it("24字で括弧書きの途中まで切れた一言は、括弧書きを落として「（…」で終わらせない", () => {
  expect(cardWith("ja", "「丸池様・牛渡川 周辺散策」を候補に戻しました（")).toBe(
    "案3 — 「丸池様・牛渡川 周辺散策」を候補に戻しました",
  );
  expect(cardWith("ja", "「丸池様」を候補に戻しました（案2")).toBe("案3 — 「丸池様」を候補に戻しました");
});
