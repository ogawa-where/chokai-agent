// 地点変更は /plan だけに保存し、新しい snapshot から経路を出す。
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { PlanPanel } from "./PlanPanel";
import fixture from "../../../test/fixtures/plan_ok.json";
import type { Origin, PlanPayload } from "../lib/plan";
import { getOrigins, getCurrentPosition, postRoute, searchPlaces } from "../lib/route";
import { setCurrentLang } from "../lib/i18n";
import { conditionRow, openConditionList, openConditionRow } from "../../../test/helpers/conditions";
vi.mock("../lib/route", () => ({
  getOrigins: vi.fn(),
  searchPlaces: vi.fn(),
  getCurrentPosition: vi.fn(),
  postRoute: vi.fn(),
}));
vi.mock("./PlanMap", () => ({
  default: ({
    pickingOrigin,
    onPickOrigin,
  }: {
    pickingOrigin: boolean;
    onPickOrigin: (p: { lat: number; lon: number }) => void;
  }) => (
    <button
      aria-label="地図"
      onClick={() => pickingOrigin && onPickOrigin({ lat: 39.2, lon: 140.1 })}
    >
      地図
    </button>
  ),
}));
const origin: Origin = {
  kind: "station",
  ref: "ORG-0006",
  label: "道の駅おおうち",
  lat: 39.44,
  lon: 140.08,
  status: "confirmed",
  return_trip: true,
};
const places = [
  {
    id: "ORG-0006",
    label: "道の駅おおうち",
    name_en: "Roadside Station Ouchi",
    kind: "michinoeki",
    lat: 39.44,
    lon: 140.08,
  },
  {
    id: "trail",
    label: "祓川登山口",
    name_en: "Haraigawa Trailhead",
    aliases: ["はらいがわ", "ハライガワ"],
    kind: "trailhead",
    lat: 39.2,
    lon: 140.1,
  },
];
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(getOrigins).mockResolvedValue(places);
  vi.mocked(searchPlaces).mockResolvedValue([{ ...places[1]!, name_en: "Haraigawa Trailhead", category: "登山口", municipality: "" }]);
  vi.mocked(postRoute).mockResolvedValue({ legs: [], origin, error: null });
  vi.mocked(getCurrentPosition).mockResolvedValue(null);
});
function show(readOnly = false, destination?: Origin, missing = false) {
  const onAction = vi.fn();
  const plan = {
    ...fixture,
    plan_state: { ...fixture.plan_state, origin: missing ? null : origin, destination },
  } as PlanPayload;
  const view = render(
    <PlanPanel
      controls={{ plan, onAction, busy: false, error: null }}
      onClose={() => {}}
      conversationId={5}
      snapshotId={42}
      readOnly={readOnly}
    />,
  );
  return { onAction, ...view };
}
// 計画89：経路のシートは条件の一覧の「出発・到着」の行から開く
function open() {
  openConditionRow("origin");
}
function commitRoute(lang: "ja" | "en" = "ja") {
  fireEvent.click(screen.getByRole("button", { name: lang === "ja" ? "決定" : "Done" }));
  fireEvent.click(screen.getByRole("button", { name: lang === "ja" ? "この条件で組み直す" : "Rebuild plan with these conditions" }));
}
function start() {
  fireEvent.click(screen.getByRole("button", { name: /出発地: / }));
}
it("押さずに snapshot の出発地から経路を要求する", async () => {
  show();
  await waitFor(() =>
    expect(postRoute).toHaveBeenCalledWith(
      5,
      42,
      null,
      { mode: "station", ref: "ORG-0006" },
      "driving",
      "auto",
    ),
  );
  expect(screen.getByTestId("condition-summary")).toHaveTextContent(/^道の駅おおうち発・/);
  expect(screen.queryByRole("button", { name: "現在地から" })).toBeNull();
  expect(screen.queryByTestId("plan-change-bar")).toBeNull();
  expect(screen.queryByTestId("plan-undo")).toBeNull();
});
it.each(["祓川", "はらいがわ", "Haraigawa", "ﾊﾗｲｶﾞﾜ", "ＨＡＲＡＩＧＡＷＡ"])(
  "名前と読みを検索APIに送り候補を選ぶ: %s",
  async (query) => {
    const { onAction } = show();
    open();
    start();
    await screen.findByRole("button", { name: /祓川登山口/ });
    fireEvent.change(screen.getByRole("combobox", { name: "ほかの場所を探す" }), {
      target: { value: query },
    });
    const result = await screen.findByRole("option", { name: /祓川登山口/ });
    expect(searchPlaces).toHaveBeenCalledWith(query);
    expect(result).toHaveClass("min-h-11");
    fireEvent.click(result);
    expect(onAction).not.toHaveBeenCalled();
    commitRoute();
    expect(onAction).toHaveBeenCalledWith({ kind: "set_conditions", items: [{ key: "origin", value: "trail" }] });
  },
);
it("到着地に登山口を保存し、次に出発地と同じに戻せる", async () => {
  const { onAction } = show();
  open();
  fireEvent.click(screen.getByRole("switch", { name: "出発地と同じ" }));
  fireEvent.click(await screen.findByRole("button", { name: /祓川登山口/ }));
  expect(onAction).not.toHaveBeenCalled();
  commitRoute();
  expect(onAction).toHaveBeenLastCalledWith({ kind: "set_conditions", items: [{ key: "destination", value: "trail" }] });
  expect(screen.queryByRole("dialog")).toBeNull();
});
it("出発地と同じは destination_same を保存する", () => {
  const { onAction } = show(false, { ...origin, ref: "trail", label: "祓川登山口" });
  open();
  fireEvent.click(screen.getByRole("switch", { name: "出発地と同じ" }));
  expect(onAction).not.toHaveBeenCalled();
  expect(screen.getByRole("switch")).toBeChecked();
  commitRoute();
  expect(onAction).toHaveBeenCalledWith({ kind: "set_conditions", items: [{ key: "destination_same", value: true }] });
  expect(screen.queryByRole("button", { name: /到着地: / })).toBeNull();
});
it.each(["origin", "destination"] as const)(
  "地図で %s を選ぶと tap の値を保存する",
  async (key) => {
    const { onAction } = show();
    open();
    if (key === "origin") start();
    else fireEvent.click(screen.getByRole("switch"));
    fireEvent.click(screen.getByRole("button", { name: "地図をタップして選ぶ" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(
      screen.getByText(
        new RegExp(`地図をタップして${key === "origin" ? "出発地" : "到着地"}`),
      ),
    ).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "地図" }));
    expect(onAction).not.toHaveBeenCalled();
    commitRoute();
    expect(onAction).toHaveBeenCalledWith({ kind: "set_conditions", items: [{ key, value: "tap:39.2,140.1" }] });
    expect(screen.queryByRole("button", { name: "取り消し" })).toBeNull();
  },
);
it("現在地が使えない場合は案内し、条件を送らない", async () => {
  const { onAction } = show();
  open();
  start();
  fireEvent.click(screen.getByRole("button", { name: "現在地" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("位置情報が使えません");
  expect(onAction).not.toHaveBeenCalled();
});
it("現在地と検索候補はそれぞれ here と候補IDを送る", async () => {
  vi.mocked(getCurrentPosition).mockResolvedValue({ lat: 39, lon: 140 });
  const { onAction } = show();
  open();
  start();
  fireEvent.click(screen.getByRole("button", { name: "現在地" }));
  await screen.findByRole("button", { name: "決定" });
  expect(onAction).not.toHaveBeenCalled();
  commitRoute();
  expect(onAction).toHaveBeenCalledWith({ kind: "set_conditions", items: [{ key: "origin", value: "here:39,140" }] });
  open();
  start();
  fireEvent.click(await screen.findByRole("button", { name: /祓川登山口/ }));
  commitRoute();
  expect(onAction).toHaveBeenLastCalledWith({ kind: "set_conditions", items: [{ key: "origin", value: "trail" }] });
});
it("dialog は Esc・外側・閉じるで閉じ、フォーカスを要約の行へ戻す", () => {
  show();
  open();
  expect(screen.getByRole("dialog", { name: "ルートを変更" })).toHaveAttribute(
    "aria-modal",
    "true",
  );
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByTestId("condition-summary")).toHaveFocus();
  open();
  fireEvent.click(screen.getByRole("dialog").parentElement!);
  expect(screen.queryByRole("dialog")).toBeNull();
  open();
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: "プランを閉じる" }),
  );
  expect(screen.queryByRole("dialog")).toBeNull();
});
it("読み取り専用では変更できず、自動経路だけ表示する", async () => {
  show(true);
  expect(screen.getByTestId("condition-summary").tagName).toBe("P");
  expect(screen.queryByRole("button", { name: /変える/ })).toBeNull();
  await waitFor(() => expect(postRoute).toHaveBeenCalledTimes(1));
});
it("英語の候補は英語名を表示する", async () => {
  setCurrentLang("en");
  show();
  open();
  fireEvent.click(screen.getByRole("button", { name: /^Start:/ }));
  expect(
    await screen.findByRole("button", { name: /Haraigawa Trailhead/ }),
  ).toBeInTheDocument();
  expect(screen.queryByText("祓川登山口")).toBeNull();
});

