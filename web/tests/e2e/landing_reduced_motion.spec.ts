// prefers-reduced-motion on the landing page (D35, UI_SPEC §2.5, §6): the scroll-scrubbed hero is not shown, the static
// final frame is the whole page, and nothing on it is animating. A control run without the preference shows the hero, so
// these checks fail if the preference stops mattering. The landing needs no engine, so it behaves the same in both projects.
import { readFileSync } from "node:fs";
import path from "node:path";
import { formatNumber } from "../../lib/format";
import type { ScenarioPayload } from "../../lib/types";
import { expect, test } from "./fixtures";

const ref = JSON.parse(
  readFileSync(path.resolve(__dirname, "..", "..", "..", "data", "scenarios", "reference_day.json"), "utf8"),
) as ScenarioPayload;
const flip = (id: string) => ref.planner.clock_flip.find((c) => c.id === id)!.rs_per_gj_useful;

test("control: without the preference the pinned hero is shown and the page is several screens tall", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/");
  const hero = page.getByTestId("day-hero");
  await expect(hero).toBeVisible();
  expect(await hero.evaluate((el) => getComputedStyle(el).display)).not.toBe("none");
  const { h, vh } = await page.evaluate(() => ({ h: document.documentElement.scrollHeight, vh: window.innerHeight }));
  expect(h).toBeGreaterThan(3 * vh);
});

test("reduced motion: the hero takes no space and the page is the final frame alone", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Heat has a clock." })).toBeInViewport();
  // either the hero is not in the DOM, or the stylesheet hides it: it never takes up scroll height
  const hero = page.locator("[data-hero]");
  for (const el of await hero.all()) expect(await el.evaluate((e) => getComputedStyle(e).display)).toBe("none");
  const { h, vh } = await page.evaluate(() => ({ h: document.documentElement.scrollHeight, vh: window.innerHeight }));
  expect(h, "no 420vh scroll track").toBeLessThan(2.5 * vh);
});

test("reduced motion: the final frame shows the engine's three prices against the coal line, the SEC step and the way in", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const list = page.getByRole("list", { name: "Cost of a gigajoule of useful heat by source and hour" });
  for (const id of ["heat_pump_solar", "heat_pump_normal", "heat_pump_peak", "coal_after_fixes"]) {
    const v = flip(id);
    await expect(list).toContainText(formatNumber(v.value, v.unit).number);
    await expect(list).toBeInViewport();
  }
  // UI_SPEC §4.9: every number is a tagged Valued
  expect(await page.locator("main [data-valued] [data-provenance]").count()).toBeGreaterThanOrEqual(6);
  await expect(page.locator('[data-provenance="untagged"]')).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Open the plant" })).toBeInViewport();
  await expect(page.getByRole("link", { name: "Skip the day" })).toHaveCount(0);
});

test("reduced motion: no animation is running anywhere on the page, before or after scrolling", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Heat has a clock." })).toBeVisible();
  const running = () => page.evaluate(() =>
    document.getAnimations()
      .filter((a) => a.playState === "running")
      .map((a) => {
        const t = a.effect?.getComputedTiming();
        return { name: (a as CSSAnimation).animationName ?? (a as CSSTransition).transitionProperty ?? "", ms: Number(t?.activeDuration ?? 0) };
      })
      .filter((a) => a.ms > 0));
  await page.waitForTimeout(500);
  expect(await running()).toEqual([]);
  await page.mouse.wheel(0, 1500);
  await page.waitForTimeout(300);
  expect(await running()).toEqual([]);
  // nothing is mid-transform either: no figure or glyph on the page is scaled, moved or faded part-way
  const moving = await page.evaluate(() =>
    Array.from(document.querySelectorAll<HTMLElement>("#final *"))
      .filter((el) => {
        const cs = getComputedStyle(el);
        return (cs.transform !== "none" && cs.transform !== "matrix(1, 0, 0, 1, 0, 0)" && el.closest("svg") === null) ||
          (el.matches("[data-valued], [data-valued] *") && Number(cs.opacity) < 1);
      })
      .map((el) => `${el.tagName.toLowerCase()}.${el.className}`.slice(0, 80)));
  expect(moving).toEqual([]);
});

test("reduced motion: the CSS rule is the one in force (animation and transition durations are zero)", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Heat has a clock." })).toBeVisible();
  const d = await page.evaluate(() => {
    const el = document.querySelector("#final h1") as HTMLElement;
    el.style.transition = "opacity 300ms";
    const cs = getComputedStyle(el);
    return { transition: cs.transitionDuration };
  });
  expect(d.transition).toBe("0s");
});

test("Skip the day is the only way past the hero without the preference, and it lands on the same final frame", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/");
  await page.getByRole("link", { name: "Skip the day" }).click();
  const list = page.getByRole("list", { name: "Cost of a gigajoule of useful heat by source and hour" });
  await expect(list).toBeInViewport();
  const v = flip("heat_pump_peak");
  await expect(list).toContainText(formatNumber(v.value, v.unit).number);
});
