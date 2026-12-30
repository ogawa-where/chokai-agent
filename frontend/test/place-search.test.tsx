import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PlaceSearch } from "../src/app/components/PlaceSearch";
import { QuestionCard } from "../src/app/components/QuestionCard";
import { LangProvider } from "../src/app/lib/i18n";
const place = {
  id: "osm:way/341477956",
  label: "秋田県立大学 本荘キャンパス",
  category: "大学・学校",
  kind: "amenity=university",
  municipality: "",
  lat: 39.4,
  lon: 140.0,
  name_en: "",
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
it("debounces search and selects a result by keyboard without submitting typed text", async () => {
  vi.useFakeTimers();
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify([place])));
  vi.stubGlobal("fetch", fetch);
  const select = vi.fn();
  render(
    <LangProvider initial="ja">
      <PlaceSearch onSelect={select} />
    </LangProvider>,
  );
  const input = screen.getByRole("combobox");
  fireEvent.change(input, { target: { value: "本荘" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(select).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(249);
  expect(fetch).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(1);
  vi.useRealTimers();
  await screen.findByRole("option");
  fireEvent.keyDown(input, { key: "ArrowDown" });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(select).toHaveBeenCalledWith(place);
});
it.each([{ isComposing: true }, { keyCode: 229 }])("ignores composing Enter %j", async (composition) => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify([place]))));
  const select = vi.fn();
  render(
    <LangProvider initial="ja">
      <PlaceSearch onSelect={select} />
    </LangProvider>,
  );
  const input = screen.getByRole("combobox");
  fireEvent.change(input, { target: { value: "本荘" } });
  await screen.findByRole("option");
  fireEvent.keyDown(input, { key: "ArrowDown" });
  fireEvent.keyDown(input, { key: "Enter", ...composition });
  expect(select).not.toHaveBeenCalled();
  fireEvent.keyDown(input, { key: "Enter" });
  expect(select).toHaveBeenCalledWith(place);
});
it("origin question replaces free answer with search and sends selected id", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify([place]))));
  const action = vi.fn();
  render(
    <LangProvider initial="ja">
      <QuestionCard
        disabled={false}
        onAction={action}
        question={{
          key: "origin",
          text: "どこから出発しますか？",
          free_text: true,
          options: [],
        }}
      />
    </LangProvider>,
  );
  expect(screen.queryByText("自由に書く")).toBeNull();
  fireEvent.change(screen.getByRole("combobox", { name: "ほかの場所を探す" }), {
    target: { value: "本荘キャンパス" },
  });
  fireEvent.click(await screen.findByRole("option"));
  await waitFor(() =>
    expect(action).toHaveBeenCalledWith({ kind: "set_condition", key: "origin", value: place.id }, place.label),
  );
});

it.each(["ja", "en"] as const)("shows unsupported place in %s without selecting it", async (lang) => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ out_of_area: "秋田駅" }))));
  const select = vi.fn();
  render(
    <LangProvider initial={lang}>
      <PlaceSearch onSelect={select} />
    </LangProvider>,
  );
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "秋田駅" } });
  const status = await screen.findByRole("status");
  await waitFor(() =>
    expect(status.textContent).toContain(
      lang === "ja" ? "秋田駅は対象の範囲外です（鳥海山周辺のみ）" : "outside the supported area",
    ),
  );
  expect(status.style.fontSize).toBe("0.875rem");
  expect(screen.queryByRole("option")).toBeNull();
  expect(select).not.toHaveBeenCalled();
});
