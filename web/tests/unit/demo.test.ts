// Demo mode (UI_SPEC §5): the rules that do not need a browser page.
import { describe, expect, it } from "vitest";
import { coalSweep, DEMO_LIMIT_S, DEMO_STEPS, demoFlag, demoKey, formatElapsed, SWEEP_MS, withDemo } from "@/lib/demo";
import { COAL_LIMITS } from "@/lib/limits";

const key = (k: string, target: Element | null = document.body, extra: Partial<KeyboardEvent> = {}) =>
  demoKey({ key: k, ctrlKey: false, metaKey: false, altKey: false, target, ...extra });

function el(html: string): Element {
  const box = document.createElement("div");
  box.innerHTML = html;
  return box.firstElementChild!;
}

describe("the eight steps", () => {
  it("are numbered 1 to 8, each with its own id and a screen that exists", () => {
    expect(DEMO_STEPS.map((s) => s.n)).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
    expect(new Set(DEMO_STEPS.map((s) => s.id)).size).toBe(8);
    for (const s of DEMO_STEPS) expect(["/recipes", "/overview", "/dispatch", "/health", "/planner", "/evidence"]).toContain(s.path);
  });
  it("follow the script of PROJECT section 9", () => {
    expect(DEMO_STEPS.map((s) => s.path)).toEqual(
      ["/recipes", "/overview", "/dispatch", "/dispatch", "/recipes", "/health", "/planner", "/evidence"]);
  });
  it("the talk is six minutes", () => expect(DEMO_LIMIT_S).toBe(360));
});

describe("the query flag", () => {
  it("1 turns it on, 0 turns it off, nothing says nothing", () => {
    expect(demoFlag("?demo=1")).toBe(true);
    expect(demoFlag("?scenario=kva_tight&demo=1")).toBe(true);
    expect(demoFlag("?demo=0")).toBe(false);
    expect(demoFlag("")).toBeNull();
    expect(demoFlag("?demo=yes")).toBeNull();
  });
  it("jumps carry the flag", () => expect(withDemo("/planner")).toBe("/planner?demo=1"));
});

describe("keys", () => {
  it("1 to 8 jump, space moves on, others do nothing", () => {
    expect(key("1")).toEqual({ kind: "jump", n: 1 });
    expect(key("8")).toEqual({ kind: "jump", n: 8 });
    expect(key(" ")).toEqual({ kind: "next" });
    for (const k of ["0", "9", "a", "ArrowRight", "Enter"]) expect(key(k)).toBeNull();
  });
  it("never take over a browser shortcut", () => {
    expect(key("1", document.body, { ctrlKey: true })).toBeNull();
    expect(key("1", document.body, { metaKey: true })).toBeNull();
    expect(key("1", document.body, { altKey: true })).toBeNull();
  });
  it("typing in a field is typing", () => {
    for (const field of ['<input type="text">', '<input inputmode="decimal">', "<input>", "<textarea></textarea>", "<select></select>"]) {
      expect(key("3", el(field)), field).toBeNull();
      expect(key(" ", el(field)), field).toBeNull();
    }
  });
  it("space presses a focused control instead of moving on; digits still jump", () => {
    for (const control of ["<button>x</button>", '<a href="#">x</a>', '<input type="range">', '<input type="checkbox">', "<summary>x</summary>"]) {
      expect(key(" ", el(control)), control).toBeNull();
      expect(key("5", el(control)), control).toEqual({ kind: "jump", n: 5 });
    }
  });
});

describe("the timer and the coal sweep", () => {
  it("prints minutes and seconds", () => {
    expect([formatElapsed(0), formatElapsed(7), formatElapsed(60), formatElapsed(367), formatElapsed(360.9)])
      .toEqual(["0:00", "0:07", "1:00", "6:07", "6:00"]);
  });
  it("walks the coal slider from its lowest step to its highest, on its own steps, then comes back to the given price", () => {
    const s = coalSweep(9);
    const prices = s.map((x) => x.coalRsPerKg);
    const up = prices.slice(0, -1);
    expect([up[0], up[up.length - 1], prices[prices.length - 1]]).toEqual([COAL_LIMITS.min, COAL_LIMITS.max, 9]);
    expect(up.length).toBe(Math.round((COAL_LIMITS.max - COAL_LIMITS.min) / COAL_LIMITS.step) + 1);
    expect(up.every((v, i) => i === 0 || v > up[i - 1]!)).toBe(true);
  });
  it("rests at the top long enough to be read, and stops once it is back", () => {
    const holds = coalSweep(9).map((x) => x.holdMs);
    expect(holds.slice(0, -2).every((h) => h === SWEEP_MS)).toBe(true);
    expect(holds[holds.length - 2]).toBeGreaterThanOrEqual(3 * SWEEP_MS);
    expect(holds[holds.length - 1]).toBe(0);
  });
});
