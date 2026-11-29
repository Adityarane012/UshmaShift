// Dispatcher: tariff ribbon, provenance on every displayed number, and the constraint list.
// Runs in the "online" and the "offline" project. Expected figures come from docs/UI_SPEC.md §3.2 (ribbon prices,
// window hours) and from the committed scenario file (the tariff's `verified` flag), never from the screen.
import { readFileSync } from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import type { ScenarioPayload } from "../../lib/types";
import { expect, openDispatcher, test } from "./fixtures";

const reference = JSON.parse(
  readFileSync(path.resolve(__dirname, "..", "..", "..", "data", "scenarios", "reference_day.json"), "utf8"),
) as ScenarioPayload;

// ---------------------------------------------------------------- the tariff ribbon (UI_SPEC §3.2)
const RIBBON = '[aria-label="Tariff windows over the day"]';

test("the tariff ribbon sits above the charts with the three windows and their prices", async ({ page }) => {
  await openDispatcher(page);
  const ribbon = page.locator(RIBBON);
  await expect(ribbon).toBeVisible();
  // UI_SPEC §3.2 with wheeling (D47): NORMAL ₹9.74 · SOLAR ₹7.96 · PEAK ₹11.51 per kWh
  for (const [name, price] of [["normal", "₹9.74"], ["solar", "₹7.96"], ["peak", "₹11.51"]] as const) {
    const w = ribbon.locator(`[data-window="${name}"]`);
    await expect(w).toHaveCount(1);
    await expect(w).toContainText(name, { ignoreCase: true });
    await expect(w).toContainText(price);
  }

  // one ribbon, above the supply stack, the tank chart and the kVA chart, inside their horizontal extent
  const rb = (await ribbon.boundingBox())!;
  const names = [/Heat supply/, /tank fills/, /Plant demand stays under the contract/];
  expect(await page.locator(RIBBON).count()).toBe(1);
  for (const n of names) {
    const c = (await page.getByRole("img", { name: n }).boundingBox())!;
    expect(rb.y + rb.height, `ribbon bottom above ${n}`).toBeLessThanOrEqual(c.y + 1);
    expect(rb.x).toBeGreaterThanOrEqual(c.x - 1);
    expect(rb.x + rb.width).toBeLessThanOrEqual(c.x + c.width + 1);
  }
});

test("the ribbon windows are drawn to scale over 00-24: normal to 09:00, solar 09:00-17:00, peak 17:00-24:00", async ({ page }) => {
  await openDispatcher(page);
  const ribbon = (await page.locator(`${RIBBON} > div`).first().boundingBox())!;
  const share = async (name: string) => (await page.locator(`${RIBBON} [data-window="${name}"]`).boundingBox())!.width / ribbon.width;
  expect(Math.abs((await share("normal")) - 9 / 24)).toBeLessThan(0.01);
  expect(Math.abs((await share("solar")) - 8 / 24)).toBeLessThan(0.01);
  expect(Math.abs((await share("peak")) - 7 / 24)).toBeLessThan(0.01);
});

test("an unverified tariff is flagged on the ribbon and in the top bar (UI_SPEC §3.2, §4)", async ({ page }) => {
  await openDispatcher(page);
  if (reference.tariff.verified) {
    await expect(page.locator(RIBBON)).not.toContainText(/unverified/i);
    return;
  }
  await expect(page.locator(RIBBON)).toContainText(/tariff unverified/i);
  await expect(page.locator("header")).toContainText(/unverified/i);
});

// ---------------------------------------------------------------- every displayed number carries a provenance chip
/** The ONE number exempted from showing a provenance chip (D44, decided 24 Nov): the slot tally in the diff strip
 *  ("... -> 48 slots changed"). It counts slots, how many 15-minute cells moved; it is not a physical quantity (no unit, no
 *  engine estimate behind it). Nothing else may be added here: every other number, including the slot counts inside the
 *  engine's constraint sentences, must be a Valued with its chip. */
const DIFF_STRIP_SLOT_TALLY = {
  reason: "the diff strip's tally of changed slots: a count of 15-minute cells, not a physical quantity (D44)",
  selector: '[data-testid="changed-count"]',
  text: "^\\d+$",
};

/** A numeric text node is fine when it sits in a Valued that contains a known provenance chip, or when it is one of the
 *  structural numbers below. Each allowance says why it is not a quantity the engine computed. */
