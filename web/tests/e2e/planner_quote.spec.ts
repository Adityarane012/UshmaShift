// Planner: what a vendor quote does to the verdict. Needs the live engine (payback for a quote is calculated there).
// Expected values come from DECISIONS D20 and the Phase 5 entry (lines 129 and 386-388): simple payback = quote / net annual saving,
// breakeven = net annual saving x payback target, so a quote equal to the breakeven pays back in exactly the target (4 years).
// Hence payback(q) = 4 years x q / breakeven, with the breakeven of D47 at coal Rs 9/kg, solar window, 4-year target: Rs 14.74 L
// for the 448 kW_th that pays, wheeling included (the SPEC §9 38.3 L is the energy-only reference). The screen shows payback to
// 0.1 year, so the tolerance below is 0.15 year.
// (The offline quote box is already covered by planner.spec.ts "offline: sliders snap ... quote box says why it is off".)
import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";

const BREAKEVEN_LAKH = 14.74;     // docs/NUMBERS.md section 4
const TARGET_YEARS = 4;           // the planner's default payback target

async function openPlanner(page: Page) {
  await page.goto("/planner");
  await expect(page.getByTestId("verdict-card")).toBeVisible();
}

async function paybackYears(page: Page): Promise<number> {
  const headline = page.getByTestId("verdict-headline");
  await expect(headline).toContainText("Pays back in");
  const m = /Pays back in\s*([\d.]+)/.exec(await headline.innerText());
  expect(m, "payback figure in the headline").not.toBeNull();
  return Number(m![1]);
}

test("entering a quote switches the headline to a payback in years", async ({ page, apiDown }) => {
  test.skip(apiDown, "payback for a quote is calculated by the live engine");
  await openPlanner(page);
  await expect(page.getByTestId("verdict-headline")).toContainText("Go if the installed price is");
  await page.getByLabel("Vendor quote, in lakh").fill("10");
  await expect(page.getByTestId("verdict-card")).toHaveAttribute("data-verdict-state", "go");
  const years = await paybackYears(page);
  expect(years).toBeGreaterThan(0);
  expect(years).toBeLessThan(TARGET_YEARS);                       // inside the breakeven means inside the target
  // 10 L against a 14.74 L breakeven at a 4-year target: 4 x 10 / 14.74 = 2.71 years
  expect(years).toBeGreaterThan((TARGET_YEARS * 10) / BREAKEVEN_LAKH - 0.15);
  expect(years).toBeLessThan((TARGET_YEARS * 10) / BREAKEVEN_LAKH + 0.15);
});

test("payback scales with the quote: half the breakeven pays back in about half the target", async ({ page, apiDown }) => {
  test.skip(apiDown, "payback for a quote is calculated by the live engine");
  await openPlanner(page);
  const box = page.getByLabel("Vendor quote, in lakh");
  await box.fill("7.4");                                           // half of 14.74 L
  const half = await paybackYears(page);
  expect(Math.abs(half - TARGET_YEARS / 2)).toBeLessThan(0.15);

  await box.fill("14.6");                                          // just inside the breakeven
  const near = await paybackYears(page);
  expect(Math.abs(near - TARGET_YEARS)).toBeLessThan(0.15);
  expect(near).toBeGreaterThan(half);                              // a dearer machine takes longer to pay back
});

test("a quote does not change the engine's breakeven or the fuel, electricity and net lines", async ({ page, apiDown }) => {
  test.skip(apiDown, "payback for a quote is calculated by the live engine");
  await openPlanner(page);
  const card = page.getByTestId("verdict-card");
  const before = await card.locator("dl").innerText();
  await page.getByLabel("Vendor quote, in lakh").fill("10");
  await expect(card).toHaveAttribute("data-verdict-state", "go");
  expect(await card.locator("dl").innerText()).toBe(before);       // fuel saved, electricity added, net: separate fields, unchanged
  for (const label of ["Fuel saved", "Electricity added", "Net"]) await expect(card).toContainText(label);
});
