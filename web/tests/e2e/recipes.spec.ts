// Recipe & Pinch (UI_SPEC §4.4), online and offline. Expected figures are the engine's, from the committed scenario.
import { readFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { formatNumber } from "../../lib/format";
import type { ScenarioPayload } from "../../lib/types";
import { expect, test } from "./fixtures";

const ref = JSON.parse(readFileSync(path.resolve(__dirname, "..", "..", "..", "data", "scenarios", "reference_day.json"), "utf8")) as ScenarioPayload;
const shown = (v: { value: number; unit: string }) => formatNumber(v.value, v.unit).number;

async function open(page: Page) {
  await page.goto("/recipes");
  await expect(page.getByTestId("composite")).toBeVisible();
}

test("the day's batches, heat totals and pinch figures are the engine's, all tagged", async ({ page, apiDown }) => {
  await open(page);
  await expect(page.getByTestId(apiDown ? "offline-pill" : "live-pill")).toBeVisible();
  await expect(page.getByTestId("gantt").locator("[data-machine]")).toHaveCount(new Set(ref.batches.map((b) => b.machine_id)).size);
  await expect(page.getByTestId("compiled-heat")).toContainText(shown(ref.demand.totals.eligible_gj_per_day));
  const bank = page.getByTestId("bank-card");
  await expect(bank).toContainText(shown(ref.pinch.recoverable_gj_per_day));
  await expect(bank).toContainText(shown(ref.pinch.claimed_gj_per_day));
  await expect(bank).toContainText(shown(ref.pinch.claimed_share_of_recoverable!));
  await expect(page.getByTestId("range-bar")).toHaveAttribute("data-within", String(ref.pinch.intensity.within_published_range));
  await expect(page.getByTestId("placement").locator("[data-ok]")).toHaveCount(2);
  await expect(page.locator('[data-provenance="untagged"]')).toHaveCount(0);
});

test("the tariff ribbon sits above both time charts", async ({ page }) => {
  await open(page);
  await expect(page.getByLabel("Tariff windows over the day")).toHaveCount(2);
});

test("batches and curves can be read as tables", async ({ page }) => {
  await open(page);
  await page.getByTestId("gantt").getByRole("button", { name: "View as table" }).click();
  await expect(page.getByTestId("gantt").locator("tbody tr")).toHaveCount(ref.batches.length);
  await page.getByTestId("composite").getByRole("button", { name: "View as table" }).click();
  await expect(page.getByTestId("composite").locator("tbody tr")).toHaveCount(ref.pinch.hot_curve.length + ref.pinch.cold_curve.length);
});

test("the overview's effluent action opens this screen", async ({ page }) => {
  await page.goto("/overview");
  await page.locator('[data-action="effluent_recovery"]').getByRole("link").click();
  await expect(page).toHaveURL(/\/recipes$/);
});

for (const width of [360, 768, 1920]) {
  test(`${width}px wide: no horizontal page scroll on Recipe & Pinch`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page);
    await page.evaluate(() => document.fonts.ready);                   // measured on the settled page: fallback fonts
    await page.waitForTimeout(1500);                                   // and half-drawn cards can hide an overflow
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("accessibility: no serious or critical axe violations on Recipe & Pinch", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open(page);
  const result = await new AxeBuilder({ page }).analyze();
  expect(result.violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
});