const ALLOW: { reason: string; selector?: string; text?: string }[] = [
  { reason: "chart axis tick labels: scale marks, not data; every chart has an aria-label takeaway and a table view of tagged cells", selector: ".recharts-cartesian-axis-tick-value" },
  { reason: "aria-hidden nodes are not displayed (recharts' off-screen text-measuring span)", selector: "[aria-hidden='true']" },
  { reason: "times of day (HH:MM) label a slot or a batch start; they are not measurements", text: "^\\d{1,2}:\\d{2}$" },
  { reason: "the tariff id in the top bar (msedcl_ht1) is an identifier", selector: "header", text: "^[a-z][a-z0-9]*_[a-z0-9_]+$" },
  { reason: "batch and machine ids in the delay list (B01, H2, J6) are identifiers", selector: "[role=dialog] label", text: "^[A-Z]{1,2}\\d{1,2}$" },
  { reason: "the delay choices (0 h 15 min .. 6 h 0 min) are the user's inputs, not results", selector: "select option", text: "^\\d+ h \\d+ min$" },
  { reason: "the strip echoes the user's own input: which batches, delayed by how long", selector: "[data-testid=diff-summary]", text: "^B\\d+.* by \\d+ h \\d+ min$" },
  { reason: "the table's caption names its resolution (15-minute slot); it is a label", selector: "caption", text: "^Plan by \\d+-minute slot$" },
  { reason: "offline only: the one pre-solved disruption is described in words (three batches, 3 h); it states the input, not a result", selector: "[role=dialog] p", text: "Three batches start 3 h late" },
  { reason: "the what-if scenario's own title in the top bar (it names the input that was changed)", selector: "header", text: "^What-if: contract demand of \\d+ kVA$" },
  DIFF_STRIP_SLOT_TALLY,
];

interface WalkResult { offenders: string[]; chipped: number; allowed: number; untagged: number; allowedBy: Record<string, number> }

async function walkNumbers(page: Page): Promise<WalkResult> {
  return page.evaluate((allow) => {
    const known = new Set(["measured", "simulated", "estimated", "benchmark", "assumption"]);
    const offenders: string[] = [];
    const allowedBy: Record<string, number> = {};
    let chipped = 0;
    let allowed = 0;
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n: Node | null;
    while ((n = w.nextNode())) {
      const text = (n.textContent ?? "").trim();
      const el = n.parentElement;
      if (!el || !/\d/.test(text)) continue;
      if (["SCRIPT", "STYLE", "NOSCRIPT"].includes(el.tagName)) continue;
      const valued = el.closest("[data-valued]");
      const chip = valued?.querySelector("[data-provenance]") ?? null;
      if (valued && chip && known.has(chip.getAttribute("data-provenance") ?? "")) { chipped += 1; continue; }
      const hit = allow.find((a) => (!a.selector || el.closest(a.selector)) && (!a.text || new RegExp(a.text).test(text)));
      if (hit) { allowed += 1; allowedBy[hit.reason] = (allowedBy[hit.reason] ?? 0) + 1; continue; }
      offenders.push(`"${text.slice(0, 60)}" in <${el.tagName.toLowerCase()}> ${el.closest("[aria-label],[data-testid]")?.getAttribute("aria-label") ?? el.closest("[data-testid]")?.getAttribute("data-testid") ?? ""}`);
    }
    return { offenders, chipped, allowed, untagged: document.querySelectorAll('[data-provenance="untagged"]').length, allowedBy };
  }, ALLOW);
}

// `listOpen`: the delay list holds ~90 identifiers, times and delay choices by design, so the "allow-list is the minority" guard
// is applied only to the states without it.
async function expectEveryNumberTagged(page: Page, label: string, listOpen = false) {
  await page.waitForTimeout(1200);                       // let count-ups and entrance animations finish
  const r = await walkNumbers(page);
  expect(r.offenders, `numbers with no provenance chip (${label})`).toEqual([]);
  expect(r.untagged, `UNTAGGED chips (${label})`).toBe(0);
  // the walk must be seeing real tagged numbers, and the allow-list must stay the minority
  expect(r.chipped, `tagged numbers seen (${label})`).toBeGreaterThanOrEqual(10);
  if (!listOpen) expect(r.allowed, `allow-listed numbers (${label})`).toBeLessThan(r.chipped);
}

test("every number on the Dispatcher has a provenance chip (charts view)", async ({ page }) => {
  await openDispatcher(page);
  await expectEveryNumberTagged(page, "charts");
  // the Decision column, the readout and the baseline table each hold tagged numbers of their own
  for (const scope of ['aside[aria-label="Decision"]', '[data-testid="readout"]']) {
    expect(await page.locator(`${scope} [data-valued] [data-provenance]`).count(), scope).toBeGreaterThan(0);
  }
  expect(await page.locator("table [data-valued] [data-provenance]").count()).toBeGreaterThan(0);
});

