import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { HomeForest, MOUNTAIN_AT, SNOW_AT } from "../src/app/components/HomeForest";
import { readForest } from "../src/app/lib/forest";
import { LangProvider } from "../src/app/lib/i18n";

vi.mock("../src/app/components/BeechThinking", () => ({ BeechThinking: () => <div data-testid="beech" /> }));

beforeEach(() => localStorage.clear());

function view(showRidge = true) {
  return render(
    <LangProvider initial="ja">
      <HomeForest showRidge={showRidge}>
        <h1>見出し</h1>
      </HomeForest>
    </LangProvider>,
  );
}

it("木を押すたびに稜線に木が植わり、端末に残る", () => {
  view();
  expect(screen.queryAllByTestId("forest-tree")).toHaveLength(0);
  expect(screen.getByRole("button", { name: "ブナの木" })).toBeInTheDocument();
  fireEvent.click(screen.getByTestId("home-tree"));
  fireEvent.click(screen.getByTestId("home-tree"));
  expect(screen.getAllByTestId("forest-tree")).toHaveLength(2);
  expect(readForest()).toBe(2);
});

it("12 本で山が浮かび、30 本で雪が積もる。稜線を出さない画面では木も描かない", () => {
  localStorage.setItem("chokai.forest", String(MOUNTAIN_AT - 1));
  const { rerender } = view();
  expect(screen.getByTestId("empty-ridge")).not.toHaveClass("is-mountain");
  fireEvent.click(screen.getByTestId("home-tree"));
  expect(screen.getByTestId("empty-ridge")).toHaveClass("is-mountain");
  expect(document.querySelector(".forest-snow")).toBeNull();
  for (let i = MOUNTAIN_AT; i < SNOW_AT; i++) fireEvent.click(screen.getByTestId("home-tree"));
  expect(document.querySelector(".forest-snow")).not.toBeNull();
  rerender(
    <LangProvider initial="ja">
      <HomeForest showRidge={false}>
        <h1>見出し</h1>
      </HomeForest>
    </LangProvider>,
  );
  expect(screen.queryByTestId("empty-ridge")).toBeNull();
  // 見出しは木と稜線の間に入る
  expect(screen.getByRole("heading")).toBeInTheDocument();
});

it("localStorage が使えなくても木は増える", () => {
  const original = Storage.prototype.setItem;
  Storage.prototype.setItem = () => {
    throw new Error("blocked");
  };
  try {
    view();
    fireEvent.click(screen.getByTestId("home-tree"));
    expect(screen.getAllByTestId("forest-tree")).toHaveLength(1);
  } finally {
    Storage.prototype.setItem = original;
  }
});
