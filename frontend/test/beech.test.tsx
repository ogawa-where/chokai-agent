import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BeechThinking } from "../src/app/components/BeechThinking";
import { BeechScene, DARK_BEECH_PALETTE, DEFAULT_BEECH_PALETTE } from "../src/app/lib/beech";

const context = Object.fromEntries([
  "clearRect", "setTransform", "save", "restore", "scale", "translate", "rotate",
  "beginPath", "moveTo", "lineTo", "quadraticCurveTo", "bezierCurveTo", "stroke", "fill", "closePath", "ellipse",
].map(key => [key, vi.fn()])) as unknown as CanvasRenderingContext2D;
beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(vi.fn(() => context));
  vi.spyOn(window, "requestAnimationFrame").mockReturnValue(7);
  vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => {});
  vi.spyOn(document, "hidden", "get").mockReturnValue(false);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
function advance(scene: BeechScene, ms: number) {
  for (let t = 0; t < ms; t += 20) scene.step(20);
}
// 固定シードで落葉の軌道を再現する。
function mulberry32(seed: number) {
  return () => {
    let t = seed += 0x6D2B79F5;
    t = Math.imul(t ^ t >>> 15, t | 1);
    t ^= t + Math.imul(t ^ t >>> 7, t | 61);
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}
// 着地まで待ちつつ、排出が止まる不具合は上限で検出する。
function drain(scene: BeechScene) {
  for (let t = 0; t < 8000 && scene.leafCount > 0; t += 20) scene.step(20);
  expect(scene.leafCount).toBe(0);
}
describe("BeechScene", () => {
  it("uses the neutral palettes", () => {
    expect(DEFAULT_BEECH_PALETTE).toMatchObject({ crown: "#80807C", crownHighlight: "#ABABA6", leaves: ["#2F6A4A", "#C99A3B", "#90908C"] });
    expect(DARK_BEECH_PALETTE.leaves).toEqual(["#8CC3A0", "#C99A3B", "#A5A5A0"]);
  });
  it("spawns scattered leaves, preserves transitions and drains on done", () => {
    const scene = new BeechScene(context, 160, 100, DEFAULT_BEECH_PALETTE, () => 0, mulberry32(12345));
    scene.setStatus("searching");
    advance(scene, 2000);
    expect(scene.leafCount).toBeGreaterThanOrEqual(3);
    const count = scene.leafCount;
    scene.setStatus("organizing");
    expect(scene.leafCount).toBe(count);
    advance(scene, 500);
    expect(scene.leafCount).toBeGreaterThan(0);
    scene.setStatus("done");
    drain(scene);
  });
  it("lands one final leaf when done starts empty", () => {
    const scene = new BeechScene(context, 160, 100, DEFAULT_BEECH_PALETTE, () => 0, mulberry32(12345));
    scene.setStatus("done");
    expect(scene.leafCount).toBe(1);
    drain(scene);
    scene.setStatus("done");
    expect(scene.leafCount).toBe(0);
  });
  it("removes old and escaped leaves during sustained searching", () => {
    const scene = new BeechScene(context, 160, 100, DEFAULT_BEECH_PALETTE, () => 0, mulberry32(12345));
    scene.setStatus("searching");
    const counts = Array.from({ length: 1500 }, () => {
      scene.step(40);
      return scene.leafCount;
    });
    expect(Math.max(...counts)).toBeLessThanOrEqual(8);
    expect(counts.some((n, i) => i > 0 && n < counts[i - 1])).toBe(true);
  });
});
describe("BeechThinking", () => {
  it("exposes decorative status and cancels on unmount", () => {
    const { getByTestId, unmount } = render(<BeechThinking status="thinking" />);
    expect(getByTestId("beech-thinking")).toHaveAttribute("aria-hidden", "true");
    expect(getByTestId("beech-thinking")).toHaveAttribute("data-status", "thinking");
    expect(getByTestId("beech-thinking")).toHaveStyle({ width: "84px", height: "80px" });
    unmount();
    expect(cancelAnimationFrame).toHaveBeenCalledWith(7);
  });
  it("draws static once without scheduling frames", () => {
    const draw = vi.spyOn(BeechScene.prototype, "drawStatic");
    render(<BeechThinking status="searching" reducedMotion />);
    expect(draw).toHaveBeenCalledTimes(1);
    expect(requestAnimationFrame).not.toHaveBeenCalled();
  });
  it("pauses while hidden and resumes once", () => {
    render(<BeechThinking status="searching" />);
    vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(cancelAnimationFrame).toHaveBeenCalledWith(7);
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(requestAnimationFrame).toHaveBeenCalledTimes(2);
  });
  it("uses DPR and keeps the scene on status changes", () => {
    vi.spyOn(window, "devicePixelRatio", "get").mockReturnValue(3);
    const { getByTestId, rerender } = render(<BeechThinking status="searching" size="sm" />);
    expect(getByTestId("beech-thinking")).toHaveAttribute("width", "168");
    rerender(<BeechThinking status="organizing" size="sm" />);
    expect(requestAnimationFrame).toHaveBeenCalledTimes(1);
    expect(getByTestId("beech-thinking")).toHaveAttribute("height", "160");
    rerender(<BeechThinking status="organizing" size="md" />);
    expect(getByTestId("beech-thinking")).toHaveStyle({ width: "100px", height: "100px" });
    expect(getByTestId("beech-thinking")).toHaveAttribute("width", "200");
    expect(getByTestId("beech-thinking")).toHaveAttribute("height", "200");
  });
  it("updates fresh palettes without rebuilding or losing leaves", () => {
    const setPalette = vi.spyOn(BeechScene.prototype, "setPalette");
    const initialize = vi.spyOn(context, "setTransform");
    const draw = vi.spyOn(BeechScene.prototype, "draw");
    const { rerender } = render(<BeechThinking status="searching" palette={{ ...DEFAULT_BEECH_PALETTE }} />);
    const scenes = draw.mock.contexts as unknown as BeechScene[];
    const tree = scenes[0];
    act(() => advance(tree, 2000));
    const count = tree.leafCount;
    expect(count).toBeGreaterThan(0);
    const palette = { ...DEFAULT_BEECH_PALETTE, crown: "#abcdef" };
    rerender(<BeechThinking status="searching" palette={palette} />);
    expect(tree.leafCount).toBe(count);
    expect(scenes.every(instance => instance === tree)).toBe(true);
    expect(initialize).toHaveBeenCalledTimes(1);
    expect(setPalette).toHaveBeenCalledWith(palette);
    expect(requestAnimationFrame).toHaveBeenCalledTimes(1);
    tree.draw();
    expect(context.strokeStyle).toBe("rgba(239,239,235,.65)");
  });
  it("uses the dark palette and follows OS theme changes without rebuilding", () => {
    const theme = { matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() };
    vi.stubGlobal("matchMedia", vi.fn(query => query === "(prefers-color-scheme: dark)"
      ? theme : { matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    const draw = vi.spyOn(BeechScene.prototype, "drawStatic");
    const setPalette = vi.spyOn(BeechScene.prototype, "setPalette");
    const initialize = vi.spyOn(context, "setTransform");
    const { unmount } = render(<BeechThinking status="thinking" reducedMotion />);
    expect(context.fillStyle).toBe(DARK_BEECH_PALETTE.leaves[2]);
    const tree = draw.mock.contexts[0];
    const change = theme.addEventListener.mock.calls[0][1];
    theme.matches = false;
    act(() => change());
    expect(setPalette).toHaveBeenLastCalledWith(DEFAULT_BEECH_PALETTE);
    theme.matches = true;
    act(() => change());
    expect(setPalette).toHaveBeenLastCalledWith(DARK_BEECH_PALETTE);
    expect(draw.mock.contexts.every(scene => scene === tree)).toBe(true);
    expect(initialize).toHaveBeenCalledTimes(1);
    unmount();
    expect(theme.removeEventListener).toHaveBeenCalledWith("change", change);
  });
  it("reads the OS motion preference", () => {
    vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
    render(<BeechThinking status="thinking" />);
    expect(requestAnimationFrame).not.toHaveBeenCalled();
  });
});
