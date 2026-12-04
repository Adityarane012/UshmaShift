// Owner Overview (Phase 5). Runs live and offline (engine refused); every figure is the engine's.
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "./fixtures";

test("the Overview shows the SEC steps, four tiles, five prices and ranked actions", async ({ page, apiDown }) => {
  await page.goto("/overview");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByTestId(apiDown ? "offline-pill" : "live-pill")).toBeVisible();

  const sec = page.getByRole("region", { name: "Energy per kilogram of fabric" });
  // today and Stages 1-2 are SPEC §9; the third step is the heat pump the Planner recommends, the full design beside it (D47)
  for (const v of ["15.54", "12.05", "10.03"]) await expect(sec).toContainText(v);
  await expect(page.getByTestId("sec-full-size")).toContainText("9.15");

  await expect(page.locator("[data-kpi]")).toHaveCount(4);
  await expect(page.locator('[data-kpi="fuel_cost_per_year"]')).toContainText("₹1.89 Cr");
  await expect(page.locator('[data-kpi="coal_per_day"]')).toContainText("6.37");
  await expect(page.locator('[data-kpi="plan_cost_per_day"]')).toContainText("run on demand");
  await expect(page.locator('[data-kpi="plan_cost_per_day"]')).toContainText("demand charge included");

  const bars = page.locator("[data-bar]");
  await expect(bars).toHaveCount(5);
  const expected: Record<string, string> = {
    coal_today: "₹865", coal_after_fixes: "₹737", heat_pump_solar: "₹651", heat_pump_normal: "₹796", heat_pump_peak: "₹941",
  };
  for (const [id, text] of Object.entries(expected)) await expect(page.locator(`[data-bar="${id}"]`)).toContainText(text);
  await expect(page.getByTestId("coal-reference-line")).toBeAttached();

  const order = await page.locator("[data-action]").evaluateAll((els) => els.map((e) => e.getAttribute("data-action")));
  expect(order).toEqual(["boiler_fixes", "effluent_recovery", "heat_pump_and_tank"]);     // by net ₹ per year
  await expect(page.locator('[data-action="heat_pump_and_tank"]')).toContainText("yes up to 448");
  await expect(page.locator('[data-action="heat_pump_and_tank"]')).toContainText("beyond that not yet");
  await expect(page.locator('[data-action="heat_pump_and_tank"]')).toContainText("go if the installed price is at most ₹14.7 L");
  await expect(page.locator('[data-action="boiler_fixes"]').getByRole("link")).toHaveAttribute("href", "/health");
  await expect(page.locator('[data-provenance="untagged"]')).toHaveCount(0);
});

test("the heat pump action leads to the Planner", async ({ page }) => {
  await page.goto("/overview");
  await page.getByRole("link", { name: "Open the planner" }).click();
  await expect(page).toHaveURL(/\/planner$/);
  await expect(page.getByTestId("verdict-card")).toBeVisible();
});

test("with no plan the plan tile and the heat clock say so", async ({ page }) => {
  await page.goto("/overview?scenario=contract_too_small");
  await expect(page.getByTestId("no-plan")).toContainText("No plan yet");
  await expect(page.getByTestId("no-plan").getByRole("link")).toHaveAttribute("href", "/dispatch");
  await expect(page.getByTestId("heat-clock-empty")).toBeVisible();
  await expect(page.locator('[data-action="heat_pump_and_tank"]')).toContainText("contract demand leaves no room");
  await expect(page.getByTestId("sec-third-step")).toContainText("no heat pump is recommended");
  await expect(page.locator("[data-kpi]")).toHaveCount(4);
  await expect(page.locator('[data-kpi="plan_cost_per_day"]')).not.toContainText("₹");   // no plan, so no plan cost
});

test("the heat clock moves with the arrow keys", async ({ page }) => {
  await page.goto("/overview");
  const ring = page.getByRole("img", { name: /Heat clock/ });
  const time = page.getByTestId("heat-clock-readout").locator(".font-mono").first();
  await expect(time).toHaveText("09:00");
  await ring.focus();
  await page.keyboard.press("ArrowRight");
  await expect(time).toHaveText("09:15");
  await page.keyboard.press("Shift+ArrowLeft");
  await expect(time).toHaveText("08:15");
  expect(await page.locator("svg [data-slot]").count()).toBe(96);
});

for (const width of [360, 768, 1920]) {
  test(`${width}px wide: no horizontal scroll on the Overview`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/overview");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const m = await page.evaluate(() => ({ doc: document.documentElement.scrollWidth, win: window.innerWidth,
      main: (document.querySelector("main > div") as HTMLElement | null)?.scrollWidth ?? 0, mainClient: (document.querySelector("main > div") as HTMLElement | null)?.clientWidth ?? 0 }));
    expect(m.doc).toBeLessThanOrEqual(m.win);
    expect(m.main).toBeLessThanOrEqual(m.mainClient);
  });
}

test("reduced motion: numbers are final at once and nothing animates in", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/overview");
  await expect(page.locator('[data-kpi="coal_per_day"]')).toBeVisible();                            // loading is not timed
  await expect(page.locator('[data-kpi="coal_per_day"]')).toContainText("6.37", { timeout: 400 });   // no count-up
  const t = await page.locator('[data-bar="heat_pump_peak"] div div').first().evaluate((el) => getComputedStyle(el).transform);
  expect(t === "none" || t === "matrix(1, 0, 0, 1, 0, 0)").toBe(true);
});

test("keyboard-only walk reaches every control with a visible focus ring", async ({ page }) => {
  await page.goto("/overview");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const seen = new Set<string>();
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press("Tab");
    const f = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return null;
      const cs = getComputedStyle(el);
      return { name: (el.getAttribute("aria-label") || el.textContent || "").trim().slice(0, 40), outline: cs.outlineStyle, width: cs.outlineWidth };
    });
    if (!f) continue;
    expect(f.outline, `focus ring on "${f.name}"`).not.toBe("none");
    expect(f.width).not.toBe("0px");
    seen.add(f.name);
  }
  for (const name of ["Overview", "Dispatcher", "Planner", "Open the planner"]) {
    expect([...seen].some((n) => n.includes(name)), `reached ${name}`).toBe(true);
  }
  expect([...seen].some((n) => n.startsWith("Heat clock"))).toBe(true);
});

for (const path of ["/overview", "/overview?scenario=contract_too_small"]) {
  test(`accessibility: no serious or critical axe violations on ${path}`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(900);                                                    // let entrance animations finish
    const r = await new AxeBuilder({ page }).analyze();
    const bad = r.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(bad.map((v) => `${v.id}: ${v.nodes.length} × ${v.nodes[0]?.target.join(" ")}`)).toEqual([]);
  });
}
