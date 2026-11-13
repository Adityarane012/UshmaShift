import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { assertTagged, UntaggedError } from "@/lib/guard";
import type { PlannerGrid, ScenarioPayload } from "@/lib/types";

const DATA = path.resolve(__dirname, "..", "..", "..", "data", "scenarios");
const tagged = { value: 1, unit: "kW_th", provenance: "simulated", source: "x" };

describe("assertTagged", () => {
  it("accepts every generated scenario file (and so proves types.ts against real JSON)", () => {
    for (const f of readdirSync(DATA).filter((n) => n.endsWith(".json"))) {
      const payload = JSON.parse(readFileSync(path.join(DATA, f), "utf8")) as ScenarioPayload | PlannerGrid;
      expect(() => assertTagged(payload), f).not.toThrow();
    }
  });

  it("accepts structural numbers and tagged series", () => {
    expect(() => assertTagged({ slot: 3, start_min: 30.5, changed_slots: [1, 2], v: tagged,
      s: { values: [1, 2], unit: "kW_th", provenance: "estimated", source: null } })).not.toThrow();
  });

  it("rejects a bare number", () => {
    expect(() => assertTagged({ a: { b: 4.5 } })).toThrow(UntaggedError);
    try { assertTagged({ a: { b: 4.5 }, c: [tagged, 2] }); } catch (e) {
      expect((e as UntaggedError).paths).toEqual(["$.a.b", "$.c[1]"]);
    }
  });

  it("rejects a value with no provenance, or an unknown one", () => {
    expect(() => assertTagged({ v: { value: 1, unit: "kW_th", source: null } })).toThrow(UntaggedError);
    expect(() => assertTagged({ v: { ...tagged, provenance: "sourced" } })).toThrow(/provenance/);
    expect(() => assertTagged({ v: { value: 2 } })).toThrow(UntaggedError);
  });

  it("rejects a series with a non-number in it", () => {
    expect(() => assertTagged({ s: { values: [1, "2"], unit: "kW", provenance: "simulated", source: null } }))
      .toThrow(/values/);
  });
});
