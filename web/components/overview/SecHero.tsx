"use client";
// SEC hero (UI_SPEC §4.1): final energy per kg of fabric in three stages, from the planner's top-down estimate.
// The stepped line only scales the engine's values to the drawing; it computes nothing.
import { motion } from "motion/react";
import Link from "next/link";
import { Valued } from "@/components/ui/Valued";
import { DUR, EASE_ENTER, enter } from "@/lib/motion";
import type { Valued as V } from "@/lib/types";

const STAGES = [
  { id: "base", label: "Today" },
  { id: "s12", label: "After boiler fixes and effluent recovery" },
  { id: "s3_recommended", label: "Plus the heat pump the Planner recommends" },
] as const;

const W = 600;
const H = 90;

export function SecHero({ sec, recommended }: { sec: Record<string, V>; recommended: boolean }) {
  const values = STAGES.map((s) => sec[s.id]?.value ?? 0);
  const top = Math.max(...values, Number.MIN_VALUE);
  const xs = [40, W / 2, W - 40];
  const ys = values.map((v) => H - 14 - (v / top) * (H - 30));
  const d = `M ${xs[0]} ${ys[0]} H ${(xs[0]! + xs[1]!) / 2} V ${ys[1]} H ${(xs[1]! + xs[2]!) / 2} V ${ys[2]} H ${xs[2]}`;
  return (
    <motion.section {...enter(0)} className="card p-5 lg:col-span-7" aria-label="Energy per kilogram of fabric">
      <h2 className="font-display text-[18px] font-semibold leading-6">Energy per kg of fabric falls in three steps</h2>
      <p className="mt-1 text-[12px] text-muted">
        Final energy per kg of fabric, the planner&apos;s top-down estimate for the simulated plant.{" "}
        <Link href="/dispatch" className="underline">See the day-by-day plan in the Dispatcher</Link>.
      </p>
      <svg viewBox={`0 0 ${W} ${H}`} className="mt-3 w-full" role="img"
        aria-label="Energy per kg of fabric steps down from today to after fixes and recovery to with a heat pump.">
        <motion.path d={d} fill="none" stroke="var(--ember)" strokeWidth={2.5} strokeLinejoin="round"
          initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: DUR.replan, ease: EASE_ENTER }} />
        {xs.map((x, i) => <circle key={x} cx={x} cy={ys[i]} r={4} fill="var(--ember)" />)}
      </svg>
      <ol className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-3">
        {STAGES.map((s) => (
          <li key={s.id} className="min-w-0" data-testid={s.id === "s3_recommended" ? "sec-third-step" : undefined}>
            <Valued v={sec[s.id]} size="L" count fromZero />
            <div className="mt-1 text-[12px] leading-4 text-muted">
              {s.id === "s3_recommended" && !recommended ? "Unchanged: no heat pump is recommended at these inputs" : s.label}
            </div>
          </li>
        ))}
      </ol>
      <p className="mt-3 flex flex-wrap items-baseline gap-x-2 text-[12px] text-muted" data-testid="sec-full-size">
        With the full heat-pump design instead: <Valued v={sec.s3} />
      </p>
    </motion.section>
  );
}