it.each(["ja", "en"] as const)("%s: missing start prompts for a required selection without fetching routes", async (lang) => {
  setCurrentLang(lang);
  const { onAction } = show(false, undefined, true);
  openConditionList();
  expect(conditionRow("origin")).toHaveTextContent(lang === "ja" ? "未選択" : "Not selected");
  open();
  expect(screen.getByRole("combobox")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: lang === "ja" ? "現在地" : "current location" })).toBeInTheDocument();
  fireEvent.click(await screen.findByRole("button", { name: /Haraigawa Trailhead|祓川登山口/ }));
  expect(onAction).not.toHaveBeenCalled();
  commitRoute(lang);
  expect(onAction).toHaveBeenCalledWith({ kind: "set_conditions", items: [{ key: "origin", value: "trail" }] });
  expect(postRoute).not.toHaveBeenCalled();
});
it("移動手段は条件の一覧の行にあり、矢印キーで切り替えられる（地図の下に操作の行を置かない）", async () => {
  setCurrentLang("ja");
  show();
  expect(screen.queryByRole("radio")).toBeNull();
  expect(screen.queryByRole("button", { name: "ルートを変更" })).toBeNull();
  openConditionList();
  expect(screen.getByRole("radiogroup", { name: "移動手段" })).toBeInTheDocument();
  const car = screen.getByRole("radio", { name: "車" });
  const walk = screen.getByRole("radio", { name: "徒歩" });
  expect(car.closest(".condition-row")).toBeInTheDocument();
  expect(conditionRow("origin")).toHaveTextContent("道の駅おおうち発着");
  expect(car).toHaveAttribute("aria-checked", "true");
  car.focus();
  fireEvent.keyDown(car, { key: "ArrowRight" });
  expect(walk).toHaveFocus();
  expect(walk).toHaveAttribute("aria-checked", "true");
  expect(car).toHaveAttribute("tabindex", "-1");
  fireEvent.keyDown(walk, { key: "Home" });
  expect(car).toHaveFocus();
  expect(car).toHaveAttribute("aria-checked", "true");
  await waitFor(() => expect(postRoute).toHaveBeenCalled());
});
it("different terminals name the start and destination", () => {
  setCurrentLang("ja");
  show(false, { ...origin, lat: 39.2, ref: "trail", label: "祓川登山口" });
  openConditionList();
  expect(conditionRow("origin")).toHaveTextContent("道の駅おおうち発・祓川登山口着");
});

