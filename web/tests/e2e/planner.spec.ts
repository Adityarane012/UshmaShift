// Fuel-Switch Planner (Phase 5). Runs live and offline (engine refused) unless it needs the live engine.
// Expected figures come from the committed scenario files (the engine's own output), formatted the way the screen does.
import { readFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { formatNumber } from "../../lib/format";
import type { PlannerGrid } from "../../lib/types";
import { API, expect, killApi, test } from "./fixtures";

const grid = JSON.parse(readFileSync(path.resolve(__dirname, "..", "..", "..", "data", "scenarios", "planner_grid.json"), "utf8")) as PlannerGrid;
const point = (coal: number, years: number) => grid.points.find((p) => p.coal_rs_per_kg.value === coal && p.payback_target_years.value === years)!;
const breakeven = (coal: number, years: number, w: string) => formatNumber(point(coal, years).breakeven_capex_rs[w]!.value, "₹").number;

async function openPlanner(page: Page) {
  await page.goto("/planner");
  await expect(page.getByTestId("verdict-card")).toBeVisible();
}

/** Move a range input the way a drag does: set the value and send the input event React listens for. */
async function setRange(page: Page, label: string, value: number) {
  await page.getByLabel(label, { exact: true }).evaluate((el, v) => {
    const input = el as HTMLInputElement;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, String(v));
    input.dispatchEvent(new Event("input", { bubbles: true }));
  }, value);
}
const state = (page: Page) => page.getByTestId("verdict-card").getAttribute("data-verdict-state");
const card = (page: Page) => page.getByTestId("verdict-card");

test("defaults: go if the installed price is at most the engine's breakeven", async ({ page, apiDown }) => {
  await openPlanner(page);
  await expect(page.getByTestId(apiDown ? "offline-pill" : "live-pill")).toBeVisible();
  await expect(card(page)).toHaveAttribute("data-verdict-state", "go_if_at_most");
  await expect(page.getByTestId("verdict-size")).toContainText("Yes up to 448");
  await expect(page.getByTestId("verdict-size")).toContainText("beyond that, not yet");
  await expect(page.getByTestId("verdict-headline")).toContainText("Go if the installed price is ≤ ₹14.7 L");
  await expect(page.getByTestId("verdict-headline")).toContainText(`≤ ${breakeven(9, 4, "solar")}`);
  await expect(page.getByTestId("verdict-demand")).toContainText("Demand charge added");
  await expect(page.getByTestId("verdict-beyond")).toContainText("645");
  await expect(page.getByTestId("headroom")).toContainText("Free demand headroom135kVA");   // 134.9, shown whole
  await expect(page.getByTestId("headroom-condition")).toContainText("₹10.5 L");
  await expect(page.getByTestId("headroom-condition")).toContainText("free only if");
  await expect(page.getByTestId("energy-only")).toContainText("₹581");        // the golden reference, labelled
  await expect(card(page)).toContainText("Fuel saved");
  await expect(card(page)).toContainText("Electricity added");
  await expect(card(page)).toContainText("Net");
  await expect(page.getByTestId("verdict-flip")).toContainText("falls below");
  await expect(page.getByTestId("honesty-line")).toContainText(/with \d+ assumptions/);
  await expect(page.getByTestId("honesty-line").getByRole("link", { name: "see the Dispatcher" })).toHaveAttribute("href", "/dispatch");
  await expect(page.locator('[data-provenance="untagged"]')).toHaveCount(0);
});

test("coal at the bottom of the range: not yet, with the flip price shown", async ({ page }) => {
  await openPlanner(page);
  await setRange(page, "Coal price", 7);
  await expect(card(page)).toHaveAttribute("data-verdict-state", "not_yet");
  await expect(page.getByTestId("verdict-headline")).toContainText("Not yet.");
  await expect(page.getByTestId("verdict-headline")).toContainText("no heat-pump price pays back");
  await expect(page.getByTestId("verdict-flip")).toContainText("rises above");
  await expect(page.getByTestId("verdict-flip")).toContainText(formatNumber(grid.flip_coal_rs_per_kg.solar!.value, "₹/kg").number);
});

