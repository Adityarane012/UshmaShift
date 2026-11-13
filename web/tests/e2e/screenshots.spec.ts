// Screenshots for review. Saved only when SHOT_DIR is set; otherwise this spec just checks the pages load
// without console errors.
import { expect, openDispatcher, test } from "./fixtures";

test("landing and dispatcher render without console errors", async ({ page }, info) => {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  const dir = process.env.SHOT_DIR;
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Heat has a clock." })).toBeVisible();
  if (dir) await page.screenshot({ path: `${dir}/landing-${info.project.name}.png`, fullPage: true });
  await openDispatcher(page);
  if (dir) await page.screenshot({ path: `${dir}/dispatch-${info.project.name}-1280x720.png` });
  // the offline project refuses engine requests on purpose; those failures are expected
  expect(errors.filter((e) => !/ERR_CONNECTION_REFUSED|Failed to load resource|net::/.test(e))).toEqual([]);
});
