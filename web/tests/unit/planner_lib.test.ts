import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { nearestGridPoint, pointsForPayback } from "@/lib/grid";
import { latestOnly } from "@/lib/latest-only";
import { COAL_LIMITS, PAYBACK_LIMITS, QUOTE_LIMITS } from "@/lib/limits";
import { formatNumber } from "@/lib/format";
import { entered, viewFromDecision, viewFromGrid } from "@/lib/plan-view";
import { parseQuoteLakh, RUPEES_PER_LAKH } from "@/lib/quote";
import type { PlannerGrid } from "@/lib/types";

const ROOT = path.resolve(__dirname, "..", "..", "..");
const grid = JSON.parse(readFileSync(path.join(ROOT, "data", "scenarios", "planner_grid.json"), "utf8")) as PlannerGrid;

/** Pull `name: {min: a, max: b, step: c}` out of one section of config/scenarios.yaml. */
function limits(section: string, name: string): { min: number; max: number; step?: number } {
  const yaml = readFileSync(path.join(ROOT, "config", "scenarios.yaml"), "utf8");
  const start = yaml.indexOf(`${section}:`);
  const body = yaml.slice(start).split(/\n\S/)[0] ?? "";
  const m = body.match(new RegExp(`${name}:\\s*\\{min:\\s*([\\d.]+),\\s*max:\\s*([\\d.]+)(?:,\\s*step:\\s*([\\d.]+))?\\}`));
  if (!m) throw new Error(`no ${name} in ${section}`);
  return { min: Number(m[1]), max: Number(m[2]), ...(m[3] ? { step: Number(m[3]) } : {}) };
}

describe("planner limits mirror config/scenarios.yaml", () => {
  it("slider steps are the precomputed grid's steps", () => {
    expect(limits("planner_grid", "coal_rs_per_kg")).toEqual(COAL_LIMITS);
    expect(limits("planner_grid", "payback_target_years")).toEqual(PAYBACK_LIMITS);
  });
  it("request limits match the ranges the sliders and quote box offer", () => {
    expect(limits("request_limits", "coal_rs_per_kg")).toEqual({ min: COAL_LIMITS.min, max: COAL_LIMITS.max });
    expect(limits("request_limits", "payback_target_years")).toEqual({ min: PAYBACK_LIMITS.min, max: PAYBACK_LIMITS.max });
    expect(limits("request_limits", "quote_rs")).toEqual(QUOTE_LIMITS);
  });
  it("the grid file has exactly the points the sliders can reach", () => {
    const coals = new Set(grid.points.map((p) => p.coal_rs_per_kg.value));
    const years = new Set(grid.points.map((p) => p.payback_target_years.value));
    expect(coals.size).toBe(Math.round((COAL_LIMITS.max - COAL_LIMITS.min) / COAL_LIMITS.step) + 1);
    expect(years.size).toBe(Math.round((PAYBACK_LIMITS.max - PAYBACK_LIMITS.min) / PAYBACK_LIMITS.step) + 1);
    expect(grid.points.length).toBe(coals.size * years.size);
  });
});

describe("years and rupees in the planner", () => {
  it("years print with one decimal", () => {
    expect(formatNumber(3.13562828, "years")).toEqual({ number: "3.1", unit: "years" });
    expect(formatNumber(4, "years")).toEqual({ number: "4.0", unit: "years" });
  });
  it("lakh and crore boundaries", () => {
    expect(formatNumber(3826984.24, "₹").number).toBe("₹38.3 L");
    expect(formatNumber(99999, "₹").number).toBe("₹99,999");
    expect(formatNumber(-280917.154, "₹").number).toBe("−₹2.8 L");
    expect(formatNumber(10051540.4, "₹").number).toBe("₹1.01 Cr");
  });
});

