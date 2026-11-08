import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AreaMapSheet, interiorPoint } from "./AreaMapSheet";
import { LangProvider } from "../lib/i18n";
import boundaries from "../../../../chokai_knowledge/data/area_boundaries.geojson?raw";

vi.mock("../lib/basemap", () => ({ webglAvailable: () => false }));
vi.mock("../lib/mapAttribution", () => ({ installMapAttribution: () => () => {} }));
afterEach(() => vi.unstubAllGlobals());
it("実境界のラベルで複数選択し帰属を表示して確定する", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({ ok: true, json: async () => JSON.parse(boundaries) }),
  );
  const apply = vi.fn();
  render(
    <LangProvider initial="ja">
      <AreaMapSheet open onClose={() => {}} onApply={apply} />
    </LangProvider>,
  );
  const label = await screen.findByRole("button", { name: "飛島を選ぶ" });
  fireEvent.click(label);
  expect(label).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: /^遊佐.*を選ぶ$/ }));
  expect(screen.getByText(/©OpenStreetMap/)).toHaveTextContent("e-Stat");
  expect(screen.getByText(/©OpenStreetMap/)).toHaveTextContent("国土地理院");
  fireEvent.click(screen.getByRole("button", { name: "この範囲で組む" }));
  expect(apply).toHaveBeenCalledWith(["tobishima", "yuza"]);
  fireEvent.click(label);
  await waitFor(() => expect(label).toHaveAttribute("aria-pressed", "false"));
});
it("代表点は矩形の内部にある", () => {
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
    ],
  });
  expect(lat).toBeGreaterThan(0);
  expect(lat).toBeLessThan(4);
  expect(lon).toBe(2);
});
