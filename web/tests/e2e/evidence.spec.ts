// Evidence screen (UI_SPEC §4.6), online and offline. Expected figures come from the committed evidence.json (the engine's
// own output), formatted the way the screen formats them.
import { readFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { formatNumber } from "../../lib/format";
import type { EvidencePayload } from "../../lib/types";
import { expect, test } from "./fixtures";

const ev = JSON.parse(readFileSync(path.resolve(__dirname, "..", "..", "..", "data", "scenarios", "evidence.json"), "utf8")) as EvidencePayload;
const row = (comparison: string, id: string) => ev.comparisons.find((c) => c.id === comparison)!.rows.find((r) => r.id === id)!;
const shown = (v: { value: number; unit: string }) => formatNumber(v.value, v.unit).number;

async function open(page: Page) {
  await page.goto("/evidence");
  await expect(page.getByTestId("caveats")).toBeVisible();
}

test("the headline figures are the engine's, tagged, with rupees, fuel and electricity apart", async ({ page, apiDown }) => {
  await open(page);
  await expect(page.getByTestId(apiDown ? "offline-pill" : "live-pill")).toBeVisible();
  for (const c of ev.comparisons) {
    const table = page.getByTestId(`compare-${c.id}`);
    for (const id of ["cost_saved_rs", "demand_charge_saved_rs", "cost_saved_month_billed_rs", "fuel_saved_gj",
      "hp_elec_added_kwh", "peak_kva_added"]) {
      await expect(table.locator(`[data-row="${id}"]`)).toContainText(shown(row(c.id, id).median));
    }
  }
  await expect(page.locator('[data-provenance="untagged"]')).toHaveCount(0);
});

test("the limits are on the screen, the demand-charge one with the tariff's rate", async ({ page }) => {
  await open(page);
  const caveats = page.getByTestId("caveats");
  await expect(caveats.locator('[data-caveat="not_blind"]')).toContainText("Not blind");
  await expect(caveats.locator('[data-caveat="simulated"]')).toContainText("no plant data");
  const demand = caveats.locator('[data-caveat="demand_charge"]');
  await expect(demand).toContainText("include wheeling and the demand charge");
  await expect(demand).toContainText("ratchet");
  await expect(demand).toContainText(shown(ev.demand_charge!));
  await expect(page.getByTestId("not-reported")).toContainText("CO₂");
});

test("weak detector results are shown as they came out, secondary rows labelled", async ({ page }) => {
  await open(page);
  const table = page.getByTestId("detectors");
  for (const d of ev.detectors) {
    await expect(table.locator(`[data-row="${d.id}"]`)).toContainText(shown(d.recall));
  }
  await expect(table.locator('[data-row="steam_trap"]')).toContainText("secondary");
  await expect(table.locator('[data-row="condensate"]')).not.toContainText("secondary");
});

test("the day strip can be picked and read as a table", async ({ page }) => {
  await open(page);
  const strip = page.getByTestId("day-strip");
  const third = ev.day_strip!.days[2]!;
  await strip.getByRole("button", { name: new RegExp(`^Day ${third.seq}:`) }).click();
  await expect(strip.getByTestId("picked-day")).toContainText(shown(third.saved));
  await strip.getByRole("button", { name: "View as table" }).click();
  await expect(strip.locator("tbody tr")).toHaveCount(ev.day_strip!.days.length);
});

test("the assumption register filters by tag", async ({ page }) => {
  await open(page);
  const register = page.getByTestId("register");
  const all = await register.locator("tbody tr").count();
  await register.getByRole("group", { name: "Show inputs by tag" }).getByRole("button", { name: "ASSUME" }).click();
  const some = await register.locator("tbody tr").count();
  expect(some).toBeGreaterThan(0);
  expect(some).toBeLessThan(all);
  await expect(register.locator('tbody tr:not([data-provenance-row="assumption"])')).toHaveCount(0);
});

for (const width of [360, 768, 1920]) {
  test(`${width}px wide: no horizontal scroll on Evidence`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("accessibility: no serious or critical axe violations on Evidence", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open(page);
  const result = await new AxeBuilder({ page }).analyze();
  expect(result.violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
});
