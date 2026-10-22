import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BeechThinking } from "../src/app/components/BeechThinking";
import { BeechScene, DEFAULT_BEECH_PALETTE } from "../src/app/lib/beech";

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
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
function advance(scene: BeechScene, ms: number) { for (let t = 0; t < ms; t += 20) scene.step(20); }
describe("BeechScene", () => {
  it("spawns scattered leaves, preserves transitions and drains on done", () => {
    const scene = new BeechScene(context, 160, 100, DEFAULT_BEECH_PALETTE, () => 0);
    scene.setStatus("searching"); advance(scene, 2000);
    expect(scene.leafCount).toBeGreaterThanOrEqual(3);
    const count = scene.leafCount;
    scene.setStatus("organizing"); expect(scene.leafCount).toBe(count);
    scene.setStatus("done"); advance(scene, 5000); expect(scene.leafCount).toBe(0);
  });
  it("removes old and escaped leaves during sustained searching", () => {
    const scene = new BeechScene(context, 160, 100, DEFAULT_BEECH_PALETTE);
    scene.setStatus("searching");
    const counts = Array.from({ length: 1500 }, () => { scene.step(40); return scene.leafCount; });
    expect(Math.max(...counts)).toBeLessThanOrEqual(8);
    expect(counts.some((n, i) => i > 0 && n < counts[i - 1])).toBe(true);
  });
});
describe("BeechThinking", () => {
  it("exposes decorative status and cancels on unmount", () => {
    const { getByTestId, unmount } = render(<BeechThinking status="thinking" />);
    expect(getByTestId("beech-thinking")).toHaveAttribute("aria-hidden", "true");
    expect(getByTestId("beech-thinking")).toHaveAttribute("data-status", "thinking");
    unmount(); expect(cancelAnimationFrame).toHaveBeenCalledWith(7);
  });
  it("draws static once without scheduling frames", () => {
    const draw = vi.spyOn(BeechScene.prototype, "drawStatic");
    render(<BeechThinking status="searching" reducedMotion />);
    expect(draw).toHaveBeenCalledTimes(1); expect(requestAnimationFrame).not.toHaveBeenCalled();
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
    vi.spyOn(window, "devicePixelRatio", "get").mockReturnValue(2);
    const { getByTestId, rerender } = render(<BeechThinking status="searching" size="sm" />);
    expect(getByTestId("beech-thinking")).toHaveAttribute("width", "256");
    rerender(<BeechThinking status="organizing" size="sm" />);
    expect(requestAnimationFrame).toHaveBeenCalledTimes(1);
  });
  it("reads the OS motion preference", () => {
    vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
    render(<BeechThinking status="thinking" />);
    expect(requestAnimationFrame).not.toHaveBeenCalled(); vi.unstubAllGlobals();
  });
});
