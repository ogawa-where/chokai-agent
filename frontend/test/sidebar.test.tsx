import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Sidebar } from "../src/app/components/Sidebar";
import { setCurrentLang } from "../src/app/lib/i18n";

afterEach(() => vi.useRealTimers());
const rows = [
  { id: 1, title: "今日の相談", started_at: "", last_at: "2026-10-22T00:00:00Z", has_plan: true },
  { id: 2, title: "昨日の相談", started_at: "", last_at: "2026-10-20T16:00:00Z", has_plan: false },
  { id: 3, title: "昔の相談", started_at: "", last_at: "2026-10-01T00:00:00Z", has_plan: false },
];
const saved = { id: 4, title: "題", saved_at: "", date: "2026-10-24", area: { id: "yuza", name: "遊佐（吹浦・丸池様）" }, slots_summary: ["午前", "午後"] };
function props() {
  return { currentId: 1, busy: false, refreshKey: 0, onNew: vi.fn(), onOpenConversation: vi.fn(), onOpenSaved: vi.fn(), listConversations: vi.fn().mockResolvedValue(rows), listSaved: vi.fn().mockResolvedValue([saved]) };
}
it("一覧・JSTの日付・今の会話・プランの日付と枠を表示し、両一覧を再取得する", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-10-21T16:00:00Z"));
  const p = props();
  const view = render(<Sidebar {...p} />);
  expect(await screen.findByText("今日")).toBeInTheDocument();
  expect(screen.getByText("昨日")).toBeInTheDocument();
  expect(screen.getByText("10/1")).toBeInTheDocument();
  expect(screen.getByText("プランあり")).toBeInTheDocument();
  expect(screen.getAllByTestId("sidebar-conv-row")[0]).toHaveAttribute("aria-current", "true");
  expect(screen.getByText("10/24（土） 遊佐（吹浦・丸池様）")).toBeInTheDocument();
  expect(screen.getByText("午前 → 午後")).toBeInTheDocument();
  fireEvent.click(screen.getByTestId("sidebar-saved-row"));
  expect(p.onOpenSaved).toHaveBeenCalledWith(4);
  view.rerender(<Sidebar {...p} refreshKey={1} />);
  await waitFor(() => expect(p.listSaved).toHaveBeenCalledTimes(2));
  expect(p.listConversations).toHaveBeenCalledTimes(2);
});
it("空の一覧", async () => {
  render(<Sidebar {...props()} listConversations={async () => []} listSaved={async () => []} />);
  expect(await screen.findByText("まだ登録したプランはありません")).toBeInTheDocument();
  expect(screen.getByText("まだ相談はありません")).toBeInTheDocument();
});
it("送信中は新規・会話・保存行を無効にする", async () => {
  const p = props();
  render(<Sidebar {...p} busy />);
  await screen.findByText("今日の相談");
  for (const button of [screen.getByTestId("sidebar-new"), ...screen.getAllByTestId("sidebar-conv-row"), screen.getByTestId("sidebar-saved-row")]) {
    expect(button).toBeDisabled();
    fireEvent.click(button);
  }
  expect(p.onNew).not.toHaveBeenCalled();
  expect(p.onOpenConversation).not.toHaveBeenCalled();
  expect(p.onOpenSaved).not.toHaveBeenCalled();
});
it.each([{ ...saved, date: null }, { ...saved, area: null }])("日付か地域が無ければ題を表示", async (item) => {
  render(<Sidebar {...props()} listSaved={async () => [item]} />);
  expect(await screen.findByText("題")).toBeInTheDocument();
});
it("英語の日付とメニュー", async () => {
  setCurrentLang("en");
  render(<Sidebar {...props()} listSaved={async () => [{ ...saved, date: "2026-10-31" }]} />);
  expect(await screen.findByText("Sat, Oct 31 遊佐（吹浦・丸池様）")).toBeInTheDocument();
  expect(screen.getByRole("navigation", { name: "Menu" })).toBeInTheDocument();
});
it.each(["conversations", "saved"])("%s の取得失敗でも他方を表示し、空表示を隠す", async (failed) => {
  const p = props();
  (failed === "conversations" ? p.listConversations : p.listSaved).mockRejectedValue(new Error("offline"));
  render(<Sidebar {...p} />);
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.getAllByTestId(failed === "conversations" ? "sidebar-saved-row" : "sidebar-conv-row")[0]).toBeInTheDocument();
  expect(screen.queryByText("まだ登録したプランはありません")).not.toBeInTheDocument();
  expect(screen.queryByText("まだ相談はありません")).not.toBeInTheDocument();
});

it.each(["en", "ja"] as const)("marks server-cut titles in %s without changing accessible titles", async (lang) => {
  setCurrentLang(lang);
  const title = "A".repeat(30);
  render(<Sidebar {...props()} listConversations={async () => [
    { ...rows[0], title }, { ...rows[1], title: "B".repeat(29) },
  ]} />);
  const cutTitle = await screen.findByText(title);
  expect(cutTitle).toHaveClass("truncate");
  expect(cutTitle.parentElement).toHaveTextContent(`${title}…`);
  expect(cutTitle.nextElementSibling).toHaveAttribute("aria-hidden", "true");
  expect(screen.getByText("B".repeat(29)).nextElementSibling).toBeNull();
});

it.each([['ja', '新しい相談'], ['en', 'New conversation']] as const)("%s の新しい相談は記号とアイコンなし", async (lang, label) => {
  setCurrentLang(lang);
  render(<Sidebar {...props()} />);
  await screen.findAllByTestId("sidebar-conv-row");
  const button = screen.getByTestId("sidebar-new");
  expect(button.textContent).toBe(label);
  expect(button.querySelector("svg")).toBeNull();
});
