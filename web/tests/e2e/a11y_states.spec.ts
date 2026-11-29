// axe on the states the page-level checks in dispatcher.spec.ts, overview.spec.ts and planner.spec.ts do not reach:
// the Dispatcher's table view, delay list, re-plan result and reject form; the landing hero mid-day and the reduced-motion
// final frame; the Planner with a quote. Serious and critical findings fail; the list is printed with the offending nodes.
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, openDispatcher, test } from "./fixtures";

async function expectNoSeriousViolations(page: Page) {
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(1000);                       // entrance animations and count-ups settle, so contrast is read at rest
  const r = await new AxeBuilder({ page }).analyze();
  const bad = r.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad.map((v) => `${v.id} (${v.impact}): ${v.nodes.length} x ${v.nodes.slice(0, 2).map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
}

async function scrubTo(page: Page, frac: number) {
  await page.evaluate((p) => {
    const el = document.querySelector<HTMLElement>("[data-testid=day-hero]")!;
    window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY + p * (el.offsetHeight - window.innerHeight));
  }, frac);
}

test("accessibility: Dispatcher table view", async ({ page }) => {
  await openDispatcher(page);
  await page.getByRole("button", { name: "View as table" }).click();
  await expect(page.getByRole("table", { name: "Plan by 15-minute slot" })).toBeVisible();
  await expectNoSeriousViolations(page);
});

test("accessibility: Dispatcher with the delay list open", async ({ page }) => {
  await openDispatcher(page);
  await page.keyboard.press("d");
  await expect(page.getByRole("dialog", { name: "Simulate a delay" })).toBeVisible();
  await expectNoSeriousViolations(page);
});

test("accessibility: Dispatcher after a re-plan (diff strip, highlighted slots)", async ({ page, apiDown: offline }) => {
  await openDispatcher(page);
  await page.keyboard.press("d");
  const dialog = page.getByRole("dialog", { name: "Simulate a delay" });
  if (offline) {
    await dialog.getByRole("button", { name: "Show the pre-solved delay" }).click();
  } else {
    for (const id of ["B01", "B02", "B03"]) await dialog.locator(`input[data-batch="${id}"]`).check();
    await dialog.getByLabel("Delay in minutes").selectOption("180");
    await dialog.getByTestId("replan").click();
  }
  await expect(page.getByTestId("diff-summary")).toBeVisible();
  await page.keyboard.press("Escape");
  await expectNoSeriousViolations(page);
});

test("accessibility: Dispatcher with the reject form open and after Accept", async ({ page }) => {
  await openDispatcher(page);
  await page.getByRole("button", { name: "Reject", exact: true }).click();
  await expect(page.getByLabel("Reason for rejecting")).toBeVisible();
  await expectNoSeriousViolations(page);
  await page.getByRole("button", { name: "Reject plan" }).click();
  await expectNoSeriousViolations(page);
});

test("accessibility: Planner with a vendor quote", async ({ page, apiDown }) => {
  test.skip(apiDown, "the quote box needs the live engine");
  await page.goto("/planner");
  await expect(page.getByTestId("verdict-card")).toBeVisible();
  await page.getByLabel("Vendor quote, in lakh").fill("10");
  await expect(page.getByTestId("verdict-card")).toHaveAttribute("data-verdict-state", "go");
  await expectNoSeriousViolations(page);
});

for (const [name, frac] of [["noon (solar hours)", 0.5], ["evening peak", 0.85]] as const) {
  test(`accessibility: landing hero at ${name}`, async ({ page }) => {
    await page.goto("/");
    await expect(page.getByTestId("day-hero")).toBeVisible();
    await scrubTo(page, frac);
    await expect(page.getByTestId("day-hero")).toContainText(frac === 0.5 ? "Solar hours" : "Evening peak");
    await expectNoSeriousViolations(page);
  });
}

test("accessibility: landing final frame with reduced motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Heat has a clock." })).toBeVisible();
  await expectNoSeriousViolations(page);
});
