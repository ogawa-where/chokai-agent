import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../src/app/App";
import { TopScreen } from "../src/app/components/TopScreen";
import { DICTIONARY, LangProvider, type Lang } from "../src/app/lib/i18n";

afterEach(() => vi.restoreAllMocks());

describe("TopScreen", () => {
  for (const lang of ["ja", "en"] as const) {
    it(`renders the introduction, example and notes in ${lang}`, () => {
      render(<LangProvider initial={lang}><TopScreen onRegister={vi.fn()} onLogin={vi.fn()} /></LangProvider>);
      expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(DICTIONARY["app.name"][lang]);
      for (const key of ["top.lead", "top.user", "top.assistant", "top.talk_body", "top.plan_body", "top.map_body", "top.research", "chat.disclaimer"] as const) {
        expect(screen.getByText(DICTIONARY[key][lang])).toBeVisible();
      }
      expect(screen.getByText(DICTIONARY["top.user"][lang])).toHaveClass("bubble-user");
      expect(screen.getByText(DICTIONARY["top.assistant"][lang])).toHaveClass("bubble-assistant");
      expect(document.title).toBe(DICTIONARY["app.name"][lang]);
    });
  }

  it("switches languages in both directions", () => {
    render(<LangProvider initial="ja"><TopScreen onRegister={vi.fn()} onLogin={vi.fn()} /></LangProvider>);
    for (const [label, lang] of [["EN", "en"], ["JA", "ja"]] as [string, Lang][]) {
      fireEvent.click(screen.getByRole("button", { name: label }));
      expect(screen.getByRole("button", { name: label })).toHaveAttribute("aria-pressed", "true");
      expect(screen.getByText(DICTIONARY["top.lead"][lang])).toBeVisible();
      expect(document.documentElement.lang).toBe(lang);
    }
  });

  for (const [label, path, field] of [
    ["はじめる", "/register", "呼び名（次回のログインに使います）"],
    ["登録済みの方はこちら", "/login", "登録した呼び名"],
  ]) {
    it(`navigates to ${path}`, async () => {
      window.history.replaceState(null, "", "/");
      vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 401 }));
      render(<App />);
      fireEvent.click(await screen.findByRole("button", { name: label }));
      expect(await screen.findByLabelText(field)).toBeVisible();
      expect(window.location.pathname).toBe(path);
    });
  }
});
