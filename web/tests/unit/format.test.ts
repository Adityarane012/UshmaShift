import { describe, expect, it } from "vitest";
import { clock, formatNumber, formatValued, slotClock } from "@/lib/format";

describe("rupees (UI_SPEC §2.4)", () => {
  it.each([
    [0, "₹/day", "₹0", "/day"],
    [82290, "₹/day", "₹82,290", "/day"],
    [99999, "₹", "₹99,999", ""],
    [100000, "₹", "₹1.0 L", ""],
    [2787862, "₹/yr", "₹27.9 L", "/yr"],
    [9999999, "₹", "₹1.00 Cr", ""],            // 99.99999 L would round to 100.0 L: shown as crore instead
    [10000000, "₹", "₹1.00 Cr", ""],
    [18916595, "₹/yr", "₹1.89 Cr", "/yr"],
    [-822903, "₹/yr", "−₹8.2 L", "/yr"],       // true minus sign, never brackets
    [-21.5, "₹/day", "−₹22", "/day"],
  ])("%s %s → %s %s", (value, unit, number, rest) => {
    expect(formatNumber(value, unit)).toEqual({ number, unit: rest });
  });
});

describe("other units", () => {
  it.each([
    [581.003813, "₹/GJ", "₹581", "/GJ"],
    [7.10736842, "₹/kWh", "₹7.11", "/kWh"],
    [92.0833, "GJ/day", "92.1", "GJ/day"],
    [12.050416, "MJ/kg", "12.05", "MJ/kg"],
    [644.58849, "kW_th", "645", "kW_th"],
    [123456, "kWh/day", "1,23,456", "kWh/day"],
    [58.897, "%", "59", "%"],
    [3.04, "%", "3.0", "%"],
    [0.81, "fraction", "81", "%"],
    [-0.0000001, "GJ/day", "0.0", "GJ/day"],    // no "−0.0"
  ])("%s %s → %s %s", (value, unit, number, rest) => {
    expect(formatNumber(value, unit)).toEqual({ number, unit: rest });
  });

  it("missing values print an em-rule", () => {
    expect(formatValued(null).number).toBe("—");
    expect(formatNumber(Number.NaN, "kW_th").number).toBe("—");
  });
});

describe("clock", () => {
  it("wraps past midnight", () => {
    expect(clock(0)).toBe("00:00");
    expect(clock(1155)).toBe("19:15");
    expect(clock(1440 + 75)).toBe("01:15");
    expect(slotClock(40, 15)).toBe("10:00");
  });
});
