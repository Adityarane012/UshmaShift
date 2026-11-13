// Screenshots for review. Saved only when SHOT_DIR is set; otherwise this spec just checks the pages load
// without console errors.
import { expect, openDispatcher, test } from "./fixtures";

test("landing and dispatcher render without console errors", async ({ page }, info) => {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  const dir = process.env.SHOT_DIR;
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Heat has a clock." })).toBeVisible();
  if (dir) {
    for (const [name, p] of [["0100", 0.04], ["1200", 0.5], ["2030", 0.85]] as const) {
      await page.evaluate((frac) => {
        const el = document.querySelector<HTMLElement>("[data-testid=day-hero]")!;
        window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY + frac * (el.offsetHeight - window.innerHeight));
      }, p);
      await page.waitForTimeout(900);                                    // let springs settle for the picture
      await page.screenshot({ path: `${dir}/hero-${name}-${info.project.name}.png` });
    }
    await page.locator("#final").scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${dir}/landing-final-${info.project.name}.png` });
  }
  await openDispatcher(page);
  if (dir) await page.screenshot({ path: `${dir}/dispatch-${info.project.name}-1280x720.png` });
  // the offline project refuses engine requests on purpose; those failures are expected
  expect(errors.filter((e) => !/ERR_CONNECTION_REFUSED|Failed to load resource|net::/.test(e))).toEqual([]);
});
