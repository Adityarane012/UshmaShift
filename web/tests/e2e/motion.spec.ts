// The landing hero and in-app motion (D35). Scroll positions are set directly so the checks are exact.
import { expect, openDispatcher, test } from "./fixtures";

/** Scroll the hero to a fraction of its scroll range (0 = 00:00, 1 = 24:00). */
async function scrubTo(page: import("@playwright/test").Page, p: number) {
  await page.evaluate((frac) => {
    const el = document.querySelector<HTMLElement>("[data-testid=day-hero]")!;
    const top = el.getBoundingClientRect().top + window.scrollY;
    window.scrollTo(0, top + frac * (el.offsetHeight - window.innerHeight));
  }, p);
}

const clockText = (page: import("@playwright/test").Page) =>
  page.getByTestId("day-hero").locator("svg text").filter({ hasText: /^\d\d:\d\d$/ });

test("the hero scrubs a day: night, solar hours, evening peak", async ({ page }) => {
  await page.goto("/");
  const hero = page.getByTestId("day-hero");
  await expect(hero).toBeVisible();

  await scrubTo(page, 0.05);                                          // ~01:12
  await expect(clockText(page)).toHaveText(/^0[01]:\d\d$/);
  await expect(hero).toContainText("Normal hours");

  await scrubTo(page, 0.5);                                           // 12:00
  await expect(clockText(page)).toHaveText(/^1[12]:\d\d$/);
  await expect(hero).toContainText("Solar hours");
  await expect(hero).toContainText("HEAT PUMP ON");
  await expect(hero.getByText("₹651", { exact: false })).toBeVisible();   // the engine's solar ₹/GJ, with wheeling

  await scrubTo(page, 0.85);                                          // ~20:24
  await expect(clockText(page)).toHaveText(/^20:\d\d$/);
  await expect(hero).toContainText("Evening peak");
  await expect(hero).toContainText("HEAT PUMP OFF");
  await expect(hero.getByText("₹941", { exact: false })).toBeVisible();

  // past the hero, the final frame
  await page.locator("#final").scrollIntoViewIfNeeded();
  await expect(page.getByRole("heading", { name: "Heat has a clock." })).toBeInViewport();
});

test("Skip the day jumps to the final frame", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Skip the day" }).click();
  await expect(page.getByRole("link", { name: "Open the plant" })).toBeInViewport();
});

test("with reduced motion the hero is gone and the final frame is the page", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Heat has a clock." })).toBeInViewport();
  await expect(page.getByTestId("day-hero")).toHaveCount(0);
});

test("the delay picker opens and closes as a panel, not a jump", async ({ page }) => {
  await openDispatcher(page);
  await page.keyboard.press("d");
  const dialog = page.getByRole("dialog", { name: "Simulate a delay" });
  await expect(dialog).toBeVisible();
  // mid-animation it is scaled: Motion writes a transform on the panel
  expect(await dialog.evaluate((el) => (el as HTMLElement).style.transform)).not.toBe("");
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
});

test("reduced motion: panels and numbers appear without animating", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openDispatcher(page);
  await page.keyboard.press("d");
  const dialog = page.getByRole("dialog", { name: "Simulate a delay" });
  await expect(dialog).toBeVisible();
  const t = await dialog.evaluate((el) => (el as HTMLElement).style.transform);
  expect(t === "" || t === "none").toBe(true);
});