describe("quote input", () => {
  it.each([
    ["", { kind: "empty" }],
    ["   ", { kind: "empty" }],
    ["30", { kind: "ok", rupees: 30 * RUPEES_PER_LAKH }],
    ["38.3", { kind: "ok", rupees: 3_830_000 }],
    ["1,25", { kind: "ok", rupees: 12_500_000 }],
    [".5", { kind: "ok", rupees: 50_000 }],
    ["0", { kind: "invalid", reason: "not_positive" }],
    ["-5", { kind: "invalid", reason: "not_positive" }],
    ["0.000001", { kind: "invalid", reason: "not_positive" }],
    ["abc", { kind: "invalid", reason: "not_a_number" }],
    ["12 lakh", { kind: "invalid", reason: "not_a_number" }],
    ["1e3", { kind: "invalid", reason: "not_a_number" }],
    ["Infinity", { kind: "invalid", reason: "not_a_number" }],
    ["99999999", { kind: "invalid", reason: "too_large" }],
  ])("%j → %j", (text, expected) => {
    expect(parseQuoteLakh(text)).toEqual(expected);
  });

  it("converts lakh to rupees without drift (38.3 lakh is exactly ₹38,30,000)", () => {
    const r = parseQuoteLakh("38.3");
    expect(r.kind === "ok" && Number.isInteger(r.rupees)).toBe(true);
  });
});

describe("grid lookup", () => {
  it("returns the exact point for slider values on the grid", () => {
    const p = nearestGridPoint(grid, 9, 4)!;
    expect([p.coal_rs_per_kg.value, p.payback_target_years.value]).toEqual([9, 4]);
  });
  it("snaps typed values to the nearest point, cheaper coal on a tie", () => {
    expect(nearestGridPoint(grid, 9.2, 4)!.coal_rs_per_kg.value).toBe(9);
    expect(nearestGridPoint(grid, 9.3, 4)!.coal_rs_per_kg.value).toBe(9.5);
    expect(nearestGridPoint(grid, 9.25, 4)!.coal_rs_per_kg.value).toBe(9);
    expect(nearestGridPoint(grid, 100, 100)).toMatchObject({ coal_rs_per_kg: { value: COAL_LIMITS.max }, payback_target_years: { value: PAYBACK_LIMITS.max } });
    expect(nearestGridPoint({ ...grid, points: [] }, 9, 4)).toBeNull();
  });
  it("one payback target gives the chart's coal axis in order", () => {
    const pts = pointsForPayback(grid, 4);
    expect(pts.map((p) => p.coal_rs_per_kg.value)).toEqual([...pts.map((p) => p.coal_rs_per_kg.value)].sort((a, b) => a - b));
    expect(pts.length).toBe(11);
  });
  it("the offline view is the grid point's own engine values", () => {
    const pt = nearestGridPoint(grid, 9, 4)!;
    const v = viewFromGrid(grid, pt, "solar")!;
    expect(v.state).toBe("go_if_at_most");
    expect(v.breakeven).toBe(pt.breakeven_capex_rs.solar);
    expect(v.net).toBe(pt.s3_net_rs_per_year.solar);
    // size, and so fuel saved, depends on the run window (D47)
    expect(v.fuelGj).toBe(pt.fuel_saved_gj_per_day.solar);
    expect(v.hp).toBe(pt.hp_kw_th.solar);
    expect(v.demandRs).toBe(pt.demand_charge_rs_per_year.solar);
    expect(v.sizeLimit).toBe("demand_charge");
    expect(v.plannedHp).toBe(grid.planned_hp_kw_th.solar);
    expect(v.fullSizeCoal).toBe(grid.full_size_coal_rs_per_kg.solar);
    expect(v.flip).toBe(grid.flip_coal_rs_per_kg.solar);
    expect(v.quote).toBeNull();
    expect(v.snapped).toBe(true);
    expect(viewFromGrid(grid, pt, "midnight")).toBeNull();
  });
  it("cheap coal is not yet in the solar window, dear coal is not in the peak window", () => {
    expect(viewFromGrid(grid, nearestGridPoint(grid, 7, 4)!, "solar")!.state).toBe("not_yet");
    expect(viewFromGrid(grid, nearestGridPoint(grid, 7, 4)!, "solar")!.sizeLimit).toBeNull();    // nothing to size down
    expect(viewFromGrid(grid, nearestGridPoint(grid, 12, 4)!, "solar")!.sizeLimit).toBeNull();   // the whole design pays
    expect(viewFromGrid(grid, nearestGridPoint(grid, 9, 4)!, "peak")!.state).toBe("not_yet");
    expect(viewFromGrid(grid, nearestGridPoint(grid, 12, 4)!, "peak")!.state).toBe("go_if_at_most");
  });
});

