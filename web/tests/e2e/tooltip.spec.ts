// A provenance tooltip must stay readable: its text inside its box, and its box inside the window.
import type { Locator, Page } from "@playwright/test";
import { expect, test } from "./fixtures";

/** The chip furthest to the right, or to the left, among those on screen without scrolling sideways. */
async function edgeChip(page: Page, side: "right" | "left"): Promise<Locator> {
  const chips = page.locator("[data-provenance]:visible");
  await expect(chips.first()).toBeVisible();
  const edges = await chips.evaluateAll((all) => all.map((c) => c.getBoundingClientRect().left));
  const best = side === "right" ? Math.max(...edges) : Math.min(...edges);
  return chips.nth(edges.indexOf(best));
}

async function expectReadable(page: Page, chip: Locator) {
  await chip.focus();                                                   // keyboard and pointer open the same tooltip
  const tip = page.getByRole("tooltip");
  await expect(tip).toBeVisible();
  const box = (await tip.boundingBox())!;
  expect(box.x, "left edge").toBeGreaterThanOrEqual(0);
  expect(box.x + box.width, "right edge").toBeLessThanOrEqual(page.viewportSize()!.width);
  expect(await tip.evaluate((el) => el.scrollWidth - el.clientWidth), "text past the box").toBeLessThanOrEqual(1);
  await chip.blur();
  await expect(tip).toHaveCount(0);
}

for (const width of [1920, 360]) {
  for (const path of ["/", "/overview", "/dispatch", "/evidence"]) {
    test(`${width}px: source tooltips on ${path} stay inside their box and the window`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.goto(path);
      await page.waitForTimeout(1000);                                  // charts and cards settle
      await expectReadable(page, await edgeChip(page, "right"));
      await expectReadable(page, await edgeChip(page, "left"));
    });
  }
}
