"use client";
// Landing hero (D14, D35, UI_SPEC §6a): one pinned section scrubbed by scroll from 00:00 to 24:00.
// The ring draws as the hour hand passes; the tank level and the heat pump's state are the reference
// plan's own slot values; the counter shows heat-pump ₹/GJ for the hour against the coal line.
// Every figure comes from the scenario file. Only transform, opacity and stroke-dashoffset animate.
// prefers-reduced-motion: the hero is not shown at all (CSS) and the static final frame below stands alone.
import {
  motion, useMotionValueEvent, useReducedMotion, useScroll, useSpring, useTransform, type MotionValue,
} from "motion/react";
import { useRef, useState } from "react";
import { at } from "@/components/charts/PlanCharts";
import { Valued } from "@/components/ui/Valued";
import { clock } from "@/lib/format";
import type { TariffSection, TariffWindow, Valued as V, ValuedSeries } from "@/lib/types";

export interface DayHeroData {
  tariff: TariffSection;
  hpCostByWindow: Record<string, V>;
  coalCost: V;
  tankSoc: ValuedSeries;
  tankCapacity: V;
  hpHeat: ValuedSeries;
  slotMinutes: number;
}

const DAY = 1440;
const R = 130;
const C = 2 * Math.PI * R;
const VIEW_MIN = -24; // the viewBox starts here so the hour labels can sit outside the ring
// with transform-box: view-box the origin is measured from the viewBox corner, not from 0,0
const PIVOT = `${160 - VIEW_MIN}px ${160 - VIEW_MIN}px`;
const STROKE: Record<string, string> = { solar: "var(--solar)", peak: "var(--peak)" };
const STORY: Record<string, string> = {
  normal: "Normal hours. With the wheeling charge, heat-pump heat costs more than coal after fixes, so the heat pump rests.",
  solar: "Solar hours. The cheapest heat of the day: the heat pump runs, held to the size that adds no demand charge.",
  peak: "Evening peak. Heat-pump heat would cost more than coal, so it stops. The tank covers the start of the evening.",
};

/** One tariff window's arc: drawn from its start as the hand passes, via stroke-dashoffset. */
function WindowArc({ w, minute }: { w: TariffWindow; minute: MotionValue<number> }) {
  const len = ((w.end_min - w.start_min) / DAY) * C;
  const offset = useTransform(minute, (m) => len * (1 - Math.min(Math.max((m - w.start_min) / (w.end_min - w.start_min), 0), 1)));
  return (
    <motion.circle cx={160} cy={160} r={R} fill="none" stroke={STROKE[w.name] ?? "var(--coal)"} strokeWidth={22}
      strokeDasharray={`${len} ${C}`} style={{ strokeDashoffset: offset }}
      transform={`rotate(${-90 + (w.start_min / DAY) * 360} 160 160)`} opacity={w.name in STROKE ? 0.95 : 0.55} />
  );
}