test("coal at the top of the range: go if, with a bigger breakeven", async ({ page }) => {
  await openPlanner(page);
  await setRange(page, "Coal price", 12);
  await expect(page.getByTestId("verdict-headline")).toContainText(`≤ ${breakeven(12, 4, "solar")}`);
  await expect(card(page)).toHaveAttribute("data-verdict-state", "go_if_at_most");
  expect(point(12, 4).breakeven_capex_rs.solar!.value).toBeGreaterThan(point(9, 4).breakeven_capex_rs.solar!.value);
});

test("the peak window loses money: not yet, the reason, and a negative net in the peak colour", async ({ page }) => {
  await openPlanner(page);
  await page.getByRole("radio", { name: /Peak/ }).click();
  await expect(card(page)).toHaveAttribute("data-verdict-state", "not_yet");
  await expect(page.getByTestId("verdict-why")).toContainText("peak window (17:00–24:00) costs more than the coal it saves");
  await expect(card(page).locator("dd").last().locator("span.text-peak")).toBeVisible();
  await expect(card(page).locator("dd").last()).toContainText("−₹");                                 // a true minus sign
  await expect(page.getByTestId("verdict-flip")).toContainText(formatNumber(grid.flip_coal_rs_per_kg.peak!.value, "₹/kg").number);
});

test("own solar uses the PV figures and shows its assumed price with an ASSUME chip", async ({ page }) => {
  await openPlanner(page);
  await page.getByRole("radio", { name: /Own PV/ }).click();
  await expect(page.getByTestId("verdict-headline")).toContainText(`≤ ${breakeven(9, 4, "pv")}`);
  await expect(page.getByTestId("pv-price").locator('[data-provenance="assumption"]')).toBeVisible();
});

test("the normal window follows the engine's verdict, whichever way it falls", async ({ page }) => {
  await openPlanner(page);
  await page.getByRole("radio", { name: /Normal/ }).click();
  const state = point(9, 4).verdict_state.normal!;
  await expect(card(page)).toHaveAttribute("data-verdict-state", state);
  await expect(page.getByTestId("verdict-headline")).toContainText(state === "not_yet" ? "Not yet." : breakeven(9, 4, "normal"));
});

test("each window option shows the engine's cost per GJ", async ({ page }) => {
  await openPlanner(page);
  for (const [name, text] of [["Solar", "₹651"], ["Normal", "₹796"], ["Peak", "₹941"], ["Own PV", "₹327"]] as const) {
    await expect(page.getByRole("radio", { name: new RegExp(name) })).toContainText(text);
  }
});

test("payback target slider changes the breakeven by the engine's grid values", async ({ page }) => {
  await openPlanner(page);
  await setRange(page, "Payback target", 6);
  await expect(page.getByTestId("verdict-headline")).toContainText(`≤ ${breakeven(9, 6, "solar")}`);
  await setRange(page, "Payback target", 2);
  await expect(page.getByTestId("verdict-headline")).toContainText(`≤ ${breakeven(9, 2, "solar")}`);
});

// ---------------------------------------------------------------- the vendor quote (live engine)
async function typeQuote(page: Page, text: string) {
  await page.getByLabel("Vendor quote, in lakh").fill(text);
}

test("quote: empty shows the breakeven only; inside it is go with a payback; above it shows the gap", async ({ page, apiDown }) => {
  test.skip(apiDown, "payback for a quote is calculated by the live engine");
  await openPlanner(page);
  await expect(page.getByTestId("verdict-payback")).toHaveCount(0);

  await typeQuote(page, "10");
  await expect(card(page)).toHaveAttribute("data-verdict-state", "go");
  await expect(page.getByTestId("verdict-headline")).toContainText("Pays back in");
  await expect(page.getByTestId("verdict-headline")).toContainText("years");

  await typeQuote(page, "14.7");                              // just under the breakeven of about 14.74 lakh
  await expect(card(page)).toHaveAttribute("data-verdict-state", "go");

  await typeQuote(page, "14.8");                              // just over it
  await expect(card(page)).toHaveAttribute("data-verdict-state", "go_if_at_most");
  await expect(page.getByTestId("verdict-gap")).toContainText("above that");

  await typeQuote(page, "");
  await expect(page.getByTestId("verdict-payback")).toHaveCount(0);
  await expect(page.getByTestId("verdict-gap")).toHaveCount(0);
});

