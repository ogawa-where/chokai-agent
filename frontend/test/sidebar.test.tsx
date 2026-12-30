import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Sidebar } from "../src/app/components/Sidebar";
import { setCurrentLang } from "../src/app/lib/i18n";

afterEach(() => vi.useRealTimers());
const rows = [
  { id: 1, title: "今日の相談", started_at: "", last_at: "2026-10-22T00:00:00Z", has_plan: true },
  { id: 2, title: "昨日の相談", started_at: "", last_at: "2026-10-20T16:00:00Z", has_plan: false },
  { id: 3, title: "昔の相談", started_at: "", last_at: "2026-10-01T00:00:00Z", has_plan: false },
];
const saved = {
  id: 4,
  title: "題",
  saved_at: "",
  date: "2026-10-24",
  area: { id: "yuza", name: "遊佐（吹浦・丸池様）" },
  slots_summary: ["午前", "午後"],
};
function props() {
  return {
    currentId: 1,
    busy: false,
    refreshKey: 0,
    onNew: vi.fn(),
    onOpenConversation: vi.fn(),
    onOpenSaved: vi.fn(),
    listConversations: vi.fn().mockResolvedValue(rows),
    listSaved: vi.fn().mockResolvedValue([saved]),
  };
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
  // 「今日」と「プランあり」を並べて「今日のプラン」と読ませない：区切りの点を挟む
  const row = screen.getByText("プランあり").closest('[data-testid="sidebar-conv-row"]')!;
  expect(row.textContent).toMatch(/今日\s*·\s*プランあり/);
  expect(screen.getAllByTestId("sidebar-conv-row")[0]).toHaveAttribute("aria-current", "true");
  expect(screen.getByText("題")).toBeInTheDocument();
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
  for (const button of [
    screen.getByTestId("sidebar-new"),
    ...screen.getAllByTestId("sidebar-conv-row"),
    screen.getByTestId("sidebar-saved-row"),
  ]) {
    expect(button).toBeDisabled();
    fireEvent.click(button);
  }
  expect(p.onNew).not.toHaveBeenCalled();
  expect(p.onOpenConversation).not.toHaveBeenCalled();
  expect(p.onOpenSaved).not.toHaveBeenCalled();
});
it.each([
  { ...saved, date: null },
  { ...saved, area: null },
])("日付か地域が無ければ題を表示", async (item) => {
  render(<Sidebar {...props()} listSaved={async () => [item]} />);
  expect(await screen.findByText("題")).toBeInTheDocument();
});
it("英語の日付とメニュー", async () => {
  setCurrentLang("en");
  render(<Sidebar {...props()} listSaved={async () => [{ ...saved, date: "2026-10-31" }]} />);
  expect(await screen.findByText("題")).toBeInTheDocument();
  expect(screen.getByRole("navigation", { name: "Menu" })).toBeInTheDocument();
});
it.each(["conversations", "saved"])("%s の取得失敗でも他方を表示し、空表示を隠す", async (failed) => {
  const p = props();
  (failed === "conversations" ? p.listConversations : p.listSaved).mockRejectedValue(new Error("offline"));
  render(<Sidebar {...p} />);
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(
    screen.getAllByTestId(failed === "conversations" ? "sidebar-saved-row" : "sidebar-conv-row")[0],
  ).toBeInTheDocument();
  expect(screen.queryByText("まだ登録したプランはありません")).not.toBeInTheDocument();
  expect(screen.queryByText("まだ相談はありません")).not.toBeInTheDocument();
});

it.each(["en", "ja"] as const)("marks server-cut titles in %s without changing accessible titles", async (lang) => {
  setCurrentLang(lang);
  const title = "A".repeat(30);
  render(
    <Sidebar
      {...props()}
      listConversations={async () => [
        { ...rows[0]!, title },
        { ...rows[1]!, title: "B".repeat(29) },
      ]}
    />,
  );
  const cutTitle = await screen.findByText(title);
  expect(cutTitle).toHaveClass("truncate");
  expect(cutTitle).toHaveTextContent(title);
  expect(
    screen.getByRole("button", { name: lang === "ja" ? `${title} のメニュー` : `Menu for ${title}` }),
  ).toBeInTheDocument();
});

