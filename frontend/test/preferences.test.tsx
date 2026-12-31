import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { PlanPreferences } from "../src/app/components/PlanTheme";
import { LangProvider } from "../src/app/lib/i18n";

it.each(["ja", "en"] as const)("plan preferences (%s)", (lang) => {
  render(
    <LangProvider initial={lang}>
      <PlanPreferences preferences={["quiet", "less_walking"]} />
    </LangProvider>,
  );
  expect(screen.getByTestId("plan-preferences").textContent).toBe(
    lang === "ja" ? "好みを反映：静かに過ごしたい・歩きは少なめ" : "Reflecting: a quieter day, less walking",
  );
});
it("empty preferences have no header", () => {
  render(
    <LangProvider initial="en">
      <PlanPreferences preferences={[]} />
    </LangProvider>,
  );
  expect(screen.queryByTestId("plan-preferences")).toBeNull();
});
