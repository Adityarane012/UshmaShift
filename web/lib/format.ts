// Number formatting (UI_SPEC §2.4). Formatting only: the value is never changed in meaning,
// only written for people. Indian grouping (1,23,456), lakh (L) and crore (Cr) for rupees.
import type { Valued } from "./types";

const MINUS = "−";
const LAKH = 1e5;
const CRORE = 1e7;

const group = (x: number, decimals: number) =>
  new Intl.NumberFormat("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals }).format(x);

/** Decimal places for a unit, per UI_SPEC §2.4. */
export function decimalsFor(unit: string, value: number): number {
  const u = unit.trim();
  // Small engineering inputs (factors, coefficients): as many places as the value has, up to four, so none reads as 0 or 1.
  if (/^(kJ\/\(kg·K\)|tCO₂\/GJ|tCO₂\/MWh|-|kWh\/kg|kW\/K)$/.test(u)) {
    for (let d = 0; d < 4; d++) if (Math.abs(Number(value.toFixed(d)) - value) < 1e-9) return d;
    return 4;
  }
  if (u === "%") return Math.abs(value) < 10 ? 1 : 0;
  if (u === "₹/kWh") return 2;
  if (u === "₹/kg") return 1;
  if (/^(MJ\/kg|kg CO₂\/kg|t\/day|t CO₂\/day)$/.test(u)) return 2;
  if (u === "days") return Number.isInteger(value) ? 0 : 1; // a count of days is whole, a lead time is not
  if (/^(GJ\/day|m³|years|per 30 days)$/.test(u)) return 1;
  if (u === "fraction") return 0;
  return 0; // kW, kW_th, kW_e, kVA, kWh, ₹/GJ, °C, kg, t CO₂/yr, h/day
}

export interface Formatted {
  number: string; // what is printed in the number font, sign and ₹ included
  unit: string;   // what is printed after it in muted text ("" when the number says it all)
}

/** Rupee amounts: ₹82,290 · ₹27.9 L · ₹1.89 Cr. The unit keeps only the "per …" part. */
function rupees(value: number, unit: string): Formatted {
  const per = unit.replace(/^₹/, "").trim();
  const sign = value < 0 ? MINUS : "";
  const a = Math.abs(value);
  const lakhs = Number((a / LAKH).toFixed(1));
  let n: string;
  if (a >= CRORE || lakhs >= 100) n = `${group(a / CRORE, 2)} Cr`;
  else if (a >= LAKH) n = `${group(lakhs, 1)} L`;
  else n = group(Math.round(a), 0);
  return { number: `${sign}₹${n}`, unit: per };
}

export function formatNumber(value: number, unit: string): Formatted {
  if (!Number.isFinite(value)) return { number: "—", unit };
  if (unit === "₹" || unit === "₹/day" || unit === "₹/yr") return rupees(value, unit);
  if (unit === "fraction" || unit === "fraction/day") {
    const pct = value * 100;
    return { number: (pct < 0 ? MINUS : "") + group(Math.abs(pct), Math.abs(pct) < 10 ? 1 : 0),
      unit: unit === "fraction" ? "%" : "%/day" };
  }
  const d = decimalsFor(unit, value);
  const rounded = Number(Math.abs(value).toFixed(d));
  const sign = value < 0 && rounded !== 0 ? MINUS : "";
  const money = unit.startsWith("₹/") ? "₹" : "";
  return { number: `${sign}${money}${group(rounded, d)}`, unit: money ? unit.slice(1) : unit === "-" ? "" : unit };
}

export function formatValued(v: Valued | null | undefined): Formatted {
  if (v == null || v.value == null) return { number: "—", unit: v?.unit ?? "" };
  return formatNumber(v.value, v.unit);
}

/** Minutes after midnight → "HH:MM", wrapping past 24:00. */
export function clock(minutes: number): string {
  const m = ((Math.round(minutes) % 1440) + 1440) % 1440;
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

/** The end of a window, where midnight is written 24:00 (a window that ends at the end of the day). */
export const clockEnd = (minutes: number) => (minutes >= 1440 ? "24:00" : clock(minutes));

/** Slot index → "HH:MM" at its start, for a day of `slotMinutes`-long slots. */
export const slotClock = (slot: number, slotMinutes: number) => clock(slot * slotMinutes);

export const PROVENANCE_LABEL = {
  measured: "MEAS",
  simulated: "SIM",
  estimated: "EST",
  benchmark: "BENCH",
  assumption: "ASSUME",
} as const;

export const PROVENANCE_MEANING = {
  measured: "Measured: from a sensor or bill.",
  simulated: "Simulated: computed from the simulated plant day.",
  estimated: "Estimated: the engine's estimate from stated assumptions.",
  benchmark: "Benchmark: a published figure.",
  assumption: "Assumption: a team assumption waiting for plant data.",
} as const;