it.each([
  ["ja", "新しい相談"],
  ["en", "New conversation"],
] as const)("%s の新しい相談は記号とアイコンなし", async (lang, label) => {
  setCurrentLang(lang);
  render(<Sidebar {...props()} />);
  await screen.findAllByTestId("sidebar-conv-row");
  const button = screen.getByTestId("sidebar-new");
  expect(button.textContent).toBe(label);
  expect(button.querySelector("svg")).toBeNull();
});

it("メニューの矢印・Escと名前の変更・取消", async () => {
  setCurrentLang("ja");
  const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 204 }));
  render(<Sidebar {...props()} />);
  const trigger = await screen.findByRole("button", { name: "今日の相談 のメニュー" });
  fireEvent.click(trigger);
  const pin = screen.getByRole("menuitem", { name: "ピン留め" });
  expect(pin).toHaveFocus();
  fireEvent.keyDown(pin, { key: "ArrowDown" });
  const rename = screen.getByRole("menuitem", { name: "名前を変更" });
  expect(rename).toHaveFocus();
  fireEvent.click(rename);
  const input = screen.getByRole<HTMLInputElement>("textbox", { name: "名前を変更" });
  expect(input.selectionStart).toBe(0);
  expect(input.selectionEnd).toBe(input.value.length);
  fireEvent.change(input, { target: { value: "新しい題" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() =>
    expect(fetcher).toHaveBeenCalledWith(
      expect.stringContaining("/conversations/1"),
      expect.objectContaining({ method: "PATCH", body: JSON.stringify({ title: "新しい題" }) }),
    ),
  );
  await waitFor(() => expect(trigger).not.toBeDisabled());
  fireEvent.click(trigger);
  fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  expect(trigger).toHaveFocus();
  fetcher.mockRestore();
});

it("ピン留めを先頭に分け、登録プランにはピン項目を出さない", async () => {
  setCurrentLang("ja");
  render(<Sidebar {...props()} listConversations={async () => [rows[0]!, { ...rows[1]!, pinned: true }]} />);
  await screen.findByRole("heading", { name: "ピン留め" });
  expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
    "登録したプラン",
    "ピン留め",
    "これまでの相談",
  ]);
  expect(screen.getAllByTestId("sidebar-conv-row")[0]).toHaveTextContent("昨日の相談");
  fireEvent.click(screen.getByRole("button", { name: "題 のメニュー" }));
  expect(screen.queryByRole("menuitem", { name: "ピン留め" })).not.toBeInTheDocument();
  expect(screen.getByRole("menuitem", { name: "削除" })).toHaveClass("text-delete-text");
  fireEvent.pointerDown(document.body);
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
});

it("表示中の相談を確認なしで削除して新規画面へ戻す", async () => {
  const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 204 }));
  const p = props();
  render(<Sidebar {...p} />);
  fireEvent.click(await screen.findByRole("button", { name: "今日の相談 のメニュー" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "削除" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  await waitFor(() => expect(p.onNew).toHaveBeenCalledTimes(1));
  expect(fetcher).toHaveBeenCalledWith(
    expect.stringContaining("/conversations/1"),
    expect.objectContaining({ method: "DELETE" }),
  );
  fetcher.mockRestore();
});

it("改名はEsc・空欄なら保存せず、外側へ移動すると保存する", async () => {
  const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 204 }));
  render(<Sidebar {...props()} />);
  const trigger = await screen.findByRole("button", { name: "題 のメニュー" });
  const edit = () => {
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("menuitem", { name: "名前を変更" }));
    return screen.getByRole("textbox");
  };
  let input = edit();
  fireEvent.change(input, { target: { value: "取消" } });
  fireEvent.keyDown(input, { key: "Escape" });
  expect(fetcher).not.toHaveBeenCalled();
  input = edit();
  fireEvent.change(input, { target: { value: " " } });
  fireEvent.blur(input);
  expect(fetcher).not.toHaveBeenCalled();
  input = edit();
  fireEvent.change(input, { target: { value: "保存した題" } });
  fireEvent.blur(input);
  await waitFor(() =>
    expect(fetcher).toHaveBeenCalledWith(
      expect.stringContaining("/plans/saved/4"),
      expect.objectContaining({ body: JSON.stringify({ title: "保存した題" }) }),
    ),
  );
  fetcher.mockRestore();
});

