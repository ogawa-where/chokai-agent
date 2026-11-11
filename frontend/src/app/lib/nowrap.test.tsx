import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { keepHyphenated } from "./nowrap";
import { showLunchHours } from "./plan";

it("ハイフンでつながった語だけを折らない span で包み、ほかの文はそのまま返す", () => {
  const { container } = render(<p>{keepHyphenated("Roadside Station Nemu-no-Oka (Nemu-no-Oka)")}</p>);
  expect([...container.querySelectorAll("span.whitespace-nowrap")].map(s => s.textContent)).toEqual(["Nemu-no-Oka", "Nemu-no-Oka"]);
  expect(container.textContent).toBe("Roadside Station Nemu-no-Oka (Nemu-no-Oka)");
  expect(keepHyphenated("象潟の道の駅")).toBe("象潟の道の駅");
  expect(keepHyphenated("9:00 - 17:00")).toBe("9:00 - 17:00");
});
it("営業時間は食事の行に同じ時間帯があるとき出さない", () => {
  expect(showLunchHours({ food: "Restaurant (lunch 11:00–15:00)", hours: "11:00–15:00" })).toBe(false);
  expect(showLunchHours({ food: "Restaurant", hours: "11:00–15:00" })).toBe(true);
  expect(showLunchHours({ food: null, hours: null })).toBe(false);
});
