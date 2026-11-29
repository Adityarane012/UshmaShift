// Phase 4 end to end. Every test runs in the "online" project (engine up) and the "offline" project
// (engine refused), unless it only makes sense with a live engine.
import AxeBuilder from "@axe-core/playwright";
import { API, expect, killApi, openDispatcher, test } from "./fixtures";

test("demo steps 1-4: landing, dispatcher, delay three batches, see what moved", async ({ page, apiDown: offline }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Open the plant" }).click();
  await expect(page).toHaveURL(/\/overview$/);                        // the plant opens on the Overview (D36)
  await page.getByRole("navigation", { name: "Screens" }).getByRole("link", { name: "Dispatcher" }).click();
  await expect(page).toHaveURL(/\/dispatch$/);
  await expect(page.getByTestId("readout")).toBeVisible();
  await expect(page.getByTestId(offline ? "offline-pill" : "live-pill")).toBeVisible();

  await page.keyboard.press("d");
  const dialog = page.getByRole("dialog", { name: "Simulate a delay" });
  await expect(dialog).toBeVisible();
  if (offline) {
    await expect(dialog).toContainText("Three batches start 3 h late");
    await dialog.getByRole("button", { name: "Show the pre-solved delay" }).click();
  } else {
    for (const id of ["B01", "B02", "B03"]) await dialog.locator(`input[data-batch="${id}"]`).check();
    await dialog.getByLabel("Delay in minutes").selectOption("180");
    await dialog.getByTestId("replan").click();
  }
  await expect(page.getByTestId("diff-summary")).toBeVisible();
  await expect(page.getByTestId("changed-count")).toHaveText("48");
  await expect(page.getByTestId("diff-summary")).toContainText("B01, B02, B03");
  await expect(page.getByTestId("readout")).toBeVisible();            // the charts stay up

  await page.getByRole("button", { name: "Back to the original plan" }).click();
  await expect(page.getByTestId("diff-summary")).toHaveCount(0);
});

test("the engine dying mid-session falls back to offline and keeps the charts", async ({ page, apiDown: offline }) => {
  test.skip(offline, "needs a live engine to kill");
  await openDispatcher(page);
  await expect(page.getByTestId("live-pill")).toBeVisible();
  await killApi(page);
  await page.getByRole("button", { name: "Simulate a delay" }).click();
  const dialog = page.getByRole("dialog", { name: "Simulate a delay" });
  await dialog.locator('input[data-batch="B05"]').check();
  await dialog.getByTestId("replan").click();
  await expect(page.getByTestId("offline-pill")).toBeVisible();
  await expect(dialog.getByRole("alert")).toContainText("stopped answering");
  await expect(page.getByTestId("readout")).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Show the pre-solved delay" })).toBeVisible();
});

test("an infeasible day shows the reason and blocks Accept", async ({ page }) => {
  await openDispatcher(page, "contract_too_small");
  await expect(page.getByTestId("infeasible-plan")).toContainText("Contract demand");
  await expect(page.getByTestId("infeasible-card")).toBeVisible();
  const accept = page.getByRole("button", { name: "Accept" });
  await expect(accept).toBeDisabled();
  await expect(page.getByText("Nothing to accept: the engine found no workable plan.")).toBeVisible();
  await expect(page.locator('[data-check="feasible"][data-status="fail"]')).toBeVisible();
  await expect(page.getByRole("button", { name: "Simulate a delay" })).toBeDisabled();
});

test("Accept and Reject are proposals only", async ({ page }) => {
  await openDispatcher(page);
  await page.getByRole("button", { name: "Accept" }).click();
  await expect(page.getByTestId("decision-status")).toContainText("Nothing is sent to equipment");
  await page.getByRole("button", { name: "Reject", exact: true }).click();
  await page.getByLabel("Reason for rejecting").fill("Boiler crew short on Thursday");
  await page.getByRole("button", { name: "Reject plan" }).click();
  await expect(page.getByTestId("decision-status")).toContainText("Rejected: Boiler crew short on Thursday");
  await expect(page.getByRole("button", { name: "Modify" })).toBeDisabled();
});

test("checks come from the engine, with tagged margins", async ({ page }) => {
  await openDispatcher(page);
  for (const id of ["demand_met", "throughput", "hp_temperature", "contract_headroom"]) {
    await expect(page.locator(`[data-check="${id}"][data-status="ok"]`)).toBeVisible();
  }
  await expect(page.locator('[data-check="throughput"] [data-provenance="simulated"]')).toBeVisible();
  await expect(page.locator('[data-provenance="untagged"]')).toHaveCount(0);
});

