// Runtime check of every payload the app loads (invariant 5). Mirrors ushma.payloads.untagged_numbers:
// a number may appear only inside a Valued / ValuedSeries, or under a structural key (slot, seq, rank,
// schema_version, slot_minutes, changed_slots, *_min). It also proves web/lib/types.ts against real JSON.
const PROVENANCES = new Set(["measured", "simulated", "estimated", "benchmark", "assumption"]);
const STRUCTURAL = new Set(["schema_version", "slot", "seq", "slot_minutes", "rank", "changed_slots"]);
const isStructural = (k: string) => STRUCTURAL.has(k) || k.endsWith("_min");
const isNum = (x: unknown): x is number => typeof x === "number";

export class UntaggedError extends Error {
  constructor(public paths: string[]) {
    super(`Untagged or badly tagged numbers: ${paths.slice(0, 5).join(", ")}${paths.length > 5 ? " …" : ""}`);
  }
}

function problems(obj: unknown, path: string, out: string[]): void {
  if (Array.isArray(obj)) {
    obj.forEach((v, i) => problems(v, `${path}[${i}]`, out));
    return;
  }
  if (isNum(obj)) {
    out.push(path);
    return;
  }
  if (obj === null || typeof obj !== "object") return;
  const o = obj as Record<string, unknown>;
  const keys = Object.keys(o);
  const tagged = "unit" in o && "provenance" in o && ("value" in o || "values" in o);
  if (tagged) {
    if (!PROVENANCES.has(o.provenance as string)) out.push(`${path}.provenance`);
    if ("value" in o && !isNum(o.value)) out.push(`${path}.value`);
    if ("values" in o && !(Array.isArray(o.values) && o.values.every(isNum))) out.push(`${path}.values`);
    return;
  }
  if (keys.length > 0 && keys.every((k) => k === "value") && isNum(o.value)) {
    out.push(`${path}.value`); // a number dressed as Valued but missing its tag
    return;
  }
  for (const k of keys) {
    const v = o[k];
    if (isStructural(k) && (isNum(v) || (Array.isArray(v) && v.every(isNum)))) continue;
    problems(v, `${path}.${k}`, out);
  }
}

/** Throws UntaggedError if any number in `payload` is untagged or carries an unknown tag. */
export function assertTagged<T>(payload: T): T {
  const out: string[] = [];
  problems(payload, "$", out);
  if (out.length) throw new UntaggedError(out);
  return payload;
}
