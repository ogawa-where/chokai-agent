import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { WeatherIcon } from "../src/app/components/WeatherIcon";
import { PlanTheme } from "../src/app/components/PlanTheme";
import type { PlanPayload } from "../src/app/lib/plan";

afterEach(cleanup);
it.each([
  ["100", "sun"],
  ["101", "cloud-sun"],
  ["200", "cloud"],
  ["300", "cloud-rain"],
  ["400", "cloud-snow"],
])("予報コード %s を共通アイコンにする", (code, icon) => {
  const { container } = render(<WeatherIcon code={code} />);
  expect(container.querySelector(`.lucide-${icon}`)).toHaveAttribute("aria-hidden", "true");
});
it("テーマはラベルのない薄い14pxの1行にし、未設定なら表示しない", () => {
  const { rerender } = render(<PlanTheme theme={{ text: "知ることを大事にした1日" } as PlanPayload["theme"]} />);
  expect(screen.getByTestId("plan-theme")).toHaveTextContent("知ることを大事にした1日");
  expect(screen.getByTestId("plan-theme")).toHaveClass("text-sm", "text-muted-foreground", "line-clamp-2");
  expect(screen.queryByText("この日のテーマ")).toBeNull();
  rerender(<PlanTheme theme={null} />);
  expect(screen.queryByTestId("plan-theme")).toBeNull();
});
