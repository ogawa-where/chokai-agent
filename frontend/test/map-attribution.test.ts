import { afterEach, expect, it, vi } from "vitest";
import { fireEvent, getByRole } from "@testing-library/dom";
import * as L from "leaflet";
import { readFileSync } from "node:fs";
import { installMapAttribution } from "../src/app/lib/mapAttribution";
import { OFM_ATTRIBUTION } from "../src/app/lib/basemap";

let map: L.Map;
let dispose: () => void;
function setup(theme = "") {
  document.documentElement.className = theme;
  const el = document.createElement("div");
  el.className = "plan-map";
  document.body.append(el);
  map = L.map(el).setView([39, 140], 10);
  map.attributionControl.setPrefix(false).addAttribution('© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors');
  map.attributionControl.addAttribution(OFM_ATTRIBUTION);
  dispose = installMapAttribution(map, () => "地図の出典を表示");
  return { el, button: getByRole(el, "button", { name: "地図の出典を表示" }), text: map.attributionControl.getContainer()! };
}
afterEach(() => {
  dispose?.();
  map?.remove();
  map = undefined as unknown as L.Map;
  dispose = undefined as unknown as () => void;
  document.body.innerHTML = "";
  document.documentElement.className = "";
  vi.useRealTimers();
});
it.each(["", "dark"])("starts expanded and collapses after 5s in theme %s", (theme) => {
  vi.useFakeTimers();
  const { button, text, el } = setup(theme);
  expect(button).toHaveAttribute("aria-expanded", "true");
  expect(button).toHaveAttribute("aria-controls", text.id);
  expect(text).toBeVisible();
  expect(text).toHaveTextContent("© OpenStreetMap contributors");
  expect(text).toHaveTextContent("OpenFreeMap © OpenMapTiles");
  expect(text.querySelectorAll("a")).toHaveLength(3);
  expect(el.querySelector(".plan-map-attribution")).toHaveClass("is-expanded");
  vi.advanceTimersByTime(4999);
  expect(text).toBeVisible();
  vi.advanceTimersByTime(1);
  expect(text).not.toBeVisible();
  expect(button).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(button);
  expect(text).toBeVisible();
  vi.advanceTimersByTime(5000);
  expect(text).toBeVisible();
  fireEvent.click(button);
  expect(text).not.toBeVisible();
  // Native button semantics retain keyboard focus and activation (detail 0).
  button.focus();
  fireEvent.keyDown(button, { key: "Enter" });
  fireEvent.click(button, { detail: 0 });
  expect(button).toHaveFocus();
  expect(text).toBeVisible();
  fireEvent.keyDown(button, { key: " " });
  fireEvent.keyUp(button, { key: " " });
  fireEvent.click(button, { detail: 0 });
  expect(button).toHaveAttribute("aria-expanded", "false");
});
it.each(["dragstart", "click"])("collapses on %s", (event) => {
  const { text } = setup();
  map.fire(event);
  expect(text).not.toBeVisible();
});
it("collapses on a map tap but keeps initial programmatic setup expanded", () => {
  const { el, text } = setup();
  expect(text).toBeVisible();
  fireEvent.pointerDown(el);
  expect(text).not.toBeVisible();
});
it("does not collapse on the initial map load and zoom", () => {
  const el = document.createElement("div");
  document.body.append(el);
  map = L.map(el);
  map.attributionControl.addAttribution("© OpenStreetMap contributors");
  dispose = installMapAttribution(map, () => "Show map attribution");
  map.setView([39, 140], 10);
  expect(getByRole(el, "button", { name: "Show map attribution" }))
    .toHaveAttribute("aria-expanded", "true");
});
it("keeps live fallback attribution and isolates control clicks from the map", async () => {
  const { button, text } = setup();
  fireEvent.click(text.querySelector("a")!);
  expect(text).toBeVisible();
  map.attributionControl.removeAttribution(OFM_ATTRIBUTION);
  map.attributionControl.addAttribution('<a href="https://maps.gsi.go.jp/development/ichiran.html">地理院タイル</a>');
  await Promise.resolve();
  expect(text.querySelector(".plan-map-attribution-text")).toHaveTextContent("地理院タイル");
  expect(text).not.toHaveTextContent("OpenFreeMap");
  fireEvent.click(button);
  fireEvent.click(button);
  expect(text).toBeVisible();
});
it("defines one compact card, explicit light/dark themes, and a 44px hit area without motion", () => {
  const css = readFileSync(`${__dirname}/../src/styles/plan.css`, "utf8");
  expect(css).toContain(".dark .plan-map .plan-map-attribution");
  expect(css).toContain("rgba(255, 255, 255, .75)");
  expect(css).toContain("rgba(0, 0, 0, .45)");
  expect(css).toContain(".light .plan-map .plan-map-attribution");
  expect(css).toContain("rgba(255, 255, 255, .92)");
  expect(css).toContain("rgba(28, 28, 26, .92)");
  expect(css).toContain("padding: 8px 10px");
  expect(css).toContain("max-width: min(280px, calc(100% - 24px))");
  expect(css).not.toContain("box-decoration-break: clone");
  expect(css).toContain("inset: -10px");
  expect(css).toContain("transition: none");
});

