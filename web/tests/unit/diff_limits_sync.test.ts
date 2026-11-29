import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { changedRuns, isChanged } from "@/lib/diff";
import { DELAY_LIMITS, DELAY_OPTIONS_MIN } from "@/lib/limits";

const ROOT = path.resolve(__dirname, "..", "..", "..");

describe("changedRuns", () => {
  it("groups exactly the changed slots into runs", () => {
    expect(changedRuns([5, 1, 2, 3, 9, 10, 2])).toEqual([{ first: 1, last: 3 }, { first: 5, last: 5 }, { first: 9, last: 10 }]);
    expect(changedRuns([])).toEqual([]);
  });

  it("marks only the changed slots", () => {
    const changed = [0, 1, 2, 40, 41, 95];
    const runs = changedRuns(changed);
    for (let s = 0; s < 96; s++) expect(isChanged(s, runs), `slot ${s}`).toBe(changed.includes(s));
  });

  it("matches the engine's diff for the committed delay scenario", () => {
    const d = JSON.parse(readFileSync(path.join(ROOT, "data", "scenarios", "delay_3h.json"), "utf8"));
    const slots: number[] = d.disruption.diff.changed_slots;
    expect(slots.length).toBe(48);
    const runs = changedRuns(slots);
    expect(runs.reduce((n, r) => n + r.last - r.first + 1, 0)).toBe(48);
  });
});

describe("request limits", () => {
  it("mirror config/scenarios.yaml request_limits.delay_min", () => {
    const yaml = readFileSync(path.join(ROOT, "config", "scenarios.yaml"), "utf8");
    const m = yaml.match(/delay_min:\s*\{min:\s*(\d+),\s*max:\s*(\d+),\s*step:\s*(\d+)\}/);
    expect(m, "request_limits.delay_min in config/scenarios.yaml").not.toBeNull();
    expect({ min: Number(m![1]), max: Number(m![2]), step: Number(m![3]) }).toEqual(DELAY_LIMITS);
    expect(DELAY_OPTIONS_MIN[0]).toBe(DELAY_LIMITS.min);
    expect(DELAY_OPTIONS_MIN.at(-1)).toBe(DELAY_LIMITS.max);
  });
});

describe("offline copies", () => {
  it("public/scenarios equals data/scenarios exactly", () => {
    const src = path.join(ROOT, "data", "scenarios");
    const dst = path.join(ROOT, "web", "public", "scenarios");
    const names = readdirSync(src).filter((f) => f.endsWith(".json")).sort();
    expect(readdirSync(dst).filter((f) => f.endsWith(".json")).sort()).toEqual(names);
    for (const n of names) expect(readFileSync(path.join(dst, n), "utf8"), n).toBe(readFileSync(path.join(src, n), "utf8"));
  });
});
