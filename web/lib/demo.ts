// Demo mode (UI_SPEC §5): the eight steps of the six-minute script (PROJECT §9) and the rules for driving them from the
// keyboard. Nothing here is a plant figure: the delay of step 4 and the dates of step 6 come from the engine's files.
import { COAL_LIMITS } from "./limits";

/** Length of the talk, seconds. */
export const DEMO_LIMIT_S = 360;
/** Pause between two coal prices in step 7, milliseconds: long enough to read the verdict, short enough for the talk. */
export const SWEEP_MS = 700;
/** The rest at the top of the slider, where the whole design pays, before the walk comes back. */
const TOP_HOLD_MS = 4 * SWEEP_MS;

export type DemoStepId = "recipes" | "clock" | "dispatch" | "delay" | "pinch" | "health" | "planner" | "close";

export interface DemoStep {
  n: number;
  id: DemoStepId;
  label: string;
  path: string;
}

export const DEMO_STEPS: readonly DemoStep[] = [
  { n: 1, id: "recipes", label: "Hook", path: "/recipes" },
  { n: 2, id: "clock", label: "Clock flip", path: "/overview" },
  { n: 3, id: "dispatch", label: "Dispatch", path: "/dispatch" },
  { n: 4, id: "delay", label: "Delay", path: "/dispatch" },
  { n: 5, id: "pinch", label: "Pinch", path: "/recipes" },
  { n: 6, id: "health", label: "Health", path: "/health" },
  { n: 7, id: "planner", label: "Planner", path: "/planner" },
  { n: 8, id: "close", label: "Evidence", path: "/evidence" },
];

/** What the address asks for: true (?demo=1), false (?demo=0), or null when it says nothing. */
export function demoFlag(search: string): boolean | null {
  const v = new URLSearchParams(search).get("demo");
  return v === "1" ? true : v === "0" ? false : null;
}

export const withDemo = (path: string) => `${path}?demo=1`;

/** 367 -> "6:07". */
export function formatElapsed(seconds: number): string {
  const s = Math.floor(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export type DemoKey = { kind: "jump"; n: number } | { kind: "next" } | null;

const NOT_TYPED = new Set(["range", "checkbox", "radio", "button", "submit", "reset"]);

function isTyping(el: Element): boolean {
  if (el.tagName === "TEXTAREA" || el.tagName === "SELECT") return true;
  if (el.tagName === "INPUT") return !NOT_TYPED.has((el as HTMLInputElement).type);
  return (el as HTMLElement).isContentEditable === true;
}

/** Space already means something on a control: press it, tick it. */
const takesSpace = (el: Element) => el.closest('button, a[href], summary, input, [role="button"]') !== null;

/** What a key press means in demo mode. Typing in a field and browser shortcuts are left alone. */
export function demoKey(e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "target">): DemoKey {
  if (e.ctrlKey || e.metaKey || e.altKey) return null;
  const el = e.target instanceof Element ? e.target : null;
  if (el && isTyping(el)) return null;
  if (e.key === " ") return el && takesSpace(el) ? null : { kind: "next" };
  const n = DEMO_STEPS.find((s) => String(s.n) === e.key)?.n;
  return n ? { kind: "jump", n } : null;
}

export interface SweepStop {
  coalRsPerKg: number;
  /** How long to stay before the next stop; 0 on the last. */
  holdMs: number;
}

/** The walk of step 7: the Planner slider's own steps, lowest to highest, a rest at the top, then back to `restAt`
 *  (the plant's coal price, so the verdict left on screen is the plant's own). */
export function coalSweep(restAt: number): SweepStop[] {
  const count = Math.round((COAL_LIMITS.max - COAL_LIMITS.min) / COAL_LIMITS.step);
  const up = Array.from({ length: count + 1 }, (_, i) => ({
    coalRsPerKg: COAL_LIMITS.min + i * COAL_LIMITS.step, holdMs: i === count ? TOP_HOLD_MS : SWEEP_MS,
  }));
  return [...up, { coalRsPerKg: restAt, holdMs: 0 }];
}
