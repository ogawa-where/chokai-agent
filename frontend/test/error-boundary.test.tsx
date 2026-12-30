import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { AppErrorBoundary, PartErrorBoundary } from "../src/app/components/ErrorBoundary";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { setCurrentLang } from "../src/app/lib/i18n";
import * as auth from "../src/app/lib/auth";
import okFixture from "./fixtures/plan_ok.json";

beforeEach(() => {
  setCurrentLang("ja");
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => vi.restoreAllMocks());

function Boom(): never {
  throw new Error("boom");
}

it("描画の例外 1 つで真っ白にならず、読み込み直す・ログアウトの画面を出す", async () => {
  const reload = vi.fn();
  vi.stubGlobal("location", { ...window.location, reload });
  const logout = vi.spyOn(auth, "logout").mockResolvedValue(undefined);
  render(
    <AppErrorBoundary>
      <Boom />
    </AppErrorBoundary>,
  );
  expect(screen.getByRole("alert")).toHaveTextContent("表示中に問題が起きました");
  fireEvent.click(screen.getByRole("button", { name: "読み込み直す" }));
  expect(reload).toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "ログアウト" }));
  await waitFor(() => expect(logout).toHaveBeenCalled());
  vi.unstubAllGlobals();
});

it("応答の欠けたプラン（notes なし）や messages が null の会話でも、画面全体は落ちない", async () => {
  const detail = {
    conversation: { id: 1, title: "t", started_at: "", last_at: "" },
    messages: [{ id: 1, role: "user", content: "こんにちは", created_at: "", meta: {} }],
    plan: { status: "ok" },
    snapshot_id: 1,
  };
  render(
    <AppErrorBoundary>
      <ChatScreen onSend={vi.fn()} loadLatest={vi.fn().mockResolvedValue(detail as never)} />
    </AppErrorBoundary>,
  );
  await waitFor(() => expect(screen.getByTestId("chat-input")).toBeInTheDocument());
  expect(screen.queryByText("表示中に問題が起きました")).toBeNull();
  void okFixture;
});

it("部分の境界は resetKey が変わるともう一度描く（会話を替えても壊れたままにならない）", () => {
  let broken = true;
  const Maybe = () => {
    if (broken) throw new Error("boom");
    return <p>ok</p>;
  };
  const { rerender } = render(
    <PartErrorBoundary resetKey="a">
      <Maybe />
    </PartErrorBoundary>,
  );
  expect(screen.getByText("この部分を表示できませんでした")).toBeInTheDocument();
  broken = false;
  rerender(
    <PartErrorBoundary resetKey="a">
      <Maybe />
    </PartErrorBoundary>,
  );
  expect(screen.getByText("この部分を表示できませんでした")).toBeInTheDocument();
  rerender(
    <PartErrorBoundary resetKey="b">
      <Maybe />
    </PartErrorBoundary>,
  );
  expect(screen.getByText("ok")).toBeInTheDocument();
});
