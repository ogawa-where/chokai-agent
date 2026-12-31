import { Suspense } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { createLazyMap } from "../src/app/lib/lazyMap";
import { setCurrentLang } from "../src/app/lib/i18n";

afterEach(() => {
  setCurrentLang("ja");
  vi.restoreAllMocks();
});
it.each(["ja", "en"] as const)("地図の読込失敗を表示し新しい lazy で再試行する: %s", async (lang) => {
  setCurrentLang(lang);
  vi.spyOn(console, "error").mockImplementation(() => {});
  const loader = vi
    .fn()
    .mockRejectedValueOnce(new Error("chunk failed"))
    .mockResolvedValue({ default: () => <div>map ready</div> });
  const Map = createLazyMap(loader);
  render(
    <Suspense fallback={<p>loading</p>}>
      <Map points={[]} />
    </Suspense>,
  );
  const retry = await screen.findByRole("button", { name: lang === "ja" ? "もう一度" : "Try again" });
  expect(screen.getByRole("alert")).toHaveTextContent(
    lang === "ja" ? "地図を読み込めませんでした。" : "Could not load the map.",
  );
  fireEvent.click(retry);
  expect(await screen.findByText("map ready")).toBeInTheDocument();
  expect(loader).toHaveBeenCalledTimes(2);
});