it.each(["wheel", "click", "pointerdown"])("collapses on user %s at a zoom control", (name) => {
  const { el, text } = setup();
  const control = el.querySelector(".leaflet-control-zoom-in")!;
  control.dispatchEvent(new Event(name, { bubbles: true }));
  expect(text).not.toBeVisible();
});
it("ignores programmatic move and zoom events on a fake map", () => {
  const el = document.createElement("div");
  const text = document.createElement("div");
  el.append(text);
  document.body.append(el);
  const handlers = new Map<string, () => void>();
  const fake = {
    attributionControl: { getContainer: () => text },
    getContainer: () => el,
    on: (name: string, handler: () => void) => handlers.set(name, handler),
    off: (name: string) => handlers.delete(name),
  };
  dispose = installMapAttribution(fake as unknown as L.Map, () => "Attribution");
  for (const name of ["movestart", "zoomstart", "move", "zoom", "moveend", "zoomend"])
    handlers.get(name)?.();
  expect(text).toBeVisible();
  handlers.get("dragstart")?.();
  expect(text).not.toBeVisible();
  dispose();
  expect(handlers.size).toBe(0);
});

it("keeps the travel estimate below live credits in the attribution popover", async () => {
  const { text, button } = setup();
  const note = text.querySelector('[data-testid="map-travel-note"]')!;
  expect(note).toHaveTextContent(/道路の距離|road distance/);
  expect(text.lastElementChild).toBe(note);
  map.attributionControl.addAttribution("Fallback credits");
  await Promise.resolve();
  expect(text.querySelectorAll('[data-testid="map-travel-note"]')).toHaveLength(1);
  expect(text.lastElementChild).toHaveTextContent(/道路の距離|road distance/);
  fireEvent.click(button);
  expect(text).not.toBeVisible();
});

it.each(["light", "dark"])("renders both texts in one expanded card in %s", (theme) => {
  const { el, text } = setup(theme);
  expect(el.querySelectorAll(".plan-map-attribution-card")).toHaveLength(1);
  expect(text.children).toHaveLength(2);
  expect(text.firstElementChild).toHaveClass("plan-map-attribution-text");
  expect(text.firstElementChild).toHaveTextContent("OpenFreeMap © OpenMapTiles");
  expect(text.lastElementChild).toHaveClass("plan-map-travel-estimate");
  expect(text).toBeVisible();
});
it.each(["dragstart", "click", "outside"])("closes a manually reopened card on %s even with button focus", (event) => {
  const { button, text } = setup();
  fireEvent.click(button);
  fireEvent.click(button);
  button.focus();
  if (event === "outside") fireEvent.click(document.body);
  else map.fire(event);
  expect(text).not.toBeVisible();
});