test("every number on the Dispatcher has a provenance chip (table view)", async ({ page }) => {
  await openDispatcher(page);
  await page.getByRole("button", { name: "View as table" }).click();
  await expect(page.getByRole("table", { name: "Plan by 15-minute slot" })).toBeVisible();
  await expectEveryNumberTagged(page, "table view");
  expect(await page.getByRole("table", { name: "Plan by 15-minute slot" }).locator("[data-provenance]").count()).toBeGreaterThan(96);
});

test("every number on the Dispatcher has a provenance chip (delay list open)", async ({ page }) => {
  await openDispatcher(page);
  await page.keyboard.press("d");
  await expect(page.getByRole("dialog", { name: "Simulate a delay" })).toBeVisible();
  await expectEveryNumberTagged(page, "delay list", true);
});

test("every number on the Dispatcher has a provenance chip (after a re-plan, diff strip showing)", async ({ page, apiDown: offline }) => {
  await openDispatcher(page);
  await page.keyboard.press("d");
  const dialog = page.getByRole("dialog", { name: "Simulate a delay" });
  await expect(dialog).toBeVisible();
  if (offline) {
    await dialog.getByRole("button", { name: "Show the pre-solved delay" }).click();
  } else {
    for (const id of ["B01", "B02", "B03"]) await dialog.locator(`input[data-batch="${id}"]`).check();
    await dialog.getByLabel("Delay in minutes").selectOption("180");
    await dialog.getByTestId("replan").click();
  }
  await expect(page.getByTestId("diff-summary")).toBeVisible();
  await page.keyboard.press("Escape");
  await expectEveryNumberTagged(page, "after re-plan");
});

test("an infeasible day has no untagged number either", async ({ page }) => {
  await openDispatcher(page, "contract_too_small");
  await page.waitForTimeout(1000);
  const r = await walkNumbers(page);
  expect(r.offenders).toEqual([]);
  expect(r.untagged).toBe(0);
});

// ---------------------------------------------------------------- the constraint list (UI_SPEC §3.7, §4.2)
const HARD_CHECKS = ["demand_met", "throughput", "hp_temperature", "contract_headroom"];

async function expectChecksPass(page: Page, label: string) {
  const list = page.getByRole("list", { name: "Constraints checked" });
  await expect(list).toBeVisible();
  for (const id of HARD_CHECKS) await expect(list.locator(`[data-check="${id}"][data-status="ok"]`), `${id} (${label})`).toHaveCount(1);
  await expect(list.locator('[data-status="fail"]'), `no failing check (${label})`).toHaveCount(0);
  // never colour alone: every row has its icon, ✓ for a pass and ! for a warning (§3.7)
  for (const row of await list.locator("[data-check]").all()) {
    const status = await row.getAttribute("data-status");
    expect(["ok", "warning"], `status of ${await row.getAttribute("data-check")}`).toContain(status);
    await expect(row.locator("span").first()).toHaveText(status === "ok" ? "✓" : "!");
  }
  // a pass states a measured margin as a tagged number; the hard-limit check shows 90 °C (SPEC §8, invariant 4)
  await expect(list.locator('[data-check="hp_temperature"]')).toContainText("90");
  await expect(list.locator('[data-check="hp_temperature"] [data-provenance]')).toHaveCount(1);
}

test("the constraint list shows every hard check passing and nothing failing", async ({ page }) => {
  await openDispatcher(page);
  await expectChecksPass(page, "reference day");
});

test("after a delay re-plan every hard check still passes (throughput, recipes and the 90 °C limit hold)", async ({ page, apiDown: offline }) => {
  await openDispatcher(page);
  await page.getByRole("button", { name: "Simulate a delay" }).click();
  const dialog = page.getByRole("dialog", { name: "Simulate a delay" });
  if (offline) {
    await dialog.getByRole("button", { name: "Show the pre-solved delay" }).click();
  } else {
    for (const id of ["B01", "B02", "B03"]) await dialog.locator(`input[data-batch="${id}"]`).check();
    await dialog.getByLabel("Delay in minutes").selectOption("180");
    await dialog.getByTestId("replan").click();
  }
  await expect(page.getByTestId("diff-summary")).toBeVisible();
  expect(Number(await page.getByTestId("changed-count").innerText())).toBeGreaterThan(0);
  await expectChecksPass(page, "after re-plan");
});