it("英語の見出しは Pinned、メニューは Pin / Unpin", async () => {
  setCurrentLang("en");
  render(<Sidebar {...props()} listConversations={async () => [rows[0]!, { ...rows[1]!, pinned: true }]} />);
  await screen.findByRole("heading", { name: "Pinned", level: 2 });
  fireEvent.click(screen.getByRole("button", { name: "Menu for 今日の相談" }));
  expect(screen.getByRole("menuitem", { name: "Pin" })).toBeInTheDocument();
  fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
  fireEvent.click(screen.getByRole("button", { name: "Menu for 昨日の相談" }));
  expect(screen.getByRole("menuitem", { name: "Unpin" })).toBeInTheDocument();
});

it("ピン留めがなければ見出しを出さない", async () => {
  render(<Sidebar {...props()} />);
  await screen.findByText("今日の相談");
  expect(screen.queryByRole("heading", { name: "ピン留め" })).toBeNull();
});

it("4・12・30秒で再取得し、refresh と unmount で旧タイマーを破棄する", async () => {
  vi.useFakeTimers();
  const p = props();
  const view = render(<Sidebar {...p} />);
  await act(async () => {});
  for (const [delay, calls] of [
    [3999, 1],
    [1, 2],
    [7999, 2],
    [1, 3],
    [17999, 3],
    [1, 4],
  ]) {
    p.listConversations.mockResolvedValue([{ ...rows[0]!, title: calls === 4 ? "自動の題" : "仮題" }]);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(delay!);
    });
    expect(p.listConversations).toHaveBeenCalledTimes(calls!);
  }
  expect(screen.getByTestId("sidebar-conv-row")).toHaveTextContent("自動の題");
  view.rerender(<Sidebar {...p} refreshKey={1} />);
  await act(async () => {});
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1000);
  });
  view.rerender(<Sidebar {...p} refreshKey={2} />);
  await act(async () => {});
  await act(async () => {
    await vi.advanceTimersByTimeAsync(3000);
  });
  expect(p.listConversations).toHaveBeenCalledTimes(6);
  view.unmount();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(30000);
  });
  expect(p.listConversations).toHaveBeenCalledTimes(6);
});

it("読込失敗から両一覧を再取得できる", async () => {
  const p = props();
  p.listSaved.mockRejectedValueOnce(new Error("offline"));
  render(<Sidebar {...p} />);
  fireEvent.click(await screen.findByRole("button", { name: "もう一度読み込む" }));
  await waitFor(() => expect(p.listSaved).toHaveBeenCalledTimes(2));
  expect(await screen.findByText("題")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("F8: セッション切れ（401）で削除・改名・ピンに失敗したら、リストを読み込めませんとは出さず、ログイン画面へ戻す", async () => {
  setCurrentLang("ja");
  const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("", { status: 401 }));
  const onAuthError = vi.fn();
  render(<Sidebar {...props()} onAuthError={onAuthError} />);
  fireEvent.click(await screen.findByRole("button", { name: "昨日の相談 のメニュー" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "削除" }));
  await waitFor(() => expect(onAuthError).toHaveBeenCalledTimes(1));
  expect(screen.queryByText("リストを読み込めません")).toBeNull();
  fetcher.mockRestore();
});

it("F7: 登録したプランを削除（と元に戻す）したら、画面へ知らせる（登録済みの表示を戻すため）", async () => {
  setCurrentLang("ja");
  const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 204 }));
  const onSavedChanged = vi.fn();
  const getSaved = vi.fn().mockResolvedValue({ id: 4, snapshot_id: 77 });
  render(<Sidebar {...props()} onSavedChanged={onSavedChanged} getSaved={getSaved} />);
  fireEvent.click(await screen.findByRole("button", { name: "題 のメニュー" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "削除" }));
  await waitFor(() => expect(onSavedChanged).toHaveBeenCalledTimes(1));
  expect(onSavedChanged).toHaveBeenCalledWith(77); // 消した登録の snapshot を知らせる
  fetcher.mockRestore();
});