it("English route summaries use start and finish labels", async () => {
  setCurrentLang("en");
  const view = show();
  openConditionList();
  await waitFor(() => expect(conditionRow("origin")!.querySelector(".condition-row-value")).toHaveTextContent(/^Roadside Station Ouchi$/));
  expect(screen.getByTestId("condition-summary")).toHaveTextContent(/^From Roadside Station Ouchi · /);
  view.unmount();
  show(false, { ...origin, ref: "trail", lat: 39.2, lon: 140.1 });
  openConditionList();
  await waitFor(() => expect(conditionRow("origin")).toHaveTextContent("Start: Roadside Station Ouchi · Finish: Haraigawa Trailhead"));
  setCurrentLang("ja");
});

it("aligns the long walking notice with the other route rows", async () => {
  vi.mocked(postRoute).mockResolvedValue({ legs: [], origin, error: null, warnings: ["walk_long"] });
  show();
  const note = await screen.findByText("徒歩では遠い区間があります（車の利用を想定した行程です）");
  expect(note).toHaveClass("route-walk-note");
});

it("到着地の下書きはほかの条件とまとめて送り、閉じれば破棄する", () => {
  const { onAction } = show(false, { ...origin, ref: "trail", lat: 39.2 });
  openConditionRow("car");
  fireEvent.click(screen.getByRole("button", { name: "なし" }));
  fireEvent.click(screen.getByRole("button", { name: "決定" }));
  open();
  fireEvent.click(screen.getByRole("switch", { name: "出発地と同じ" }));
  fireEvent.click(screen.getByRole("button", { name: "決定" }));
  expect(onAction).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "この条件で組み直す" }));
  expect(onAction).toHaveBeenCalledExactlyOnceWith({ kind: "set_conditions", items: [
    { key: "destination_same", value: true }, { key: "has_car", value: false },
  ] });
});