test("1280x720: the Dispatcher fits without page scroll", async ({ page }) => {
  await openDispatcher(page);
  const { h, vh } = await page.evaluate(() => ({ h: document.documentElement.scrollHeight, vh: window.innerHeight }));
  expect(h).toBeLessThanOrEqual(vh);
});

for (const width of [360, 768, 1920]) {
  test(`${width}px wide: no horizontal scroll`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await openDispatcher(page);
    const { sw, w } = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, w: window.innerWidth }));
    expect(sw).toBeLessThanOrEqual(w);
    await page.goto("/");
    const landing = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, w: window.innerWidth }));
    expect(landing.sw).toBeLessThanOrEqual(landing.w);
  });
}

test("reduced motion turns animation and transitions off", async ({ page }) => {
  await openDispatcher(page);
  const probe = () => page.evaluate(() => {
    const el = document.createElement("div");
    el.className = "fade-in";
    el.style.transition = "opacity 300ms";
    document.body.appendChild(el);
    const cs = getComputedStyle(el);
    const out = { animation: cs.animationDuration, transition: cs.transitionDuration };
    el.remove();
    return out;
  });
  expect((await probe()).animation).not.toBe("0s");
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await probe()).toEqual({ animation: "0s", transition: "0s" });
});

test("the demand chart draws the contract line even when no slot comes near it", async ({ page }) => {
  await openDispatcher(page);
  const chart = page.getByRole("img", { name: "Plant demand stays under the contract demand in every slot." });
  await expect(chart.locator(".recharts-reference-line")).toHaveCount(5);        // 2 tariff edges, contract, floor, cursor
});

test("keyboard: cursor, hour jump, table view, visible focus", async ({ page }) => {
  await openDispatcher(page);
  const time = () => page.getByTestId("readout").locator(".font-mono").first();
  await expect(time()).toHaveText("10:00");
  await page.keyboard.press("ArrowRight");
  await expect(time()).toHaveText("10:15");
  await page.keyboard.press("Shift+ArrowRight");
  await expect(time()).toHaveText("11:15");
  await page.keyboard.press("t");
  await expect(page.getByRole("table", { name: "Plan by 15-minute slot" })).toBeVisible();
  await page.keyboard.press("t");

  const reached = new Set<string>();
  for (let i = 0; i < 80; i++) {                       // the demand column and lines add provenance chips (D47)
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
    reached.add(f.name);
  }
  for (const name of ["Simulate a delay", "Accept", "Reject", "View as table"]) expect([...reached]).toContain(name);
});

test("a double click on Re-plan sends one request", async ({ page, apiDown: offline }) => {
  test.skip(offline, "re-planning needs the live engine");
  await openDispatcher(page);
  let calls = 0;
  page.on("request", (r) => { if (r.url() === `${API}/dispatch/replan` && r.method() === "POST") calls += 1; });
  await page.getByRole("button", { name: "Simulate a delay" }).click();
  const dialog = page.getByRole("dialog", { name: "Simulate a delay" });
  await dialog.locator('input[data-batch="B04"]').check();
  await dialog.getByTestId("replan").dblclick();
  await expect(page.getByTestId("diff-summary")).toBeVisible();
  expect(calls).toBe(1);
});

test("a bad delay shows the engine's reason", async ({ page, apiDown: offline }) => {
  test.skip(offline, "the reason comes from the live engine");
  await openDispatcher(page);
  await page.getByRole("button", { name: "Simulate a delay" }).click();
  const dialog = page.getByRole("dialog", { name: "Simulate a delay" });
  await dialog.locator('input[data-batch="B01"]').check();
  await dialog.getByLabel("Delay in minutes").selectOption("240");      // B01 would run into B06 on H2
  await dialog.getByTestId("replan").click();
  await expect(dialog.getByRole("alert")).toContainText("overlap on machine 'H2'");
  await expect(page.getByTestId("live-pill")).toBeVisible();
});

for (const path of ["/", "/dispatch", "/dispatch?scenario=contract_too_small"]) {
  test(`accessibility: no serious or critical axe violations on ${path}`, async ({ page }) => {
    await page.goto(path);
    if (path.startsWith("/dispatch")) await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    const r = await new AxeBuilder({ page }).analyze();
    const bad = r.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(bad.map((v) => `${v.id}: ${v.nodes.length} × ${v.nodes[0]?.target.join(" ")}`)).toEqual([]);
  });
}
