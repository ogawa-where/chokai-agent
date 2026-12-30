import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { StyleSpecification } from "maplibre-gl";
import type { Map } from "leaflet";
import { createExpression, validateStyleMin } from "@maplibre/maplibre-gl-style-spec";
import liberty from "./fixtures/ofm-liberty-style.json";
import {
  FIRST_RENDER_TIMEOUT_MS,
  OFM_ATTRIBUTION,
  OFM_STYLE_URL,
  STYLE_TIMEOUT_MS,
  loadVectorBasemap,
  localizeStyle,
  webglAvailable,
} from "../src/app/lib/basemap";

const fake = vi.hoisted(() => {
  const handlers: Record<string, () => void> = {};
  const container = { style: { opacity: "" } };
  const libre = {
    on: vi.fn((event: string, fn: () => void) => {
      handlers[event] = fn;
    }),
    once: vi.fn((event: string, fn: () => void) => {
      handlers[event] = fn;
    }),
  };
  const layer = { addTo: vi.fn(), remove: vi.fn(), getContainer: () => container, getMaplibreMap: () => libre };
  return { handlers, layer, container, setWorkerUrl: vi.fn(), create: vi.fn(() => layer) };
});
vi.mock("maplibre-gl", () => ({ setWorkerUrl: fake.setWorkerUrl }));
vi.mock("@maplibre/maplibre-gl-leaflet", () => ({ maplibreGL: fake.create }));
vi.mock("maplibre-gl/dist/maplibre-gl.css", () => ({}));
vi.mock("maplibre-gl/dist/maplibre-gl-worker.mjs?url", () => ({ default: "/worker.mjs" }));
const style = {
  version: 8,
  sources: {},
  layers: [
    { id: "name", type: "symbol", layout: { "text-field": ["get", "name"] } },
    { id: "ref", type: "symbol", layout: { "text-field": ["to-string", ["get", "ref"]] } },
    { id: "other", type: "symbol", layout: { "text-field": ["get", "population"] } },
    { id: "literal", type: "symbol", layout: { "text-field": "{name:latin}\n{name}" } },
  ],
} as StyleSpecification;
const map = { attributionControl: { addAttribution: vi.fn(), removeAttribution: vi.fn() } } as unknown as Map;
beforeEach(() => {
  vi.clearAllMocks();
  for (const key of Object.keys(fake.handlers)) delete fake.handlers[key];
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => style }));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it.each(["ja", "en"] as const)("地名を %s の優先順にし、元の style と地名以外は変えない", (lang) => {
  const original = structuredClone(style);
  const result = localizeStyle(style, lang);
  const fields = result.layers.map((layer) => (layer.type === "symbol" ? layer.layout?.["text-field"] : null));
  const expected = [
    "coalesce",
    ...(lang === "ja" ? ["name:ja", "name"] : ["name:en", "name:latin", "name"]).map((name) => ["get", name]),
  ];
  expect(fields[0]).toEqual(expected);
  expect(fields[3]).toEqual(expected);
  expect(fields[2]).toEqual(["get", "population"]);
  expect(fields[1]).toEqual([
    "let",
    "ref",
    ["to-string", ["get", "ref"]],
    [
      "let",
      "end",
      ["index-of", ";", ["var", "ref"]],
      ["case", [">=", ["var", "end"], 0], ["slice", ["var", "ref"], 0, ["var", "end"]], ["var", "ref"]],
    ],
  ]);
  expect(style).toEqual(original);
});
it("jsdom では WebGL が無い", () => {
  expect(webglAvailable()).toBe(false);
});
it.each(["通信失敗", "時間切れ", "HTTPエラー"])("style の%sで null", async (kind) => {
  if (kind === "HTTPエラー") vi.mocked(fetch).mockResolvedValue({ ok: false } as Response);
  else
    vi.mocked(fetch).mockRejectedValue(new DOMException(kind, kind === "時間切れ" ? "TimeoutError" : "NetworkError"));
  const timeout = vi.spyOn(AbortSignal, "timeout");
  expect(await loadVectorBasemap(map, "ja")).toBeNull();
  expect(fetch).toHaveBeenCalledWith(OFM_STYLE_URL, { signal: expect.any(AbortSignal) });
  expect(timeout).toHaveBeenCalledWith(STYLE_TIMEOUT_MS);
  expect(fake.create).not.toHaveBeenCalled();
  timeout.mockRestore();
});
async function start(onFailure = vi.fn(), signal?: AbortSignal) {
  const pending = loadVectorBasemap(map, "en", { onFailure, signal });
  await vi.waitFor(() => expect(fake.handlers.load).toBeDefined());
  return { pending, onFailure };
}
it("描画成功時に worker と出典を設定し、破棄時に取り除く", async () => {
  const { pending } = await start();
  expect(fake.container.style.opacity).toBe("0");
  fake.handlers.load!();
  const result = await pending;
  expect(fake.setWorkerUrl).toHaveBeenCalledWith("/worker.mjs");
  expect(fake.create).toHaveBeenCalledWith(expect.objectContaining({ interactive: false, attributionControl: false }));
  expect(map.attributionControl.addAttribution).toHaveBeenCalledWith(OFM_ATTRIBUTION);
  expect(fake.container.style.opacity).toBe("1");
  result?.remove();
  expect(fake.layer.remove).toHaveBeenCalledOnce();
});
it.each(["error", "webglcontextlost"])("初回描画前の %s で層を外す", async (event) => {
  const { pending } = await start();
  fake.handlers[event]!();
  expect(await pending).toBeNull();
  expect(fake.layer.remove).toHaveBeenCalledOnce();
});
it("初回描画が8秒以内に来なければ層を外す", async () => {
  vi.useFakeTimers();
  const { pending } = await start();
  await vi.advanceTimersByTimeAsync(FIRST_RENDER_TIMEOUT_MS);
  expect(await pending).toBeNull();
  expect(fake.layer.remove).toHaveBeenCalledOnce();
});
it("描画後の context lost も呼び手に伝える", async () => {
  const { pending, onFailure } = await start();
  fake.handlers.load!();
  await pending;
  fake.handlers.webglcontextlost!();
  expect(fake.layer.remove).toHaveBeenCalledOnce();
  expect(onFailure).toHaveBeenCalledOnce();
});
it("待機中の破棄で層を外す", async () => {
  const controller = new AbortController();
  const { pending, onFailure } = await start(vi.fn(), controller.signal);
  controller.abort();
  expect(await pending).toBeNull();
  expect(fake.layer.remove).toHaveBeenCalledOnce();
  expect(onFailure).not.toHaveBeenCalled();
});

// 式の誤りは style 全体を落とし、地理院へ戻ってしまう。本物の liberty で確かめる。
it.each(["ja", "en"] as const)("本物の liberty を %s に直しても style として正しい", (lang) => {
  const errors = validateStyleMin(localizeStyle(liberty as unknown as StyleSpecification, lang));
  expect(errors.map((e) => e.message)).toEqual([]);
});
it.each([
  ["E7;7", "E7"],
  ["7", "7"],
  ["", ""],
])("道の番号 %s は %s と出す", (ref, shown) => {
  const field = localizeStyle(style, "ja").layers[1];
  const parsed = createExpression(
    (field as { layout: { "text-field": unknown } }).layout["text-field"],
    "layers[1].layout.text-field",
  );
  expect(parsed.result).toBe("success");
  const value = (parsed.value as { evaluate: (g: object, f: object) => unknown }).evaluate(
    { zoom: 10 },
    { type: "Point", properties: { ref } },
  );
  expect(String(value)).toBe(shown);
});
