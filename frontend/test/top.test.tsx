import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../src/app/App";
import { TopScreen } from "../src/app/components/TopScreen";
import { topAreas } from "../src/app/lib/topContent";
import { DICTIONARY, LangProvider, type Lang } from "../src/app/lib/i18n";

afterEach(() => vi.restoreAllMocks());

describe("TopScreen", () => {
  for (const lang of ["ja", "en"] as const) {
    it(`renders the introduction, example and notes in ${lang}`, () => {
      render(
        <LangProvider initial={lang}>
          <TopScreen onRegister={vi.fn()} onLogin={vi.fn()} />
        </LangProvider>,
      );
      expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
        DICTIONARY["app.name"][lang],
      );
      for (const key of [
        "top.lead",
        "top.user",
        "top.assistant",
        "top.talk_body",
        "top.plan_body",
        "top.map_body",
        "top.research",
        "chat.disclaimer",
      ] as const) {
        expect(screen.getByText(DICTIONARY[key][lang])).toBeVisible();
      }
      expect(screen.getByText(DICTIONARY["top.user"][lang])).toHaveClass("bubble-user");
      expect(screen.getByText(DICTIONARY["top.assistant"][lang])).toHaveClass(
        "bubble-assistant",
      );
      expect(document.title).toBe(DICTIONARY["app.name"][lang]);
    });
  }

  for (const lang of ["ja", "en"] as const) {
    it(`renders accessible landscapes, areas, seasons and credits in ${lang}`, () => {
      const { container } = render(
        <LangProvider initial={lang}>
          <TopScreen onRegister={vi.fn()} onLogin={vi.fn()} />
        </LangProvider>,
      );
      const images = screen.getAllByRole("img");
      expect(images).toHaveLength(6);
      expect(images[0]).toHaveAttribute("fetchpriority", "high");
      expect(images[0]).not.toHaveAttribute("loading", "lazy");
      expect(images[0]).toHaveAttribute("sizes", "100vw");
      expect(images[0]).toHaveAttribute("srcset", expect.stringContaining("800w"));
      for (const [i, image] of images.entries()) {
        expect(image.getAttribute("alt")?.trim()).toBeTruthy();
        expect(Number(image.getAttribute("width"))).toBeGreaterThan(0);
        expect(Number(image.getAttribute("height"))).toBeGreaterThan(0);
        if (i > 0) expect(image).toHaveAttribute("loading", "lazy");
      }
      for (const area of topAreas) {
        expect(
          screen.getByRole("heading", { name: DICTIONARY[area.name][lang] }),
        ).toBeVisible();
        for (const act of DICTIONARY[area.acts][lang].split("|")) {
          expect(screen.getAllByText(act).length).toBeGreaterThan(0);
        }
      }
      for (const season of ["spring", "summer", "autumn", "winter"] as const) {
        expect(
          screen.getByText(DICTIONARY[`top.season_${season}_name`][lang]),
        ).toBeVisible();
        expect(screen.getByText(DICTIONARY[`top.season_${season}`][lang])).toBeVisible();
      }
      const scroller = screen
        .getAllByRole("region", { name: DICTIONARY["top.areas"][lang] })
        .find((element) => element.hasAttribute("tabindex"))!;
      expect(scroller).toHaveAttribute("tabindex", "0");
      const footer = container.querySelector("footer")!;
      const credits = within(footer).getAllByRole("listitem");
      expect(credits).toHaveLength(6);
      for (const credit of credits) {
        const links = within(credit).getAllByRole("link");
        expect(links).toHaveLength(2);
        expect(links[0].getAttribute("href")).toMatch(/^https:\/\/creativecommons.org\//);
        expect(links[1].getAttribute("href")).toMatch(
          /^https:\/\/commons.wikimedia.org\/wiki\/File:/,
        );
        for (const link of links) {
          expect(link).toHaveAttribute("target", "_blank");
          expect(link).toHaveAttribute("rel", "noopener noreferrer");
        }
      }
      if (lang === "en") {
        expect(container.textContent!.replace(/らんで/g, "")).not.toMatch(
          /[\u3040-\u30ff\u3400-\u9fff]/u,
        );
      }
    });
  }

  it("uses the same registration and login actions in the hero and closing band", () => {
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
      expect(buttons).toHaveLength(2);
      buttons.forEach((button) => fireEvent.click(button));
      expect(callback).toHaveBeenCalledTimes(2);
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
      fireEvent.click((await screen.findAllByRole("button", { name: label }))[0]);
      expect(await screen.findByLabelText(field)).toBeVisible();
      expect(window.location.pathname).toBe(path);
    });
  }
});
