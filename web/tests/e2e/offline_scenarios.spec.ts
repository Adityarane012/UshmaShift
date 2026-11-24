// The offline fallback (web/CLAUDE.md): with the API refused, the screens render from data/scenarios and the top bar says
// "offline scenario". The "offline" project refuses every request to the engine; the "online" project checks the opposite pill.
// Expected figures are read from the committed scenario files and formatted the way the screen does.
import { readFileSync } from "node:fs";
import path from "node:path";
import { formatNumber } from "../../lib/format";
import type { PlannerGrid, ScenarioPayload } from "../../lib/types";
import { expect, test } from "./fixtures";

const scenarios = path.resolve(__dirname, "..", "..", "..", "data", "scenarios");
const ref = JSON.parse(readFileSync(path.join(scenarios, "reference_day.json"), "utf8")) as ScenarioPayload;
const grid = JSON.parse(readFileSync(path.join(scenarios, "planner_grid.json"), "utf8")) as PlannerGrid;

const flip = (id: string) => ref.planner.clock_flip.find((c) => c.id === id)!.rs_per_gj_useful;

for (const screen of ["/overview", "/dispatch", "/planner"] as const) {
  test(`${screen}: the top bar shows the data source, and the page has no engine-error card`, async ({ page, apiDown }) => {
    await page.goto(screen);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const live = page.getByTestId("live-pill");
    const off = page.getByTestId("offline-pill");
    if (apiDown) {
      await expect(off).toBeVisible();
      await expect(off).toHaveText(/offline scenario/i);
      await expect(off).toHaveAttribute("role", "status");
      await expect(live).toHaveCount(0);
      // the day-bound screens name the scenario in the top bar so the reader knows which day they are looking at
      if (screen !== "/planner") await expect(page.locator("header")).toContainText(ref.scenario.title);
    } else {
      await expect(live).toBeVisible();
      await expect(live).toHaveText(/live engine/i);
      await expect(off).toHaveCount(0);
    }
    await expect(page.getByTestId("engine-error")).toHaveCount(0);
  });
}

test("/overview renders the scenario's five prices, in both projects", async ({ page }) => {
  await page.goto("/overview");
  await expect(page.locator("[data-bar]")).toHaveCount(5);
  for (const id of ["coal_today", "coal_after_fixes", "heat_pump_solar", "heat_pump_normal", "heat_pump_peak"]) {
    const v = flip(id);
    await expect(page.locator(`[data-bar="${id}"]`)).toContainText(formatNumber(v.value, v.unit).number);
  }
});

test("/dispatch renders the scenario's plan cost and the tariff, in both projects", async ({ page }) => {
  await page.goto("/dispatch");
  const totals = ref.dispatch.plan.totals!;
  const decision = page.getByRole("complementary", { name: "Decision" });
  await expect(decision).toContainText(formatNumber(totals.cost_rs_per_day.value, totals.cost_rs_per_day.unit).number);
  await expect(decision).toContainText(formatNumber(totals.fuel_gj_per_day.value, totals.fuel_gj_per_day.unit).number);
  for (const w of ref.tariff.windows) {
    await expect(page.locator(`[data-window="${w.name}"]`)).toContainText(formatNumber(w.price_rs_per_kwh.value, w.price_rs_per_kwh.unit).number);
  }
});

test("/planner renders the scenario's default verdict, in both projects", async ({ page }) => {
  await page.goto("/planner");
  const p = grid.points.find((q) => q.coal_rs_per_kg.value === 9 && q.payback_target_years.value === 4)!;
  await expect(page.getByTestId("verdict-card")).toBeVisible();
  await expect(page.getByTestId("verdict-headline")).toContainText(formatNumber(p.breakeven_capex_rs.solar!.value, "₹").number);
});

test("an offline reload keeps the pill: a second visit to another screen still says offline scenario", async ({ page, apiDown }) => {
  test.skip(!apiDown, "the engine is up in this project");
  await page.goto("/overview");
  await expect(page.getByTestId("offline-pill")).toBeVisible();
  await page.getByRole("navigation", { name: "Screens" }).getByRole("link", { name: "Planner" }).click();
  await expect(page).toHaveURL(/\/planner$/);
  await expect(page.getByTestId("offline-pill")).toBeVisible();
  await page.getByRole("navigation", { name: "Screens" }).getByRole("link", { name: "Dispatcher" }).click();
  await expect(page).toHaveURL(/\/dispatch$/);
  await expect(page.getByTestId("offline-pill")).toBeVisible();
  await expect(page.getByTestId("readout")).toBeVisible();
});

test("the landing page needs no engine: its figures come from the scenario file, with or without the API", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Heat has a clock." })).toBeVisible();
  const list = page.getByRole("list", { name: "Cost of a gigajoule of useful heat by source and hour" });
  for (const id of ["heat_pump_solar", "heat_pump_normal", "heat_pump_peak", "coal_after_fixes"]) {
    const v = flip(id);
    await expect(list).toContainText(formatNumber(v.value, v.unit).number);
  }
  // the landing sits outside the app shell, so it has no data-source pill to show
  await expect(page.getByTestId("offline-pill")).toHaveCount(0);
  await expect(page.getByTestId("live-pill")).toHaveCount(0);
});
