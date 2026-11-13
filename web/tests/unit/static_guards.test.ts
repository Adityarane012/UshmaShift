// Source-level rules from web/CLAUDE.md, checked on every test run.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const WEB = path.resolve(__dirname, "..", "..");

function files(dir: string, exts: RegExp): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = path.join(dir, name);
    return statSync(p).isDirectory() ? files(p, exts) : exts.test(name) ? [p] : [];
  });
}

const rel = (p: string) => path.relative(WEB, p).replaceAll("\\", "/");
const ui = [...files(path.join(WEB, "app"), /\.(tsx?|css)$/), ...files(path.join(WEB, "components"), /\.(tsx?|css)$/)];

describe("static guards", () => {
  it("no hex colour outside lib/tokens.css", () => {
    const bad = ui.filter((f) => /#[0-9a-fA-F]{3,8}\b/.test(readFileSync(f, "utf8")));
    expect(bad.map(rel)).toEqual([]);
  });

  it("no number typed next to a unit in JSX or strings", () => {
    const unit = String.raw`(?:kW|kWh|kVA|GJ|MJ|m³|°C|kg|₹|%)`;
    const typed = new RegExp(String.raw`(?:>|["'\`])\s*(?:₹\s*\d|₹?\s*\d[\d,.]*\s*${unit})`);
    const bad = ui.flatMap((f) => readFileSync(f, "utf8").split("\n")
      .map((line, i) => [line, i] as const)
      .filter(([line]) => typed.test(line.replace(/(width|height)=["'`]\d+%["'`]/g, "")) && !line.trim().startsWith("//"))
      .map(([line, i]) => `${rel(f)}:${i + 1}: ${line.trim()}`));
    expect(bad).toEqual([]);
  });

  it("the typed-number check catches what it should (self-test)", () => {
    const unit = String.raw`(?:kW|kWh|kVA|GJ|MJ|m³|°C|kg|₹|%)`;
    const typed = new RegExp(String.raw`(?:>|["'\`])\s*(?:₹\s*\d|₹?\s*\d[\d,.]*\s*${unit})`);
    for (const bad of ["<span>645 kW_th</span>", 'label="₹40,334"', "`37.0 GJ/day`", "<b>59 %</b>"]) expect(typed.test(bad), bad).toBe(true);
    for (const ok of ['<Valued v={t.cost_rs_per_day} />', "<span>kW_th</span>", 'id="B01"']) expect(typed.test(ok), ok).toBe(false);
  });

  it("gsap and lenis only under app/(landing)", () => {
    const bad = ui.filter((f) => !rel(f).startsWith("app/(landing)/") && /from\s+["'](gsap|lenis)/.test(readFileSync(f, "utf8")));
    expect(bad.map(rel)).toEqual([]);
  });

  it("no 3D libraries anywhere", () => {
    const pkg = readFileSync(path.join(WEB, "package.json"), "utf8");
    expect(pkg).not.toMatch(/"(three|@react-three\/fiber|@splinetool\/[^"]+)"/);
  });
});
