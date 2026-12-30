import { fireEvent, render, screen, waitFor, act } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import L from "leaflet";
import { AreaMapSheet } from "./AreaMapSheet";
import { interiorPoint } from "../lib/interiorPoint";
import { LangProvider } from "../lib/i18n";
import boundaries from "../../../../chokai_knowledge/data/area_boundaries.geojson?raw";

vi.mock("../lib/basemap", () => ({ webglAvailable: () => false }));
vi.mock("../lib/mapAttribution", () => ({ installMapAttribution: () => () => {} }));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
it("8区画を直接選択し、名前チップと塗りを同期して確定する", async () => {
  const geoJSON = vi.spyOn(L, "geoJSON");
  const fitBounds = vi.spyOn(L.Map.prototype, "fitBounds");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => JSON.parse(boundaries) }));
  const apply = vi.fn();
  render(
    <LangProvider initial="ja">
      <AreaMapSheet open onClose={() => {}} onApply={apply} />
    </LangProvider>,
  );
  const island = await screen.findByRole("button", { name: /^飛島を/ });
  await waitFor(() => expect(document.querySelectorAll(".area-map-label")).toHaveLength(8));
  const areas = geoJSON.mock.results.map((r) => r.value as L.GeoJSON).filter((layer) => layer.getLayers().length === 1);
  expect(areas).toHaveLength(8);
  const polygons = areas.map((layer) => layer.getLayers()[0] as L.Polygon);
  expect(polygons[7]!.options).toMatchObject({
    fillOpacity: 0.22,
    weight: 1.5,
    interactive: true,
  });
  act(() => {
    polygons[7]!.fire("click");
  });
  expect(island).toHaveAttribute("aria-pressed", "true");
  expect(polygons[7]!.options).toMatchObject({ fillOpacity: 0.5, weight: 2.5 });
  fireEvent.click(island);
  expect(polygons[7]!.options.fillOpacity).toBe(0.22);
  fireEvent.click(island);
  fireEvent.click(screen.getByRole("button", { name: /^遊佐（吹浦・丸池様）を/ }));
  expect(polygons[5]!.options.fillOpacity).toBe(0.5);
  fireEvent.click(screen.getByRole("button", { name: "この範囲で組む" }));
  expect(apply).toHaveBeenCalledWith(["tobishima", "yuza"]);
  act(() => {
    polygons[5]!.fire("click");
  });
  expect(screen.getByRole("button", { name: /^遊佐（吹浦・丸池様）を/ })).toHaveAttribute("aria-pressed", "false");
  for (const label of document.querySelectorAll<HTMLElement>(".area-map-label")) {
    expect(label.style.pointerEvents).toBe("none");
    expect(label.tagName).toBe("SPAN");
  }
  expect(screen.getByText(/©OpenStreetMap/)).toHaveTextContent("e-Stat");
  expect(screen.getByText(/©OpenStreetMap/)).toHaveTextContent("国土地理院");
  const mainlandBounds = fitBounds.mock.calls[0]![0];
  expect((mainlandBounds as L.LatLngBounds).contains(areas[7]!.getBounds())).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "飛島へ" }));
  expect(fitBounds.mock.lastCall?.[0]).toEqual(areas[7]!.getBounds());
  fireEvent.click(screen.getByRole("button", { name: "全体へ" }));
  expect(fitBounds.mock.lastCall?.[0]).toEqual(mainlandBounds);
  expect(screen.getByRole("button", { name: "飛島へ" })).toBeInTheDocument();
});
it("未選択ならおまかせで確定できる", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => JSON.parse(boundaries) }));
  const apply = vi.fn();
  render(
    <LangProvider initial="ja">
      <AreaMapSheet open onClose={() => {}} onApply={apply} />
    </LangProvider>,
  );
  await screen.findByRole("button", { name: /^飛島を/ });
  fireEvent.click(screen.getByRole("button", { name: "おまかせで組む" }));
  expect(apply).toHaveBeenCalledWith([]);
});
it("代表点は穴を避けて境界から離れた内部にある", () => {
  const [lat, lon] = interiorPoint({
    type: "Polygon",
    coordinates: [
      [
        [0, 0],
        [4, 0],
        [4, 4],
        [0, 4],
        [0, 0],
      ],
      [
        [1, 1],
        [3, 1],
        [3, 3],
        [1, 3],
        [1, 1],
      ],
    ],
  });
  expect(lat).toBeGreaterThan(0);
  expect(lat).toBeLessThan(4);
  expect(lon).toBeGreaterThan(0);
  expect(lon).toBeLessThan(4);
  expect(lon < 1 || lon > 3 || lat < 1 || lat > 3).toBe(true);
});

import { ConditionForm } from "./ConditionForm";
import fixture from "../../../test/fixtures/plan_ok.json";
import type { PlanPayload } from "../lib/plan";

function expectEnglishDisplay() {
  expect(document.body.textContent).not.toMatch(/[ぁ-ゖァ-ヺ一-龯]/);
  for (const element of document.querySelectorAll("[aria-label], [title]")) {
    expect(element.getAttribute("aria-label") ?? "").not.toMatch(/[ぁ-ゖァ-ヺ一-龯]/);
    expect(element.getAttribute("title") ?? "").not.toMatch(/[ぁ-ゖァ-ヺ一-龯]/);
  }
}
it("English area map has English text, accessible labels and source titles", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => JSON.parse(boundaries) }));
  render(
    <LangProvider initial="en">
      <AreaMapSheet open onClose={() => {}} onApply={() => {}} />
    </LangProvider>,
  );
  expectEnglishDisplay();
  const island = await screen.findByRole("button", { name: "Select Tobishima" });
  await waitFor(() => expect(document.querySelectorAll(".area-map-label")).toHaveLength(8));
  expectEnglishDisplay();
  fireEvent.click(island);
  fireEvent.click(screen.getByRole("button", { name: "To Tobishima" }));
  expect(screen.getByRole("button", { name: "Whole park" })).toBeInTheDocument();
  expectEnglishDisplay();
});
it("English area map error contains no Japanese", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  render(
    <LangProvider initial="en">
      <AreaMapSheet open onClose={() => {}} onApply={() => {}} />
    </LangProvider>,
  );
  await screen.findByRole("alert");
  expectEnglishDisplay();
});
it("English area conditions contain no Japanese", () => {
  render(
    <LangProvider initial="en">
      <ConditionForm kind="areas" plan={fixture as unknown as PlanPayload} disabled={false} onAction={() => {}} />
    </LangProvider>,
  );
  expect(screen.getByRole("button", { name: "Choose on map" })).toBeInTheDocument();
  expectEnglishDisplay();
});
