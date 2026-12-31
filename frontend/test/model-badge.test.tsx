import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ModelBadge } from "../src/app/components/ModelBadge";
import { setCurrentLang } from "../src/app/lib/i18n";
const state = {
  active: "detailed",
  switching: false,
  models: [
    {
      id: "detailed",
      display_name: "Qwen3.8 27B",
      label_ja: "くわしく",
      label_en: "Detailed",
      description_ja: "説明がていねいで正確。返事は少しゆっくり",
      description_en: "thorough and accurate, slower replies",
    },
    {
      id: "fast",
      display_name: "Qwen3.5 9B",
      label_ja: "はやい",
      label_en: "Fast",
      description_ja: "返事が速い軽いモデル",
      description_en: "lightweight, quick replies",
    },
  ],
};
beforeEach(() => {
  setCurrentLang("ja");
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify(state)))),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
it("renders the active model, read-only options, and restores focus on Escape", async () => {
  render(<ModelBadge />);
  const button = await screen.findByRole("button", { name: "Qwen3.8 27B" });
  fireEvent.click(button);
  const rows = screen.getAllByRole("menuitemradio");
  expect(rows[0]).toHaveAttribute("aria-checked", "true");
  expect(rows[1]).toHaveAttribute("aria-disabled", "true");
  expect(rows[0]).toHaveFocus();
  fireEvent.keyDown(rows[0]!, { key: "ArrowDown" });
  expect(rows[1]).toHaveFocus();
  fireEvent.click(rows[1]!);
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(screen.getByText("モデルは管理者が切り替えます")).toBeInTheDocument();
  expect(screen.queryByRole("menuitem")).not.toBeInTheDocument();
  fireEvent.keyDown(rows[1]!, { key: "Escape" });
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  expect(button).toHaveFocus();
  fireEvent.click(button);
  fireEvent.pointerDown(document.body);
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
});
it("shows the admin link only for an admin and supports English", async () => {
  setCurrentLang("en");
  render(<ModelBadge isAdmin />);
  fireEvent.click(await screen.findByRole("button", { name: "Qwen3.8 27B" }));
  expect(screen.getByRole("menuitem", { name: "Change in admin settings" })).toHaveAttribute("href", "/admin");
  expect(screen.getByText("Fast — lightweight, quick replies")).toBeInTheDocument();
});
it("polls while switching and stops when the new active model is ready", async () => {
  vi.mocked(fetch).mockImplementationOnce(() =>
    Promise.resolve(new Response(JSON.stringify({ ...state, switching: true }))),
  );
  render(<ModelBadge />);
  expect(await screen.findByRole("button", { name: "切り替え中…" })).toBeInTheDocument();
  vi.mocked(fetch).mockImplementation(() =>
    Promise.resolve(new Response(JSON.stringify({ ...state, active: "fast" }))),
  );
  await waitFor(() => expect(screen.getByRole("button", { name: "Qwen3.5 9B" })).toBeInTheDocument(), {
    timeout: 4500,
  });
  expect(fetch).toHaveBeenCalledTimes(2);
});