test("quote: zero, negative and text are rejected inline and send nothing", async ({ page, apiDown }) => {
  test.skip(apiDown, "needs the live engine to count requests");
  await openPlanner(page);
  let posts = 0;
  page.on("request", (r) => { if (r.url() === `${API}/plan` && r.method() === "POST") posts += 1; });
  await page.waitForTimeout(300);
  const before = posts;
  for (const bad of ["0", "-5", "abc", "1e3"]) {
    await typeQuote(page, bad);
    await expect(page.getByTestId("quote-error")).toBeVisible();
    await expect(page.getByLabel("Vendor quote, in lakh")).toHaveAttribute("aria-invalid", "true");
  }
  await page.waitForTimeout(400);
  expect(posts).toBe(before);
  await typeQuote(page, "10");
  await expect(page.getByTestId("quote-error")).toHaveCount(0);
  await expect(card(page)).toHaveAttribute("data-verdict-state", "go");
});

test("quote: in the peak window it never pays back", async ({ page, apiDown }) => {
  test.skip(apiDown, "payback for a quote is calculated by the live engine");
  await openPlanner(page);
  await page.getByRole("radio", { name: /Peak/ }).click();
  await typeQuote(page, "30");
  await expect(card(page)).toHaveAttribute("data-verdict-state", "not_yet");
  await expect(page.getByTestId("payback-never")).toHaveText("never");
});

// ---------------------------------------------------------------- dragging fast, and the verdict flipping once
test("sliding fast: one request at a time, stale answers dropped, the screen ends on the last value", async ({ page, apiDown }) => {
  test.skip(apiDown, "needs the live engine");
  await openPlanner(page);
  let inFlight = 0;
  let peak = 0;
  let posts = 0;
  await page.route(`${API}/plan`, async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    posts += 1;
    inFlight += 1;
    peak = Math.max(peak, inFlight);
    const response = await route.fetch();
    await new Promise((r) => setTimeout(r, 350));                 // a slow engine
    inFlight -= 1;
    await route.fulfill({ response });
  });
  for (const v of [11.5, 11, 10.5, 10, 9.5, 9, 8.5, 8, 7.5, 7]) await setRange(page, "Coal price", v);
  await expect(page.getByTestId("verdict-headline")).toContainText("Not yet.", { timeout: 10_000 });
  await expect(page.getByTestId("verdict-headline")).toContainText(formatNumber(7, "₹/kg").number);
  expect(peak).toBe(1);
  expect(posts).toBeLessThan(10);                                  // intermediate values were skipped, not all sent
});

test("dragging coal from the top to the bottom changes the verdict card exactly once", async ({ page }) => {
  await openPlanner(page);
  await setRange(page, "Coal price", 12);
  await expect(page.getByTestId("verdict-headline")).toContainText(`≤ ${breakeven(12, 4, "solar")}`);
  await page.evaluate(() => {
    const w = window as unknown as { __cards: string[] };
    w.__cards = [];
    new MutationObserver((records) => {
      for (const r of records) {
        for (const n of Array.from(r.addedNodes)) {
          if (!(n instanceof HTMLElement)) continue;
          const el = n.matches("[data-verdict-state]") ? n : n.querySelector("[data-verdict-state]");
          if (el) w.__cards.push(el.getAttribute("data-verdict-state") ?? "");
        }
      }
    }).observe(document.body, { childList: true, subtree: true });
  });
  for (let v = 12; v >= 7; v -= 0.5) {
    await setRange(page, "Coal price", v);
    await page.waitForTimeout(220);
  }
  await expect(card(page)).toHaveAttribute("data-verdict-state", "not_yet");
  expect(await page.evaluate(() => (window as unknown as { __cards: string[] }).__cards)).toEqual(["not_yet"]);
});

