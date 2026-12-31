import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PlanPanel, type PlanControls } from "../src/app/components/PlanPanel";
import { setCurrentLang, t } from "../src/app/lib/i18n";
import type { PlanPayload } from "../src/app/lib/plan";
import fixture from "./fixtures/plan_ok.json";

// 地図のコードがまだ届かない間の、実際の Suspense fallback を確認する。
vi.mock("../src/app/components/PlanMap", () => new Promise(() => {}));
afterEach(() => setCurrentLang("ja"));
it.each(["ja", "en"] as const)("地図読込と保存の処理状態を通知する（%s）", (lang) => {
  setCurrentLang(lang);
  const controls: PlanControls = {
    plan: fixture as unknown as PlanPayload,
    busy: false,
    error: null,
    onAction: vi.fn(),
  };
  render(<PlanPanel controls={controls} onClose={vi.fn()} onSave={vi.fn()} saveState="saving" snapshotId={42} />);
  const statuses = screen.getAllByRole("status");
  expect(statuses.some((status) => status.textContent === t("plan.map_loading"))).toBe(true);
  expect(statuses.some((status) => status.textContent === t("plan.saving"))).toBe(true);
  expect(screen.getByRole("button", { name: t("plan.saving") })).toBeDisabled();
});
it.each(["ja", "en"] as const)("エラー文に内部の詳細を差し込まない（%s）", (lang) => {
  setCurrentLang(lang);
  expect(t("err.http", { status: 503 })).not.toMatch(/503|HTTP/);
  expect(t("err.plan_update_detail", { detail: "snapshot L4 chip_id" })).not.toMatch(/snapshot|L4|chip_id/);
  for (const key of [
    "err.network",
    "err.stream_failed",
    "err.stream_unreadable",
    "err.server",
    "err.stream_cut",
    "chat.empty_answer",
  ] as const) {
    expect(t(key)).not.toMatch(/ストリーミング|リクエスト|HTTP|streaming|request/i);
  }
});
