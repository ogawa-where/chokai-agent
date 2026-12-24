import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../src/app/App";
import { TopScreen } from "../src/app/components/TopScreen";
import { DICTIONARY, LangProvider, type Lang } from "../src/app/lib/i18n";

afterEach(() => vi.restoreAllMocks());

describe("TopScreen", () => {
  for (const lang of ["ja", "en"] as const) {
    it(`renders the start screen and research note in ${lang}`, () => {
      render(
        <LangProvider initial={lang}>
          <TopScreen onRegister={vi.fn()} onLogin={vi.fn()} />
        </LangProvider>,
      );
      expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
        DICTIONARY["app.name"][lang],
      );
      for (const key of ["top.lead", "top.research"] as const) {
        expect(screen.getByText(DICTIONARY[key][lang])).toBeVisible();
      }
      expect(document.title).toBe(DICTIONARY["app.name"][lang]);
    });
  }

  it("renders without React prop warnings (fetchpriority is passed lowercase on React 18)", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    render(
      <LangProvider initial="ja">
        <TopScreen onRegister={vi.fn()} onLogin={vi.fn()} />
      </LangProvider>,
    );
    expect(error.mock.calls.filter(c => String(c[0]).includes("React does not recognize"))).toEqual([]);
    error.mockRestore();
  });

  for (const lang of ["ja", "en"] as const) {
    it(`renders the AI illustration and caption without photo credits or removed section headings in ${lang}`, () => {
      const { container } = render(
        <LangProvider initial={lang}>
          <TopScreen onRegister={vi.fn()} onLogin={vi.fn()} />
        </LangProvider>,
      );
      const images = screen.getAllByRole("img");
      expect(images).toHaveLength(1);
      expect(images[0]).toHaveAttribute("alt", DICTIONARY["top.hero_alt"][lang]);
      expect(images[0]).toHaveAttribute("fetchpriority", "high");
      expect(images[0]).not.toHaveAttribute("loading", "lazy");
      expect(images[0]).toHaveAttribute("src", "/images/top/hero-watercolor-1600.webp");
      expect(images[0]).toHaveAttribute("srcset", "/images/top/hero-watercolor-800.webp 800w, /images/top/hero-watercolor-1600.webp 1600w");
      expect(images[0]).toHaveAttribute("width", "1600");
      expect(images[0]).toHaveAttribute("height", "2133");
      expect(screen.queryByText(/AI生成|AI-generated/)).not.toBeInTheDocument();
      expect(screen.queryAllByRole("link")).toHaveLength(0);
      expect(container.querySelector(".top-credit")).toBeNull();
      expect(container).not.toHaveTextContent("CC BY");
      expect(container).not.toHaveTextContent("Commons");
      expect(screen.queryAllByRole("heading", { level: 2 })).toHaveLength(0);
      expect(screen.queryAllByRole("heading", { level: 3 })).toHaveLength(0);
      for (const heading of [
        "話しかけるだけで、一日の計画に",
        "プランの例（時刻は目安）",
        "鳥海のエリア",
        "四季の鳥海",
        "できること",
        "鳥海での一日を、話しながら決めましょう",
        "Just talk, and get a plan for the day",
        "Example plan (times are approximate)",
        "Areas around Chokai",
        "Chokai through the seasons",
        "What you can do",
        "Let's plan your day in Chokai together",
      ])
        expect(screen.queryByText(heading)).not.toBeInTheDocument();
      if (lang === "en") {
        expect(container.textContent!.replace(/らんで/g, "")).not.toMatch(
          /[\u3040-\u30ff\u3400-\u9fff]/u,
        );
      }
    });
  }

  it("has one registration action and one login action", () => {
    const onRegister = vi.fn(),
      onLogin = vi.fn();
    render(
      <LangProvider initial="ja">
        <TopScreen onRegister={onRegister} onLogin={onLogin} />
      </LangProvider>,
    );
    for (const [key, callback] of [
      ["top.start", onRegister],
      ["top.login", onLogin],
    ] as const) {
      const buttons = screen.getAllByRole("button", { name: DICTIONARY[key].ja });
      expect(buttons).toHaveLength(1);
      buttons.forEach((button) => fireEvent.click(button));
      expect(callback).toHaveBeenCalledTimes(1);
    }
  });

  it("switches languages in both directions", () => {
    render(
      <LangProvider initial="ja">
        <TopScreen onRegister={vi.fn()} onLogin={vi.fn()} />
      </LangProvider>,
    );
    for (const [label, lang] of [
      ["EN", "en"],
      ["JA", "ja"],
    ] as [string, Lang][]) {
      fireEvent.click(screen.getByRole("button", { name: label }));
      expect(screen.getByRole("button", { name: label })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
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
      vi.spyOn(globalThis, "fetch").mockResolvedValue(
        new Response(null, { status: 401 }),
      );
      render(<App />);
      fireEvent.click((await screen.findAllByRole("button", { name: label }))[0]!);
      expect(await screen.findByLabelText(field!)).toBeVisible();
      expect(window.location.pathname).toBe(path);
    });
  }
});
