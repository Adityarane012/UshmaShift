// Demo mode (UI_SPEC §5, script PROJECT §9). Runs live and offline: the talk must work with the engine stopped.
// Expected figures come from the committed scenario files.
import { readFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import type { HealthPayload, ScenarioPayload } from "../../lib/types";
import { expect, test } from "./fixtures";

const data = <T,>(name: string) =>
  JSON.parse(readFileSync(path.resolve(__dirname, "..", "..", "..", "data", "scenarios", `${name}.json`), "utf8")) as T;
const delayed = data<ScenarioPayload>("delay_3h").disruption!;
const plantCoal = data<ScenarioPayload>("reference_day").plant.inputs.find((i) => i.field === "coal_rs_per_kg")!.value.value;
const latestDated = [...data<HealthPayload>("health").forecasts].reverse().find((f) => f.cleaning_day !== null)!;

const rail = (page: Page) => page.getByTestId("demo-rail");
const step = (page: Page, n: number) => rail(page).locator(`[data-demo-step="${n}"]`);
const current = (page: Page) => rail(page).locator('[aria-current="step"]');

async function start(page: Page, url = "/recipes?demo=1") {
  await page.goto(url);
  await expect(rail(page)).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}
async function jump(page: Page, n: number) {
  await page.keyboard.press(String(n));
  await expect(step(page, n)).toHaveAttribute("aria-current", "step");
}

test("without the flag there is no demo mode at all", async ({ page }) => {
  await page.goto("/overview");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(rail(page)).toHaveCount(0);
  await page.keyboard.press("3");
  await page.keyboard.press("Space");
  await page.waitForTimeout(500);
  await expect(page).toHaveURL(/\/overview$/);
});

test("the flag shows eight steps, the current one marked, and a clock against six minutes", async ({ page }) => {
  await start(page);
  await expect(rail(page).locator("[data-demo-step]")).toHaveCount(8);
  await expect(current(page)).toHaveAttribute("data-demo-step", "1");
  const timer = page.getByTestId("demo-timer");
  await expect(timer).toContainText("/ 6:00");
  const first = await timer.innerText();
  await expect.poll(() => timer.innerText(), { timeout: 5000 }).not.toBe(first);
});

test("the keys walk the whole script, each step on its screen and in view", async ({ page }) => {
  await start(page);
  const places: [number, RegExp, string][] = [
    [1, /\/recipes/, "compiled-heat"], [2, /\/overview/, "clock-flip"], [3, /\/dispatch/, "plan"], [5, /\/recipes/, "pinch"],
    [6, /\/health/, "fouling"], [7, /\/planner/, "verdict"], [8, /\/evidence/, "evaluation"],
  ];
  for (const [n, url, anchor] of places) {
    await jump(page, n);
    await expect(page).toHaveURL(url);
    await expect(page).toHaveURL(/demo=1/);
    await expect(page.locator(`[data-demo="${anchor}"]`)).toBeInViewport();
  }
  await expect(page.locator('[data-provenance="untagged"]')).toHaveCount(0);
});

test("space moves to the next step and stops at the last", async ({ page }) => {
  await start(page);
  await page.keyboard.press("Space");
  await expect(current(page)).toHaveAttribute("data-demo-step", "2");
  await expect(page).toHaveURL(/\/overview/);
  await jump(page, 8);
  await page.locator("body").click({ position: { x: 200, y: 120 } });
  await page.keyboard.press("Space");
  await page.waitForTimeout(300);
  await expect(current(page)).toHaveAttribute("data-demo-step", "8");
});

test("step 4 has the three batches and the delay chosen, so one key press re-plans", async ({ page, apiDown }) => {
  await start(page, "/dispatch?demo=1");
  await jump(page, 4);
  const dialog = page.getByRole("dialog", { name: "Simulate a delay" });
  await expect(dialog).toBeVisible();
  const group = delayed.delays[0]!;
  if (apiDown) {
    await expect(dialog.getByRole("button", { name: "Show the pre-solved delay" })).toBeFocused();
  } else {
    for (const id of group.batch_ids) await expect(dialog.locator(`input[data-batch="${id}"]`)).toBeChecked();
    await expect(dialog.locator("input[data-batch]:checked")).toHaveCount(group.batch_ids.length);
    await expect(dialog.getByLabel("Delay in minutes")).toHaveValue(String(group.delay_min.value));
    await expect(dialog.getByTestId("replan")).toBeFocused();
  }
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("changed-count")).toHaveText(String(delayed.diff!.changed_slots.length));
});

test("going back to step 3 shows the original plan again", async ({ page }) => {
  await start(page, "/dispatch?demo=1");
  await jump(page, 4);
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("diff-summary")).toBeVisible();
  await jump(page, 3);
  await expect(page.getByTestId("diff-summary")).toHaveCount(0);
  await expect(page.getByRole("dialog", { name: "Simulate a delay" })).toHaveCount(0);
});

// the first dated forecast rests on a rise of a fraction of a degree and lands far off; the latest one has the most to go on
test("step 6 opens the fouling forecast on the latest day that gives a cleaning date", async ({ page }) => {
  await start(page);
  await jump(page, 6);
  await expect(page.getByLabel("As of day")).toHaveValue(String(latestDated.seq));
  await expect(page.getByTestId("forecast")).toContainText("Cleaning pays");
  await expect(page.getByTestId("forecast")).toContainText("after the month began");
});