// ---------------------------------------------------------------- typed values, snapping and the engine going away
test("typing a coal price between steps rounds to the nearest step and says so", async ({ page }) => {
  await openPlanner(page);
  const typed = page.getByLabel("Coal price, typed");
  await typed.fill("9.3");
  await typed.press("Enter");
  await expect(typed).toHaveValue("9.5");
  await expect(page.getByText(/the nearest step in/)).toBeVisible();
  await typed.fill("40");
  await typed.press("Enter");
  await expect(typed).toHaveValue("12");
});

test("offline: sliders snap to a precomputed point and the quote box says why it is off", async ({ page, apiDown }) => {
  test.skip(!apiDown, "the engine is up in this project");
  await openPlanner(page);
  await expect(page.getByTestId("verdict-snapped")).toContainText("Nearest precomputed point");
  await expect(page.getByLabel("Vendor quote, in lakh")).toBeDisabled();
  await expect(page.getByText("Needs the live engine")).toBeVisible();
  await page.getByLabel("Coal price, typed").fill("9.3");
  await page.getByLabel("Coal price, typed").press("Enter");
  await expect(page.getByTestId("verdict-snapped")).toContainText("₹9.5");
});

test("the engine dying mid-session switches to offline and keeps the verdict", async ({ page, apiDown }) => {
  test.skip(apiDown, "needs a live engine to kill");
  await openPlanner(page);
  await expect(page.getByTestId("live-pill")).toBeVisible();
  await killApi(page);
  await setRange(page, "Coal price", 12);
  await expect(page.getByTestId("offline-pill")).toBeVisible();
  await expect(page.getByTestId("verdict-snapped")).toBeVisible();
  await expect(page.getByTestId("verdict-headline")).toContainText(`≤ ${breakeven(12, 4, "solar")}`);
  await expect(page.getByLabel("Vendor quote, in lakh")).toBeDisabled();
});

// ---------------------------------------------------------------- the rest of the page
test("the sensitivity chart lists every flip price and has a table view", async ({ page }) => {
  await openPlanner(page);
  const list = page.getByTestId("flip-list");
  for (const w of ["normal", "solar", "peak", "pv"]) {
    await expect(list).toContainText(formatNumber(grid.flip_coal_rs_per_kg[w]!.value, "₹/kg").number);
  }
  await expect(page.getByRole("img", { name: /Breakeven capex rises with the coal price/ })).toBeVisible();
  await page.getByRole("button", { name: "View as table" }).click();
  const table = page.getByRole("table", { name: "Breakeven capex by coal price and run window" });
  await expect(table.locator("tbody tr")).toHaveCount(11);
  await page.getByRole("button", { name: "Show chart" }).click();
});

test("the staged plan and sizing come from the engine", async ({ page }) => {
  await openPlanner(page);
  const staged = page.locator("[data-stage]");
  await expect(staged).toHaveCount(4);
  for (const [id, text] of [["base", "120.0"], ["s1", "102.3"], ["s12", "92.1"], ["s3", "63.4"]] as const) {
    await expect(page.locator(`[data-stage="${id}"]`)).toContainText(text);                         // SPEC §9
  }
  const sizing = page.getByRole("region", { name: "Sizing" });
  await expect(sizing).toContainText("73.9");                                                       // golden tank 73.9 m³ …
  await expect(sizing).toContainText("645");                                                        // … and 645 kW_th
});