export function DayHero({ d }: { d: DayHeroData }) {
  const ref = useRef<HTMLElement>(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start start", "end end"] });
  const minute = useTransform(scrollYProgress, (p) => Math.min(Math.max(p, 0), 0.99999) * DAY);
  const hand = useTransform(minute, (m) => (m / DAY) * 360);
  const [slot, setSlot] = useState(0);
  useMotionValueEvent(minute, "change", (m) => setSlot(Math.min(Math.floor(m / d.slotMinutes), d.tankSoc.values.length - 1)));

  const soc = at(d.tankSoc, slot);
  const fillTarget = useTransform(minute, (m) => {
    const i = Math.min(Math.floor(m / d.slotMinutes), d.tankSoc.values.length - 1);
    return Math.min(Math.max((d.tankSoc.values[i] ?? 0) / d.tankCapacity.value, 0), 1);
  });
  const fill = useSpring(fillTarget, { stiffness: 120, damping: 24 });
  const m = slot * d.slotMinutes;
  const win = d.tariff.windows.find((w) => m >= w.start_min && m < w.end_min) ?? d.tariff.windows[0]!;
  const hpOn = (d.hpHeat.values[slot] ?? 0) > 0;
  const cost = d.hpCostByWindow[win.name];
  const scale = Math.max(d.coalCost.value, ...Object.values(d.hpCostByWindow).map((v) => v.value));

  if (reduce) return null;
  return (
    <section ref={ref} data-hero data-testid="day-hero" className="relative h-[420vh]"
      aria-label="A day in the dye house, scrolled from midnight to midnight">
      <div className="sticky top-0 flex h-screen items-center px-4 sm:px-8">
        <a href="#final" className="absolute right-4 top-4 min-h-11 rounded-md px-3 py-2 text-[13px] text-muted underline sm:right-8">Skip the day</a>
        <div className="mx-auto grid w-full max-w-[1200px] items-center gap-8 lg:grid-cols-2">
          <svg viewBox={`${VIEW_MIN} ${VIEW_MIN} ${320 - 2 * VIEW_MIN} ${320 - 2 * VIEW_MIN}`} className="mx-auto w-[min(78vw,420px)]" role="img"
            aria-label={`Clock at ${clock(m)}: ${win.name} tariff window, heat pump ${hpOn ? "running" : "off"}.`}>
            <circle cx={160} cy={160} r={R} fill="none" stroke="var(--line)" strokeWidth={22} />
            {d.tariff.windows.map((w) => <WindowArc key={w.start_min} w={w} minute={minute} />)}
            {["00", "06", "12", "18"].map((h, i) => {
              const a = (i / 4) * 2 * Math.PI - Math.PI / 2;
              return <text key={h} x={160 + Math.cos(a) * (R + 26)} y={164 + Math.sin(a) * (R + 26)} textAnchor="middle" fontSize={11} fill="var(--muted)" className="font-mono">{h}</text>;
            })}
            <motion.g style={{ rotate: hand, transformOrigin: PIVOT, transformBox: "view-box" }}>
              {/* a pointer riding on the ring, so the centre stays free for the clock and the tank */}
              <line x1={160} y1={160 - R + 15} x2={160} y2={160 - R - 15} stroke="var(--text)" strokeWidth={3} strokeLinecap="round" />
              <circle cx={160} cy={160 - R - 15} r={4} fill="var(--text)" />
            </motion.g>
            {/* the tank: its fill is the plan's state of charge at this slot */}
            <rect x={138} y={170} width={44} height={70} rx={7} fill="var(--panel-sunk)" stroke="var(--muted)" strokeWidth={1.5} />
            <motion.rect x={141} y={173} width={38} height={64} rx={5} fill="var(--recovered)" opacity={0.8}
              style={{ scaleY: fill, originY: 1, transformBox: "fill-box" }} />
            <text x={160} y={112} textAnchor="middle" fontSize={22} fill="var(--text)" className="font-mono">{clock(m)}</text>
            <motion.text key={hpOn ? "on" : "off"} x={160} y={136} textAnchor="middle" fontSize={11} className="font-mono"
              initial={{ opacity: 0 }} animate={{ opacity: 1 }} fill={hpOn ? "var(--electric)" : "var(--muted)"}>
              {hpOn ? "HEAT PUMP ON" : "HEAT PUMP OFF"}
            </motion.text>
          </svg>

          <div className="max-w-[560px]">
            <p className="font-mono text-[12px] uppercase tracking-widest text-muted">A day in the dye house · scroll</p>
            <motion.p key={win.name} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
              className="mt-3 min-h-[84px] font-display text-[22px] leading-[28px] sm:text-[26px] sm:leading-[32px]">
              {STORY[win.name] ?? win.name}
            </motion.p>
            <div className="mt-6 space-y-3" aria-live="polite">
              <div>
                <div className="mb-1 flex items-baseline justify-between text-[13px]">
                  <span className="text-muted">Heat pump, this hour</span>
                  <Valued v={cost} size="M" count />
                </div>
                <div className="h-3 overflow-hidden rounded-sm bg-panel-sunk">
                  <motion.div className="h-full origin-left rounded-sm"
                    animate={{ scaleX: cost ? cost.value / scale : 0 }}
                    style={{ background: STROKE[win.name] ?? "var(--electric)" }}
                    transition={{ type: "spring", stiffness: 140, damping: 22 }} />
                </div>
              </div>
              <div>
                <div className="mb-1 flex items-baseline justify-between text-[13px]">
                  <span className="text-muted">Coal boiler, after fixes</span>
                  <Valued v={d.coalCost} size="M" />
                </div>
                <div className="h-3 overflow-hidden rounded-sm bg-panel-sunk">
                  <div className="h-full origin-left rounded-sm bg-coal" style={{ transform: `scaleX(${d.coalCost.value / scale})` }} />
                </div>
              </div>
              <div className="flex items-baseline gap-2 pt-1 text-[13px] text-muted">
                Tank <Valued v={soc} />
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