describe("live view", () => {
  it("passes the engine's decision through untouched", () => {
    const V = (value: number, unit: string) => entered(value, unit);
    const d = {
      run_window: "solar", net_rs_per_year: V(1, "₹/yr"), breakeven_capex_rs: V(2, "₹"), quote_rs: V(3, "₹"),
      payback_years: V(4, "years"), payback_note: null, fuel_saved_gj_per_day: V(5, "GJ/day"),
      fuel_saved_rs_per_year: V(6, "₹/yr"), electricity_added_kwh_per_day: V(7, "kWh/day"),
      electricity_cost_rs_per_year: V(8, "₹/yr"), flip_coal_rs_per_kg: V(9, "₹/kg"), flip_direction: "below" as const,
      demand_charge_rs_per_year: V(10, "₹/yr"), hp_kw_th: V(11, "kW_th"), planned_hp_kw_th: V(12, "kW_th"),
      planned_net_rs_per_year: V(13, "₹/yr"), planned_demand_charge_rs_per_year: V(14, "₹/yr"),
      size_limit: "demand_charge" as const, full_size_coal_rs_per_kg: V(15, "₹/kg"),
      verdict: { state: "go" as const, gap_rs: null, reasons: [] },
    };
    const coal = V(9, "₹/kg");
    const target = V(4, "years");
    const v = viewFromDecision(d, coal, target);
    expect(v).toMatchObject({ state: "go", breakeven: d.breakeven_capex_rs, payback: d.payback_years, flip: d.flip_coal_rs_per_kg, coal, target, snapped: false });
  });
});

describe("latestOnly: one request at a time, newest wins", () => {
  function deferred<T>() {
    let resolve!: (v: T) => void;
    let reject!: (e: unknown) => void;
    const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
    return { promise, resolve, reject };
  }
  const tick = () => new Promise((r) => setTimeout(r, 0));

  it("drops a stale response and never has two requests in flight", async () => {
    const calls: { arg: number; d: ReturnType<typeof deferred<string>> }[] = [];
    let inFlight = 0;
    let peak = 0;
    const results: string[] = [];
    const q = latestOnly<number, string>(
      (arg) => { inFlight++; peak = Math.max(peak, inFlight); const d = deferred<string>(); calls.push({ arg, d }); return d.promise.finally(() => { inFlight--; }); },
      (r) => results.push(r),
      () => results.push("error"),
    );
    q.schedule(1);
    q.schedule(2);
    q.schedule(3); // 2 and 3 arrive while 1 is running
    expect(calls.map((c) => c.arg)).toEqual([1]);
    calls[0]!.d.resolve("one");
    await tick();
    expect(results).toEqual([]);                      // "one" is stale: dropped
    expect(calls.map((c) => c.arg)).toEqual([1, 3]);   // 2 was skipped, 3 sent next
    calls[1]!.d.resolve("three");
    await tick();
    expect(results).toEqual(["three"]);
    expect(peak).toBe(1);
    expect(q.busy()).toBe(false);
  });

  it("a single request's result is delivered", async () => {
    const results: string[] = [];
    const q = latestOnly<number, string>(async (n) => `r${n}`, (r) => results.push(r), () => results.push("error"));
    q.schedule(7);
    await tick();
    expect(results).toEqual(["r7"]);
  });

  it("drops a stale error and reports the newest one", async () => {
    const calls: ReturnType<typeof deferred<string>>[] = [];
    const out: string[] = [];
    const q = latestOnly<number, string>(() => { const d = deferred<string>(); calls.push(d); return d.promise; },
      (r) => out.push(r), (e) => out.push(`err:${(e as Error).message}`));
    q.schedule(1);
    q.schedule(2);
    calls[0]!.reject(new Error("old"));
    await tick();
    expect(out).toEqual([]);
    calls[1]!.reject(new Error("new"));
    await tick();
    expect(out).toEqual(["err:new"]);
  });

  it("keeps working after an error", async () => {
    const out: string[] = [];
    let n = 0;
    const q = latestOnly<number, string>(async () => { if (n++ === 0) throw new Error("boom"); return "ok"; },
      (r) => out.push(r), () => out.push("error"));
    q.schedule(1);
    await tick();
    q.schedule(2);
    await tick();
    expect(out).toEqual(["error", "ok"]);
  });
});