test("sizing follows the run window live; offline it says when it needs the engine", async ({ page, apiDown }) => {
  await openPlanner(page);
  const sizing = page.getByRole("region", { name: "Sizing" });
  await page.getByRole("radio", { name: /Peak/ }).click();
  if (apiDown) {
    await expect(page.getByTestId("sizing-needs-engine")).toBeVisible();
    await expect(sizing).not.toContainText("645");
    await page.getByRole("radio", { name: /Own PV/ }).click();               // own solar keeps the plant's own sizing
    await expect(page.getByTestId("sizing-needs-engine")).toHaveCount(0);
    await expect(sizing).toContainText("645");
    await page.getByRole("radio", { name: /Solar/ }).click();
    await expect(sizing).toContainText("73.9");
  } else {
    await expect(card(page)).toHaveAttribute("data-verdict-state", "not_yet");
    await expect(sizing).toContainText("737");                               // resized to the shorter peak window
    await expect(sizing).not.toContainText("645");
    await expect(page.getByTestId("sizing-needs-engine")).toHaveCount(0);
  }
});

test("radio group: arrow keys move the window and only the selected option is a tab stop", async ({ page }) => {
  await openPlanner(page);
  const solar = page.getByRole("radio", { name: /Solar/ });
  await solar.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: /Normal/ })).toHaveAttribute("aria-checked", "true");
  await expect(page.getByRole("radio", { name: /Solar/ })).toHaveAttribute("tabindex", "-1");
  await page.keyboard.press("ArrowLeft");
  await expect(page.getByRole("radio", { name: /Solar/ })).toHaveAttribute("aria-checked", "true");
});

for (const width of [360, 768, 1920]) {
  test(`${width}px wide: no horizontal scroll on the Planner`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await openPlanner(page);
    const m = await page.evaluate(() => {
      const inner = document.querySelector("main > div") as HTMLElement | null;
      return { doc: document.documentElement.scrollWidth, win: window.innerWidth, inner: inner?.scrollWidth ?? 0, innerClient: inner?.clientWidth ?? 0 };
    });
    expect(m.doc).toBeLessThanOrEqual(m.win);
    expect(m.inner).toBeLessThanOrEqual(m.innerClient);
  });
}

test("touch targets: every control is at least 44 px tall", async ({ page }) => {
  await openPlanner(page);
  const small = await page.evaluate(() => {
    const controls = Array.from(document.querySelectorAll<HTMLElement>("main button, main input, main a[href]"));
    return controls
      .filter((el) => el.offsetParent !== null && !el.closest("[aria-hidden=true]"))
      .map((el) => ({ name: (el.getAttribute("aria-label") || el.textContent || el.tagName).trim().slice(0, 30), h: el.getBoundingClientRect().height }))
      .filter((c) => c.h < 43.5 && !/^EST|^SIM|^ASSUME|^BENCH|^$/.test(c.name));
  });
  // inline text links inside sentences are exempt (WCAG 2.5.8); controls are not
  expect(small.filter((c) => !/Dispatcher|assumptions/.test(c.name))).toEqual([]);
});

test("keyboard-only walk reaches every control with a visible focus ring", async ({ page }) => {
  await openPlanner(page);
  const seen = new Set<string>();
  for (let i = 0; i < 70; i++) {                       // the headroom card's provenance chips are tab stops too (D47)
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
  const expectNames = ["Coal price, typed", "Solar", "Payback target, typed", "View as table", "Planner"];
  for (const name of expectNames) expect([...seen].some((n) => n.includes(name)), `reached "${name}"`).toBe(true);
});

test("reduced motion: the card is in place at once", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/planner");
  await expect(card(page)).toBeVisible();
  const o = await card(page).evaluate((el) => getComputedStyle(el).opacity);
  expect(o).toBe("1");
});

for (const setup of ["default", "not yet"] as const) {
  test(`accessibility: no serious or critical axe violations on the Planner (${setup})`, async ({ page }) => {
    await openPlanner(page);
    if (setup === "not yet") {
      await page.getByRole("radio", { name: /Peak/ }).click();
      await expect(card(page)).toHaveAttribute("data-verdict-state", "not_yet");
    }
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(900);
    const r = await new AxeBuilder({ page }).analyze();
    const bad = r.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(bad.map((v) => `${v.id}: ${v.nodes.length} × ${v.nodes[0]?.target.join(" ")}`)).toEqual([]);
  });
}