/** Record every state the verdict card passes through: "not_yet", "part" (yes up to a size) or "whole". */
async function watchVerdict(page: Page) {
  await page.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { seenVerdicts: string[] }).seenVerdicts = seen;
    new MutationObserver(() => {
      // while the card cross-fades only the incoming one counts, and it is the last in the document
      const cards = document.querySelectorAll('[data-testid="verdict-card"]');
      const card = cards[cards.length - 1];
      if (!card) return;
      const state = card.getAttribute("data-verdict-state");
      const kind = state === "not_yet" ? "not_yet" : card.querySelector('[data-testid="verdict-size"]') ? "part" : "whole";
      if (seen[seen.length - 1] !== kind) seen.push(kind);
    }).observe(document, { subtree: true, childList: true, attributes: true });
  });
}
const verdicts = (page: Page) => page.evaluate(() => (window as unknown as { seenVerdicts: string[] }).seenVerdicts);

test("step 7 walks the coal price up: not yet, yes up to a size, the whole design; rests on the plant's price", async ({ page }) => {
  await watchVerdict(page);
  await start(page, "/planner?demo=1");
  await expect(page.getByTestId("verdict-card")).toBeVisible();
  await jump(page, 7);
  const typed = page.getByLabel("Coal price, typed");
  await expect(typed).toHaveValue("7");
  await expect(typed).toHaveValue("12", { timeout: 20_000 });
  await expect(page.getByTestId("verdict-card")).toHaveAttribute("data-verdict-state", "go_if_at_most");
  await expect(page.getByTestId("verdict-size")).toHaveCount(0);
  // the walk ends where the script's headline is: the plant's own coal price
  await expect(typed).toHaveValue(String(plantCoal), { timeout: 20_000 });
  await expect(page.getByTestId("verdict-size")).toBeVisible();
  const walk = (await verdicts(page)).join(" > ");
  expect(walk).toContain("not_yet > part > whole > part");
  // the slider is the presenter's again
  await typed.fill("10");
  await typed.press("Enter");
  await page.waitForTimeout(1500);
  await expect(typed).toHaveValue("10");
});

test("touching the slider during the walk stops it", async ({ page }) => {
  await start(page, "/planner?demo=1");
  await expect(page.getByTestId("verdict-card")).toBeVisible();
  await jump(page, 7);
  const typed = page.getByLabel("Coal price, typed");
  await expect(typed).toHaveValue("7");
  await typed.fill("10");
  await typed.press("Enter");
  await page.waitForTimeout(2000);
  await expect(typed).toHaveValue("10");
});

test("typing a number into a field does not jump", async ({ page }) => {
  await start(page, "/planner?demo=1");
  await jump(page, 7);
  const typed = page.getByLabel("Coal price, typed");
  await typed.fill("");
  await typed.pressSequentially("8");
  await page.waitForTimeout(300);
  await expect(current(page)).toHaveAttribute("data-demo-step", "7");
  await expect(page).toHaveURL(/\/planner/);
});

test("the flag survives moving between screens by the side rail", async ({ page }) => {
  await start(page, "/overview?demo=1");
  await page.getByRole("navigation", { name: "Screens" }).getByRole("link", { name: /Health/ }).click();
  await expect(page).toHaveURL(/\/health$/);
  await expect(rail(page)).toBeVisible();
});

test("a step button works with the mouse", async ({ page }) => {
  await start(page);
  await step(page, 8).click();
  await expect(page).toHaveURL(/\/evidence/);
  await expect(current(page)).toHaveAttribute("data-demo-step", "8");
});

test("at the projector size the rail and the Dispatcher fit without scrolling the page", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await start(page, "/dispatch?demo=1");
  await expect(page.getByTestId("readout")).toBeVisible();
  const box = (await rail(page).boundingBox())!;
  expect(box.y + box.height).toBeLessThanOrEqual(720);
  const overflow = await page.evaluate(() => [document.documentElement.scrollWidth - window.innerWidth,
    document.documentElement.scrollHeight - window.innerHeight]);
  expect(overflow[0]).toBeLessThanOrEqual(0);
  expect(overflow[1]).toBeLessThanOrEqual(0);
});

test("accessibility: no serious or critical axe violations with the rail shown", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await start(page, "/overview?demo=1");
  const result = await new AxeBuilder({ page }).analyze();
  expect(result.violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
});

test("jumping scrolls the screen, never the shell: the top bar and the rail stay put", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await start(page);
  for (const n of [1, 5, 6, 7, 8, 2, 3, 4]) {
    await jump(page, n);
    await expect(page.locator("header").first()).toContainText("tariff");
    await page.waitForTimeout(700);
    const top = (await page.locator("header").first().boundingBox())!;
    const bottom = (await rail(page).boundingBox())!;
    expect(Math.round(top.y), `top bar after step ${n}`).toBe(0);
    expect(Math.round(bottom.y + bottom.height), `rail after step ${n}`).toBe(720);
  }
});

test("the Health data is asked for as soon as demo mode starts, not when its step comes", async ({ page }) => {
  // the engine takes some seconds to work the month out the first time: not in the middle of the talk
  const asked = page.waitForRequest((r) => /(:8000\/health$|\/scenarios\/health\.json$)/.test(r.url()), { timeout: 15_000 });
  await page.goto("/recipes?demo=1");
  await asked;
});

test("at the projector size the Dispatcher still shows its readout above the rail", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await start(page, "/dispatch?demo=1");
  const readout = page.getByTestId("readout");
  await expect(readout).toBeVisible();
  await page.waitForTimeout(800);                                    // the entrance motion and the charts settle
  const r = (await readout.boundingBox())!;
  const bar = (await rail(page).boundingBox())!;
  expect(r.y + r.height).toBeLessThanOrEqual(bar.y + 1);
});
