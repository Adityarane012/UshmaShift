// Landing: the scroll-scrubbed day (D35) followed by the static final frame (D22, UI_SPEC §4.9).
// Every figure is read from the generated reference scenario at build time; nothing is typed in.
// With reduced motion, or before scripts run, the final frame is the page.
import { readFileSync } from "node:fs";
import path from "node:path";
import Link from "next/link";
import { DayHero } from "@/components/landing/DayHero";
import { TariffRing } from "@/components/landing/TariffRing";
import { Valued } from "@/components/ui/Valued";
import { assertTagged } from "@/lib/guard";
import type { ScenarioPayload, Valued as V } from "@/lib/types";
import { LandingMotion } from "./LandingMotion";

function reference(): ScenarioPayload {
  const file = path.join(process.cwd(), "public", "scenarios", "reference_day.json");
  return assertTagged(JSON.parse(readFileSync(file, "utf8")) as ScenarioPayload);
}

export default function Landing() {
  const s = reference();
  const flip = Object.fromEntries(s.planner.clock_flip.map((c) => [c.id, c.rs_per_gj_useful])) as Record<string, V>;
  const sec = s.planner.sec_mj_per_kg;
  const plan = s.dispatch.plan;
  const rows = [
    { id: "heat_pump_solar", label: "Heat pump, solar hours", tone: "border-solar" },
    { id: "heat_pump_normal", label: "Heat pump, normal hours", tone: "border-line" },
    { id: "heat_pump_peak", label: "Heat pump, evening peak", tone: "border-peak" },
    { id: "coal_after_fixes", label: "Coal boiler, after fixes", tone: "border-coal" },
  ];
  const hpCostByWindow = Object.fromEntries(
    s.tariff.windows.map((w) => [w.name, flip[`heat_pump_${w.name}`]]).filter(([, v]) => v),
  ) as Record<string, V>;

  return (
    <LandingMotion>
      <main className="bg-bg text-text">
        {plan.slots && flip.coal_after_fixes && (
          <DayHero d={{
            tariff: s.tariff, hpCostByWindow, coalCost: flip.coal_after_fixes,
            tankSoc: plan.slots.tank_soc_kwh_th, tankCapacity: s.dispatch.tank_capacity_kwh_th,
            hpHeat: plan.slots.hp_kw_th, slotMinutes: s.demand.slot_minutes,
          }} />
        )}
        <section id="final" className="flex min-h-screen items-center px-4 py-10 sm:px-8" aria-label="Heat has a clock">
          <div className="mx-auto grid w-full max-w-[1200px] items-center gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="flex justify-center">
              <TariffRing tariff={s.tariff} tankCapacity={s.dispatch.tank_capacity_kwh_th} />
            </div>
            <div>
              <p className="font-mono text-[12px] uppercase tracking-widest text-muted">{s.plant.name} · {s.plant.cluster}</p>
              <h1 className="mt-3 font-display text-[44px] font-bold leading-[48px] sm:text-[56px] sm:leading-[60px]">Heat has a clock.</h1>
              <p className="mt-4 max-w-[52ch] text-muted">
                The same useful heat costs a different amount at different hours. Cost of one gigajoule of useful heat,
                simulated reference plant:
              </p>
              <ul className="mt-5 space-y-2" aria-label="Cost of a gigajoule of useful heat by source and hour">
                {rows.map((r) => (
                  <li key={r.id} className={`card flex items-center justify-between gap-3 border-l-4 px-4 py-2 ${r.tone}`}>
                    <span className="text-[13px]">{r.label}</span>
                    <Valued v={flip[r.id]} size="M" />
                  </li>
                ))}
              </ul>
              <div className="mt-6 flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <span className="text-[13px] text-muted">Final energy per kg of fabric</span>
                <Valued v={sec.base} size="M" />
                <span aria-hidden className="text-muted">→</span>
                <Valued v={sec.s12} size="M" />
                <span className="text-[12px] text-muted">after boiler fixes and effluent recovery</span>
              </div>
              <Link href="/overview"
                className="mt-8 inline-flex min-h-11 items-center rounded-md bg-ember px-5 font-display text-[15px] font-semibold text-bg">
                Open the plant
              </Link>
            </div>
          </div>
        </section>
      </main>
    </LandingMotion>
  );
}
