// Health (UI_SPEC §4.5), online and offline. Expected figures are the engine's, from the committed health.json.
import { readFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { formatNumber } from "../../lib/format";
import type { HealthPayload } from "../../lib/types";
import { expect, test } from "./fixtures";

const health = JSON.parse(readFileSync(path.resolve(__dirname, "..", "..", "..", "data", "scenarios", "health.json"), "utf8")) as HealthPayload;
const shown = (v: { value: number; unit: string }) => formatNumber(v.value, v.unit).number;
const lastForecast = health.forecasts[health.forecasts.length - 1]!;
const dated = health.forecasts.find((f) => f.cleaning_day !== null)!;
const short = health.forecasts.find((f) => f.state === "insufficient_data")!;

async function open(page: Page) {
  await page.goto("/health");
  await expect(page.getByTestId("fouling")).toBeVisible();
}
async function asOf(page: Page, day: number) {
  await page.getByLabel("As of day", { exact: true }).evaluate((el, v) => {
    const input = el as HTMLInputElement;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, String(v));
    input.dispatchEvent(new Event("input", { bubbles: true }));
  }, day);
}

test("the events are the engine's, tagged, and nothing is invented", async ({ page, apiDown }) => {
  await open(page);
  await expect(page.getByTestId(apiDown ? "offline-pill" : "live-pill")).toBeVisible();
  await expect(page.getByTestId("events").locator("li")).toHaveCount(health.events.length);
  await expect(page.getByTestId("events")).toContainText("not shown");
  await expect(page.getByTestId("efficiency")).toContainText("not shown yet");
  await expect(page.getByTestId("sim-line")).toContainText("development seed");
  await expect(page.locator('[data-provenance="untagged"]')).toHaveCount(0);
});

test("it opens on the latest day, and replaying earlier days shows each forecast as it was", async ({ page }) => {
  await open(page);
  await expect(page.getByTestId("fouling")).toHaveAttribute("data-state", lastForecast.state);
  await asOf(page, dated.seq);
  await expect(page.getByTestId("fouling")).toHaveAttribute("data-state", dated.state);
  await expect(page.getByTestId("forecast")).toContainText(shown(dated.cleaning_day!));
  await expect(page.getByTestId("forecast")).toContainText(shown(health.cleaning_cost));
  await asOf(page, short.seq);
  await expect(page.getByTestId("forecast")).toContainText("to project a date");
});

test("the overview's boiler action opens this screen", async ({ page }) => {
  await page.goto("/overview");
  await page.locator('[data-action="boiler_fixes"]').getByRole("link").click();
  await expect(page).toHaveURL(/\/health$/);
});

for (const width of [360, 768, 1920]) {
  test(`${width}px wide: no horizontal page scroll on Health`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("accessibility: no serious or critical axe violations on Health", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open(page);
  const result = await new AxeBuilder({ page }).analyze();
  expect(result.violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
});

test("what the screen can show comes first; the figure that is not built is said after it", async ({ page }) => {
  await page.goto("/health");
  const trend = page.getByRole("heading", { name: "The stack temperature shows when to clean" });
  const events = page.getByRole("heading", { name: "What the detectors flagged" });
  const note = page.getByTestId("efficiency");
  await expect(trend).toBeVisible();
  await expect(note).toContainText("not shown yet");
  await page.waitForTimeout(800);                                    // the entrance motion settles
  const at = async (l: typeof note) => (await l.boundingBox())!.y;
  expect(await at(trend)).toBeLessThan(await at(note));
  expect(await at(events)).toBeLessThan(await at(note));
});
